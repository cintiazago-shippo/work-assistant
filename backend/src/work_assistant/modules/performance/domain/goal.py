"""Goal aggregate (F6 PRF-FR-01..03, specs/03-domain-model.md §3). Pure Python."""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import ClassVar

from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityRecord
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId
from work_assistant.shared_kernel.domain.values import Period, PeriodKind, WorkItemRef

MAX_TITLE = 200
MAX_TARGET = 1000
_SIZE = {PeriodKind.DAY: 0, PeriodKind.WEEK: 1, PeriodKind.MONTH: 2}


class GoalId(EntityId):
    prefix = "goal"


class GoalKind(StrEnum):
    #: "Close 10 todos": counted from the activity log (PRF-FR-02).
    TODOS_CLOSED = "todos_closed"
    #: Done or not, ticked by me.
    CHECKBOX = "checkbox"
    #: "Merge 3 PRs": a number I update myself, until a module can count it (M1-D3).
    COUNTER = "counter"

    @property
    def is_automatic(self) -> bool:
        return self is GoalKind.TODOS_CLOSED


class GoalStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


# ----------------------------------------------------------------------------- events


@dataclass(frozen=True, kw_only=True)
class GoalCreated(DomainEvent):
    event_type: ClassVar[str] = "Performance.GoalCreated"
    title: str
    period_kind: PeriodKind
    period_start: date


@dataclass(frozen=True, kw_only=True)
class GoalEdited(DomainEvent):
    event_type: ClassVar[str] = "Performance.GoalEdited"


@dataclass(frozen=True, kw_only=True)
class GoalProgressed(DomainEvent):
    event_type: ClassVar[str] = "Performance.GoalProgressed"
    progress: int
    target: int
    achieved: bool


@dataclass(frozen=True, kw_only=True)
class GoalAchieved(ActivityEvent):
    """Reached the target (once per crossing): part of the day's accomplishments."""

    event_type: ClassVar[str] = "Performance.GoalAchieved"
    title: str
    period_kind: PeriodKind

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            kind="performance.goal_achieved",
            item=WorkItemRef("performance", "goal", self.aggregate_id),
            summary=f"Achieved {self.period_kind} goal: {self.title}",
            metadata={"period": self.period_kind.value},
        )


@dataclass(frozen=True, kw_only=True)
class GoalArchived(DomainEvent):
    event_type: ClassVar[str] = "Performance.GoalArchived"


@dataclass(frozen=True, kw_only=True)
class GoalRestored(DomainEvent):
    """Archived → active again (Undo, S2.9)."""

    event_type: ClassVar[str] = "Performance.GoalRestored"


EVENT_TYPES: tuple[type[DomainEvent], ...] = (
    GoalCreated,
    GoalEdited,
    GoalProgressed,
    GoalAchieved,
    GoalArchived,
    GoalRestored,
)


# ----------------------------------------------------------------------------- rules


def _clean_title(title: str) -> str:
    cleaned = " ".join(title.split())
    if not cleaned:
        raise InvalidValue("title must not be empty")
    if len(cleaned) > MAX_TITLE:
        raise InvalidValue(f"title must be at most {MAX_TITLE} characters")
    return cleaned


def _check_target(kind: GoalKind, target: int | None) -> int:
    if kind is GoalKind.CHECKBOX:
        if target not in (None, 1):
            raise InvalidValue("a checkbox goal has no target")
        return 1
    if target is None or not 1 <= target <= MAX_TARGET:
        raise InvalidValue(f"target must be between 1 and {MAX_TARGET}")
    return target


class Goal(AggregateRoot[GoalId]):
    """A day, week or month goal. Invariants: progress is never negative; only the activity
    log moves automatic goals; a parent covers a longer period that contains this one."""

    def __init__(
        self,
        id: GoalId,  # noqa: A002
        *,
        title: str,
        period: Period,
        kind: GoalKind,
        target: int,
        progress: int,
        parent_id: GoalId | None,
        status: GoalStatus,
        created_at: datetime,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.title = title
        self.period = period
        self.kind = kind
        self.target = target
        self.progress = progress
        self.parent_id = parent_id
        self.status = status
        self.created_at = created_at

    @classmethod
    def create(
        cls,
        *,
        title: str,
        period: Period,
        kind: GoalKind,
        target: int | None,
        at: datetime,
        parent: "Goal | None" = None,
    ) -> "Goal":
        goal = cls(
            GoalId.new(),
            title=_clean_title(title),
            period=period,
            kind=kind,
            target=_check_target(kind, target),
            progress=0,
            parent_id=None,
            status=GoalStatus.ACTIVE,
            created_at=at,
        )
        if parent is not None:
            goal._check_parent(parent)
            goal.parent_id = parent.id
        goal._record(
            GoalCreated(
                aggregate_id=str(goal.id),
                occurred_at=at,
                title=goal.title,
                period_kind=period.kind,
                period_start=period.start,
            )
        )
        return goal

    # ------------------------------------------------------------------ queries

    @property
    def achieved(self) -> bool:
        return self.progress >= self.target

    @property
    def is_archived(self) -> bool:
        return self.status is GoalStatus.ARCHIVED

    # ------------------------------------------------------------------ changes

    def edit(
        self,
        *,
        at: datetime,
        title: str | None = None,
        target: int | None = None,
        parent: "Goal | None" = None,
        clear_parent: bool = False,
    ) -> None:
        self._ensure_active()
        changed = False
        if title is not None and (new_title := _clean_title(title)) != self.title:
            self.title, changed = new_title, True
        if clear_parent and self.parent_id is not None:
            self.parent_id, changed = None, True
        elif parent is not None and parent.id != self.parent_id:
            self._check_parent(parent)
            self.parent_id, changed = parent.id, True
        if changed:
            self._record(GoalEdited(aggregate_id=str(self.id), occurred_at=at))
        if target is not None and target != self.target:
            was_achieved = self.achieved
            self.target = _check_target(self.kind, target)
            self._progressed(at, was_achieved)

    def check(self, done: bool, at: datetime) -> None:
        """Tick or untick a checkbox goal."""
        if self.kind is not GoalKind.CHECKBOX:
            raise InvariantViolation("only checkbox goals are ticked")
        self._set(1 if done else 0, at)

    def set_progress(self, progress: int, at: datetime) -> None:
        """Type the progress of a counter goal (e.g. 2 of 3 PRs merged)."""
        if self.kind is not GoalKind.COUNTER:
            raise InvariantViolation("only counter goals take a typed progress")
        if not 0 <= progress <= MAX_TARGET:
            raise InvalidValue(f"progress must be between 0 and {MAX_TARGET}")
        self._set(progress, at)

    def count(self, progress: int, at: datetime) -> None:
        """Progress counted from the activity log (automatic goals only)."""
        if not self.kind.is_automatic:
            raise InvariantViolation("this goal is updated by hand")
        self._set(max(0, progress), at)

    def archive(self, at: datetime) -> None:
        if self.is_archived:
            return
        self.status = GoalStatus.ARCHIVED
        self._record(GoalArchived(aggregate_id=str(self.id), occurred_at=at))

    def restore(self, at: datetime) -> None:
        """Undo ``archive``. An automatic goal isn't counted while archived: recount it
        after restoring."""
        if not self.is_archived:
            return
        self.status = GoalStatus.ACTIVE
        self._record(GoalRestored(aggregate_id=str(self.id), occurred_at=at))

    # ------------------------------------------------------------------ internals

    def _set(self, progress: int, at: datetime) -> None:
        self._ensure_active()
        if progress == self.progress:
            return
        was_achieved = self.achieved
        self.progress = progress
        self._progressed(at, was_achieved)

    def _progressed(self, at: datetime, was_achieved: bool) -> None:
        self._record(
            GoalProgressed(
                aggregate_id=str(self.id),
                occurred_at=at,
                progress=self.progress,
                target=self.target,
                achieved=self.achieved,
            )
        )
        if self.achieved and not was_achieved:
            self._record(
                GoalAchieved(
                    aggregate_id=str(self.id),
                    occurred_at=at,
                    title=self.title,
                    period_kind=self.period.kind,
                )
            )

    def _check_parent(self, parent: "Goal") -> None:
        """PRF-FR-03: a day goal rolls up into a week or month goal, a week into a month."""
        if parent.id == self.id:
            raise InvalidValue("a goal cannot be its own parent")
        if parent.is_archived:
            raise InvalidValue("the parent goal is archived")
        if _SIZE[parent.period.kind] <= _SIZE[self.period.kind]:
            raise InvalidValue(
                f"a {self.period.kind} goal rolls up into a longer period, not a "
                f"{parent.period.kind}"
            )
        if not parent.period.contains(self.period.start):
            raise InvalidValue("the parent goal's period must contain this goal's period")

    def _ensure_active(self) -> None:
        if self.is_archived:
            raise InvariantViolation("this goal is archived")
