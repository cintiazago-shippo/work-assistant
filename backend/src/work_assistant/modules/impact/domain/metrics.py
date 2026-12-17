"""How a PR's size and flow are measured (F8 IMP-FR-03, M3.5-D10). Pure Python."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

_KEY = re.compile(r"(?<![A-Za-z0-9])([A-Z][A-Z0-9]{1,9}-[1-9][0-9]{0,6})(?![A-Za-z0-9])")
#: Prefixes that look like Jira keys but aren't (UTF-8, SHA-256, ISO-8601…).
_NOT_KEYS = frozenset(
    {"UTF", "SHA", "ISO", "RFC", "CVE", "HTTP", "TLS", "SSL", "AES", "MD", "PEP", "GPT", "WCAG"}
)
_TEST_DIRS = re.compile(r"(^|/)(tests?|__tests__|spec)/")
_TEST_NAMES = re.compile(r"(^|/)(test_[^/]+|[^/]+_test\.[^/]+|[^/]+\.(test|spec)\.[^/]+)$")


def is_test_file(path: str) -> bool:
    """Under ``test/``, ``tests/``, ``__tests__/`` or ``spec/``, or named ``test_*``,
    ``*_test.*``, ``*.test.*``, ``*.spec.*``."""
    return bool(_TEST_DIRS.search(path) or _TEST_NAMES.search(path))


def jira_keys(*texts: str) -> tuple[str, ...]:
    """Ticket keys like ``ATP-7829`` in a PR's title, branch and body, in order, once each.
    Branch names are usually lower case (``atp-7829-fix``): they're read upper-cased. The
    keys are candidates: only those that name a real ticket are kept (S3.5.2)."""
    found: dict[str, None] = {}
    for i, text in enumerate(texts):
        source = text.upper() if i == 1 else text  # the branch
        for key in _KEY.findall(source):
            if key.split("-", 1)[0] not in _NOT_KEYS:
                found.setdefault(key, None)
    return tuple(found)


def is_bot(login: str, flagged: bool = False) -> bool:
    """GitHub apps (``type: Bot``) and logins ending in ``[bot]`` (M3.5-D11)."""
    return flagged or login.endswith("[bot]")


@dataclass(frozen=True, slots=True)
class Size:
    additions: int = 0
    deletions: int = 0
    files: int = 0
    test_files: int = 0

    @property
    def lines(self) -> int:
        return self.additions + self.deletions


@dataclass(frozen=True, slots=True)
class Flow:
    #: First commit → merge, in seconds (M3.5-D10); None when it can't be known.
    cycle_time_s: int | None = None
    review_rounds: int = 0
    review_comments: int = 0
    reviewers: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ReviewEvent:
    author: str
    submitted_at: datetime
    by_bot: bool = False


def cycle_time_s(first_commit_at: datetime | None, opened_at: datetime, merged_at: datetime) -> int:
    """First commit → merge; from the PR's opening when the commits can't be read."""
    start = first_commit_at or opened_at
    return max(0, int((merged_at - start).total_seconds()))


def review_rounds(
    reviews: Iterable[ReviewEvent],
    commits_at: Sequence[datetime],
    *,
    author: str,
    merged_at: datetime,
) -> int:
    """0 without reviews; else 1 + each push that answered a review: for every review by
    someone else, the first commit after it (before the merge) — counted once per commit."""
    others = [r for r in reviews if r.author != author and not r.by_bot]
    if not others:
        return 0
    pushes = sorted(c for c in commits_at if c <= merged_at)
    answered: set[datetime] = set()
    for review in others:
        after = next((c for c in pushes if c > review.submitted_at), None)
        if after is not None:
            answered.add(after)
    return 1 + len(answered)


def reviewers(reviews: Iterable[ReviewEvent], *, author: str) -> tuple[str, ...]:
    """Distinct people (not bots, not the author) who submitted a review, in order."""
    seen: dict[str, None] = {}
    for r in reviews:
        if r.author and r.author != author and not r.by_bot:
            seen.setdefault(r.author, None)
    return tuple(seen)
