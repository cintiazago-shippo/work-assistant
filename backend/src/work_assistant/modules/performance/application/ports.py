"""Ports of the performance module (implemented in infrastructure)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from work_assistant.modules.performance.domain.day import DailyReview
from work_assistant.modules.performance.domain.goal import Goal, GoalId, GoalKind
from work_assistant.modules.performance.domain.reminder import Reminder
from work_assistant.shared_kernel.application.ports import UnitOfWork
from work_assistant.shared_kernel.domain.values import Period


class GoalRepository(Protocol):
    async def add(self, goal: Goal) -> None: ...

    async def get(self, goal_id: GoalId) -> Goal:
        """Raises ``NotFound`` (archived goals included)."""
        ...

    async def save(self, goal: Goal, *, expected_version: int | None = None) -> None:
        """Raises ``ConcurrencyConflict`` if the version moved on."""
        ...

    async def active_in(self, periods: list[Period]) -> list[Goal]:
        """Active goals of exactly these periods, oldest first."""
        ...

    async def active_containing(self, day: date, kind: GoalKind) -> list[Goal]:
        """Active goals of ``kind`` whose period contains ``day``."""
        ...


class DailyReviewRepository(Protocol):
    async def add(self, review: DailyReview) -> None:
        """Raises ``ConcurrencyConflict`` if that date already has a record."""
        ...

    async def by_date(self, day: date) -> DailyReview | None: ...

    async def by_id(self, review_id: str) -> DailyReview | None: ...

    async def in_range(self, first: date, last: date) -> list[DailyReview]:
        """Records with ``first <= date <= last``, latest first (read-only views)."""
        ...

    async def closed_after(self, day: date) -> bool:
        """Whether a later day is closed (a closed day reopens only until then, P5)."""
        ...

    async def save(self, review: DailyReview, *, expected_version: int | None = None) -> None:
        """Raises ``ConcurrencyConflict`` if the version moved on."""
        ...


class ReminderRepository(Protocol):
    async def get(self) -> Reminder | None:
        """The one reminder; None until I answer it (M4-D16)."""
        ...

    async def add(self, reminder: Reminder) -> None: ...

    async def save(self, reminder: Reminder) -> None: ...


class PerformanceUnitOfWork(UnitOfWork, Protocol):
    @property
    def goals(self) -> GoalRepository: ...

    @property
    def days(self) -> DailyReviewRepository: ...

    @property
    def reminder(self) -> ReminderRepository: ...


class TodoCompletions(Protocol):
    """What the activity log says about todos (adapter over the activity facade)."""

    async def closed_todos(self, start: datetime, end: datetime) -> int:
        """Todos completed in ``[start, end)`` and not reopened after, in that range."""
        ...


# ----------------------------------------------------------------------------- the day (S4.1)


@dataclass(frozen=True, slots=True)
class TodoRow:
    id: str
    title: str
    priority: str
    due_date: date
    created_at: datetime
    completed_at: datetime | None


@dataclass(frozen=True, slots=True)
class TodoChanges:
    changed: list[str]
    skipped: list[str]


class TodoLists(Protocol):
    """Todos as the todos module shows them (adapter over its ``TODOS`` and
    ``TODO_COMMANDS`` facades)."""

    async def reschedule(self, ids: Sequence[str], due: date) -> TodoChanges: ...

    async def drop(self, ids: Sequence[str]) -> TodoChanges: ...

    async def add(self, title: str, due: date, priority: str = "medium") -> TodoRow: ...

    async def pin(self, ids: Sequence[str], day: date) -> TodoChanges:
        """Pin as ``day``'s top 3, in this order (S4.4)."""
        ...

    async def today_list(self, day: date) -> list[TodoRow]:
        """Open todos due on or before ``day``, in list order."""
        ...

    async def completed_between(self, start: datetime, end: datetime) -> list[TodoRow]: ...

    async def created_between(self, start: datetime, end: datetime) -> list[TodoRow]: ...


@dataclass(frozen=True, slots=True)
class ActivityRow:
    kind: str
    item_module: str
    item_type: str
    item_id: str
    summary: str
    metadata: Mapping[str, object]
    occurred_at: datetime


class DayActivity(Protocol):
    """The activity log (adapter over its facade)."""

    async def entries(
        self, start: datetime, end: datetime, kinds: Sequence[str]
    ) -> list[ActivityRow]:
        """Entries of these kinds in ``[start, end)``, oldest first."""
        ...


@dataclass(frozen=True, slots=True)
class PullRequestRow:
    repo: str  # owner/name
    number: int
    title: str
    url: str
    at: datetime


@dataclass(frozen=True, slots=True)
class ReviewRow:
    repo: str
    number: int
    title: str
    url: str
    author: str
    #: My review states that day, in order: APPROVED | CHANGES_REQUESTED | COMMENTED.
    states: tuple[str, ...]
    at: datetime


@dataclass(frozen=True, slots=True)
class GitHubDayRows:
    merged: list[PullRequestRow]
    opened: list[PullRequestRow]
    reviews: list[ReviewRow]
    checked_at: datetime


class GitHubUnavailable(Exception):
    """gh signed out, GitHub unreachable or rate-limited: the message says which."""


@dataclass(frozen=True, slots=True)
class ReviewRequestRow:
    label: str  # "webhooks #418"
    url: str
    #: When the PR was opened: how long it has waited for reviews.
    since: datetime


class GitHubDay(Protocol):
    """What I did on GitHub in a time range (adapter over the ``GITHUB`` facade, M4-D4)."""

    async def read(self, start: datetime, end: datetime, *, fresh: bool = False) -> GitHubDayRows:
        """Cached for a few minutes unless ``fresh``. Raises ``GitHubUnavailable``."""
        ...

    async def review_requests(self) -> list[ReviewRequestRow]:
        """Open PRs waiting for my review (cached 10 min). Raises ``GitHubUnavailable``."""
        ...


class RunReasons(Protocol):
    async def reason(self, run_id: str) -> str | None:
        """Why an agent run failed, if the agents platform knows."""
        ...


# ----------------------------------------------------------------------------- the coach (S4.3)


class CoachUnavailable(Exception):
    """The day coach can't run now (agents off, no Claude login…): rules make the suggestions."""


@dataclass(frozen=True, slots=True)
class CoachRunResult:
    #: succeeded | failed | cancelled | interrupted | running…
    status: str
    output: Mapping[str, object] | None
    cost_usd: float
    reason: str | None


class CoachRuns(Protocol):
    """The ``day-coach`` agent run (adapter over the agents platform's facades)."""

    async def start(self, *, review_id: str, title: str, instructions: str) -> str:
        """The run's id. Raises ``CoachUnavailable``."""
        ...

    async def result(self, run_id: str) -> CoachRunResult: ...
