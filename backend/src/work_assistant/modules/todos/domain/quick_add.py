"""Quick-add syntax (TOD-FR-01): one line of text becomes a todo.

    Review CET-88 !high #reviews @tomorrow

- ``!low`` ``!medium`` (``!med``) ``!high`` ``!urgent``: priority (default medium).
- ``#tag``: a tag (lowercase).
- ``@today``, ``@tomorrow`` (``@tmr``), ``@mon`` … ``@sun`` (or full names), ``@YYYY-MM-DD``:
  the due date. A weekday is the *next* one after today, never today (M1-D9). No date: today.
- Links stay in the title: Jira keys (``CET-88``), GitHub PRs (``org/repo#42`` or the PR URL,
  shortened to ``org/repo#42``), Jira issue URLs (shortened to the key) and any other URL.

Syntax tokens that don't match (``!soon``, ``@someone``) stay in the title as typed.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta

from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.values import ExternalRef, ExternalSystem, Priority, Tag

_PRIORITIES = {
    "low": Priority.LOW,
    "medium": Priority.MEDIUM,
    "med": Priority.MEDIUM,
    "high": Priority.HIGH,
    "urgent": Priority.URGENT,
}
_WEEKDAYS = {
    name: index
    for index, names in enumerate(
        [
            ("mon", "monday"),
            ("tue", "tues", "tuesday"),
            ("wed", "wednesday"),
            ("thu", "thur", "thurs", "thursday"),
            ("fri", "friday"),
            ("sat", "saturday"),
            ("sun", "sunday"),
        ]
    )
    for name in names
}
_TAG = re.compile(r"^#([\w-]{1,50})$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_URL = re.compile(r"^https?://\S+$")
_GITHUB_PR_URL = re.compile(r"^https?://github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)(?:[/?#]\S*)?$")
_JIRA_ISSUE_URL = re.compile(r"^https?://[^/\s]+/browse/([A-Z][A-Z0-9]{1,9}-\d+)(?:[/?#]\S*)?$")
_JIRA_KEY = re.compile(r"(?<![\w/-])([A-Z][A-Z0-9]{1,9}-\d+)(?![\w-])")
#: Look like Jira keys but are standards ("UTF-8", "SHA-256"): never linked.
_NOT_JIRA_PROJECTS = frozenset({"UTF", "ISO", "SHA", "RFC", "HTTP", "TLS", "SSL", "UTC", "GMT"})
_GITHUB_SHORT = re.compile(r"(?<![\w/.-])([\w.-]+)/([\w.-]+)#(\d+)(?!\w)")
#: Punctuation that commonly follows a link in prose and is not part of it.
_TRAILING = ".,;:!?)]}'\""


@dataclass(frozen=True, slots=True)
class QuickAdd:
    title: str
    priority: Priority
    tags: tuple[Tag, ...]
    due_date: date
    links: tuple[ExternalRef, ...]


def parse_quick_add(text: str, *, today: date, jira_base_url: str | None = None) -> QuickAdd:
    priority = Priority.MEDIUM
    tags: list[Tag] = []
    due_date = today
    words: list[str] = []
    for token in text.split():
        if token.startswith("!") and token[1:].lower() in _PRIORITIES:
            priority = _PRIORITIES[token[1:].lower()]
        elif match := _TAG.match(token):
            tag = Tag(match.group(1))
            if tag not in tags:
                tags.append(tag)
        elif token.startswith("@") and (day := _due_date(token[1:], today)) is not None:
            due_date = day
        else:
            words.append(token)
    title, links = extract_links(" ".join(words), jira_base_url=jira_base_url)
    if not title:
        raise InvalidValue("the todo needs a title, not only !priority, #tags or @date")
    return QuickAdd(title, priority, tuple(tags), due_date, links)


def extract_links(
    text: str, *, jira_base_url: str | None = None
) -> tuple[str, tuple[ExternalRef, ...]]:
    """``(title with PR and Jira URLs shortened, links found in it)``."""
    words: list[str] = []
    links: list[ExternalRef] = []

    def add(ref: ExternalRef) -> None:
        if all((r.system, r.key) != (ref.system, ref.key) for r in links):
            links.append(ref)

    for token in text.split():
        core = token.rstrip(_TRAILING)
        trailing = token[len(core) :]
        if _URL.match(core):
            if pr := _GITHUB_PR_URL.match(core):
                ref = _github_pr(*pr.groups())
                add(ref)
                words.append(ref.key + trailing)
            elif issue := _JIRA_ISSUE_URL.match(core):
                add(ExternalRef(ExternalSystem.JIRA, issue.group(1), core))
                words.append(issue.group(1) + trailing)
            else:
                add(ExternalRef(ExternalSystem.URL, core, core))
                words.append(token)
            continue
        for owner, repo, number in _GITHUB_SHORT.findall(token):
            add(_github_pr(owner, repo, number))
        for key in _JIRA_KEY.findall(token):
            if key.split("-")[0] in _NOT_JIRA_PROJECTS:
                continue
            add(ExternalRef(ExternalSystem.JIRA, key, _jira_url(jira_base_url, key)))
        words.append(token)
    return " ".join(words), tuple(links)


def _github_pr(owner: str, repo: str, number: str) -> ExternalRef:
    return ExternalRef(
        ExternalSystem.GITHUB,
        f"{owner}/{repo}#{number}",
        f"https://github.com/{owner}/{repo}/pull/{number}",
    )


def _jira_url(base: str | None, key: str) -> str | None:
    return f"{base.rstrip('/')}/browse/{key}" if base else None


def _due_date(word: str, today: date) -> date | None:
    word = word.lower()
    if word == "today":
        return today
    if word in ("tomorrow", "tmr"):
        return today + timedelta(days=1)
    if word in _WEEKDAYS:
        ahead = (_WEEKDAYS[word] - today.weekday()) % 7 or 7  # the next one, never today
        return today + timedelta(days=ahead)
    if _ISO_DATE.match(word):
        try:
            day = date.fromisoformat(word)
        except ValueError:
            raise InvalidValue(f"@{word} is not a valid date") from None
        if day < today:
            raise InvalidValue(f"@{word} is in the past")
        return day
    return None
