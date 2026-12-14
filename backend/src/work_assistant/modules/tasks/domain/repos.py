"""Local repositories for tasks (TSK-FR-02, M3-D9). Pure Python.

The app finds git repos under ``~/dev/projects`` (``WA_REPOS_ROOT``, decision D3) and
suggests the ones that fit a ticket: repos used before for the same Jira project first,
then repos whose name matches the ticket's components, labels or words.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from work_assistant.shared_kernel.domain.errors import InvalidValue

MAX_REPOS_PER_TASK = 5
_BRANCH = re.compile(r"^(?!-)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}$")


@dataclass(frozen=True, slots=True)
class LocalRepo:
    """A git repository found on disk."""

    path: str
    name: str
    base_branch: str
    #: ``owner/name`` of the ``origin`` remote, when it has one.
    remote: str | None = None


@dataclass(frozen=True, slots=True)
class TaskRepo:
    """A repository a task works in, with the branch its work starts from."""

    path: str
    name: str
    base_branch: str

    def __post_init__(self) -> None:
        if not self.path.startswith("/"):
            raise InvalidValue(f"repository path must be absolute: {self.path}")
        if not _BRANCH.match(self.base_branch):
            raise InvalidValue(f"not a branch name: {self.base_branch!r}")


@dataclass(frozen=True, slots=True)
class RepoUse:
    """How often a repo was picked for tasks of one Jira project."""

    uses: int
    last_used_at: datetime


@dataclass(frozen=True, slots=True)
class Suggestion:
    repo: LocalRepo
    score: int
    reasons: tuple[str, ...]


# ----------------------------------------------------------------------------- ranking

_WORD = re.compile(r"[a-z0-9]+")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
#: Words too common in tickets or repo names to say anything.
_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "from", "into", "add", "use", "new", "fix", "bug",
        "api", "app", "service", "lib", "core", "common", "shared",
        "test", "tool", "web", "server", "client", "data", "main",
    }
)  # fmt: skip
USED_BEFORE, COMPONENT, LABEL, WORD = 100, 40, 25, 10


def _stem(word: str) -> str:
    """A plural matches its singular: ``manifests`` → ``manifest`` (not ``address``)."""
    return word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith("ss") else word


def words(text: str) -> set[str]:
    """Lowercase words of 3+ characters, singular, splitting camelCase, snake_case and
    kebab-case."""
    return {_stem(w) for w in _WORD.findall(_CAMEL.sub(" ", text).lower()) if len(w) >= 3}


def _repo_words(repo: LocalRepo) -> set[str]:
    return words(repo.name) - _STOPWORDS


def _matches(term: str, repo: LocalRepo) -> bool:
    term_words = words(term) - _STOPWORDS
    name = repo.name.lower()
    return bool(term_words) and (term.lower() == name or bool(term_words & _repo_words(repo)))


def suggest(
    repos: Iterable[LocalRepo],
    *,
    text: str = "",
    components: Sequence[str] = (),
    labels: Sequence[str] = (),
    project: str | None = None,
    used: Mapping[str, RepoUse] | None = None,
) -> list[Suggestion]:
    """Every repo, best first. A repo used before for ``project`` comes first (more uses,
    then more recent, first); then matches on components, labels and the ticket's words. A
    word a component or label already matched isn't counted again as a mentioned word."""
    used = used or {}
    text_words = words(text)
    ranked: list[tuple[Suggestion, datetime | None]] = []
    for repo in repos:
        score, reasons = 0, []
        covered: set[str] = set()  # repo words a component or label already matched
        if (use := used.get(repo.path)) is not None:
            score += USED_BEFORE + min(use.uses, 10) * 5
            times = "once" if use.uses == 1 else f"{use.uses} times"
            reasons.append(f"Used {times} for {project}" if project else f"Used {times}")
        for component in components:
            if _matches(component, repo):
                score += COMPONENT
                reasons.append(f"Matches component {component}")
                covered |= words(component)
        for label in labels:
            if _matches(label, repo):
                score += LABEL
                reasons.append(f"Matches label {label}")
                covered |= words(label)
        mentioned = sorted((_repo_words(repo) & text_words) - covered)
        if mentioned:
            score += WORD * len(mentioned)
            reasons.append("Ticket mentions " + ", ".join(f"“{w}”" for w in mentioned))
        ranked.append((Suggestion(repo, score, tuple(reasons)), use.last_used_at if use else None))
    ranked.sort(
        key=lambda item: (
            -item[0].score,
            -(item[1].timestamp() if item[1] else 0),
            item[0].repo.name.lower(),
            item[0].repo.path,
        )
    )
    return [suggestion for suggestion, _ in ranked]
