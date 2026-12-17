"""The work day and its daily review (F6 PRF-FR-10..15, M4-D6, M4-D7). Pure Python."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from work_assistant.modules.performance.domain.coach import (
    CoachSource,
    CoachState,
    CoachStatus,
    Fact,
    Suggestion,
    SuggestionState,
)
from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityRecord
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId
from work_assistant.shared_kernel.domain.values import WorkItemRef

DEFAULT_DAY_START = time(4, 0)
MAX_PLANNED = 200
MAX_REFLECTION = 4000
MAX_TOP = 3
MAX_TOP_TITLE = 200
_MAX_GAP_MINUTES = 180


def parse_day_start(raw: str) -> time:
    """``HH:MM`` (setting ``WA_DAY_STARTS_AT``)."""
    try:
        parsed = time.fromisoformat(raw.strip())
    except ValueError:
        raise InvalidValue(f"{raw!r} is not a time like 04:00") from None
    if parsed.second or parsed.microsecond or parsed.tzinfo:
        raise InvalidValue(f"{raw!r} is not a time like 04:00")
    return parsed


def _local_instant(day: date, at: time, tz: ZoneInfo) -> datetime:
    """``day`` at ``at`` wall time in ``tz``, in UTC. A time that doesn't exist that night
    (a DST gap) moves to the first minute that does."""
    naive = datetime.combine(day, at)
    for minutes in range(_MAX_GAP_MINUTES):
        local = (naive + timedelta(minutes=minutes)).replace(tzinfo=tz)
        instant = local.astimezone(UTC)
        if instant.astimezone(tz).replace(tzinfo=None) == local.replace(tzinfo=None):
            return instant
    return naive.replace(tzinfo=tz).astimezone(UTC)  # pragma: no cover - no 3 h gaps


@dataclass(frozen=True, slots=True)
class WorkDay:
    """A day of work: from ``date`` at ``starts_at`` to the next day at the same wall time,
    in the user's timezone (M4-D6). Work at 02:00 counts for the day before."""

    date: date
    starts_at: time
    tz: ZoneInfo

    @staticmethod
    def containing(instant: datetime, starts_at: time, tz: ZoneInfo) -> "WorkDay":
        local = instant.astimezone(tz)
        day = local.date()
        if instant < _local_instant(day, starts_at, tz):
            day -= timedelta(days=1)
        return WorkDay(day, starts_at, tz)

    @property
    def start(self) -> datetime:
        return _local_instant(self.date, self.starts_at, self.tz)

    @property
    def end(self) -> datetime:
        return _local_instant(self.date + timedelta(days=1), self.starts_at, self.tz)

    def contains(self, instant: datetime) -> bool:
        return self.start <= instant < self.end

    def at(self, wall: time) -> datetime:
        """The instant of ``wall`` inside this work day: on ``date`` if it's at or after the
        day's start, else on the next calendar day (01:00 belongs to the day before)."""
        day = self.date if wall >= self.starts_at else self.date + timedelta(days=1)
        return _local_instant(day, wall, self.tz)


class DayStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    SKIPPED = "skipped"


class ChoiceKind(StrEnum):
    """What happens to an unfinished todo when I close the day (M4-D3)."""

    MOVE_TOMORROW = "move_tomorrow"
    RESCHEDULE = "reschedule"
    DROP = "drop"


@dataclass(frozen=True, slots=True)
class TodoChoice:
    kind: ChoiceKind
    #: The new due date, only for ``reschedule``.
    due: date | None = None

    def __post_init__(self) -> None:
        if (self.kind is ChoiceKind.RESCHEDULE) != (self.due is not None):
            raise InvalidValue("a date goes with reschedule, and only with reschedule")


MOVE_TOMORROW = TodoChoice(ChoiceKind.MOVE_TOMORROW)


@dataclass(frozen=True, slots=True)
class TopItem:
    """One of tomorrow's top 3: an existing todo, or a title that becomes a todo at close."""

    title: str
    todo_id: str | None = None

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise InvalidValue("a top-3 item needs a title")
        if len(self.title) > MAX_TOP_TITLE:
            raise InvalidValue(f"a top-3 item is at most {MAX_TOP_TITLE} characters")


@dataclass(frozen=True, slots=True)
class PlannedTodo:
    """A todo on the Today list when the day was planned (M4-D7)."""

    todo_id: str
    title: str
    priority: str


class DailyReviewId(EntityId):
    prefix = "day"


@dataclass(frozen=True, kw_only=True)
class DayOpened(DomainEvent):
    """A day record exists, with its planned snapshot. Not an activity entry: it isn't
    something I did."""

    event_type: ClassVar[str] = "Performance.DayOpened"
    date: date
    planned: int


@dataclass(frozen=True, kw_only=True)
class DayEdited(DomainEvent):
    """Reflections, energy, top 3 or a todo choice changed (saved as I type, M4-D9)."""

    event_type: ClassVar[str] = "Performance.DayEdited"


@dataclass(frozen=True, kw_only=True)
class DayClosed(ActivityEvent):
    event_type: ClassVar[str] = "Performance.DayClosed"
    date: date
    todos_done: int  # of the planned ones
    todos_planned: int
    prs_merged: int | None
    todos_added_done: int = 0

    def activity(self) -> ActivityRecord:
        if self.todos_planned:
            parts = [f"{self.todos_done} of {self.todos_planned} planned todos done"]
            if self.todos_added_done:
                parts[0] += f", plus {self.todos_added_done} added"
        else:
            total = self.todos_done + self.todos_added_done
            parts = [f"{total} todo{'' if total == 1 else 's'} done"]
        if self.prs_merged:
            parts.append(f"{self.prs_merged} PR{'s' if self.prs_merged != 1 else ''} merged")
        return ActivityRecord(
            kind="performance.day_closed",
            item=WorkItemRef("performance", "day", self.aggregate_id),
            summary=f"Closed the day: {', '.join(parts)}",
            metadata={"date": self.date.isoformat()},
        )


@dataclass(frozen=True, kw_only=True)
class DayReopened(DomainEvent):
    event_type: ClassVar[str] = "Performance.DayReopened"


@dataclass(frozen=True, kw_only=True)
class DaySkipped(DomainEvent):
    event_type: ClassVar[str] = "Performance.DaySkipped"


@dataclass(frozen=True, kw_only=True)
class DayStarted(ActivityEvent):
    """I confirmed the start-of-day panel (or skipped it: ``skipped``) (S4.4)."""

    event_type: ClassVar[str] = "Performance.DayStarted"
    date: date
    planned: int
    skipped: bool = False

    def activity(self) -> ActivityRecord:
        plural = "" if self.planned == 1 else "s"
        return ActivityRecord(
            kind="performance.day_started",
            item=WorkItemRef("performance", "day", self.aggregate_id),
            summary=f"Started the day: {self.planned} todo{plural} planned",
            metadata={"date": self.date.isoformat(), "skipped": self.skipped},
        )


@dataclass(frozen=True, kw_only=True)
class CoachStarted(DomainEvent):
    event_type: ClassVar[str] = "Performance.CoachStarted"
    run_id: str


@dataclass(frozen=True, kw_only=True)
class SuggestionsProposed(DomainEvent):
    event_type: ClassVar[str] = "Performance.SuggestionsProposed"
    source: CoachSource
    count: int


@dataclass(frozen=True, kw_only=True)
class SuggestionAccepted(ActivityEvent):
    event_type: ClassVar[str] = "Performance.SuggestionAccepted"
    title: str
    made: str

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            kind="performance.suggestion_added",
            item=WorkItemRef("performance", "day", self.aggregate_id),
            summary=f"Added a suggestion: {self.title} ({self.made})",
        )


@dataclass(frozen=True, kw_only=True)
class SuggestionDismissed(DomainEvent):
    event_type: ClassVar[str] = "Performance.SuggestionDismissed"
    suggestion_id: str


EVENT_TYPES: tuple[type[DomainEvent], ...] = (
    DayOpened,
    DayEdited,
    DayClosed,
    DayReopened,
    DaySkipped,
    DayStarted,
    CoachStarted,
    SuggestionsProposed,
    SuggestionAccepted,
    SuggestionDismissed,
)


class DailyReview(AggregateRoot[DailyReviewId]):
    """One work day: its planned snapshot now; reflections, suggestions and closing arrive
    in S4.2 and S4.3. Invariant: one record per date."""

    def __init__(
        self,
        id: DailyReviewId,  # noqa: A002
        *,
        date: date,
        status: DayStatus,
        opened_at: datetime,
        planned: tuple[PlannedTodo, ...],
        planned_at: datetime,
        went_well: str = "",
        blockers: str = "",
        energy: int | None = None,
        top3: tuple[TopItem, ...] = (),
        choices: Mapping[str, TodoChoice] | None = None,
        closed_at: datetime | None = None,
        closing: Mapping[str, Any] | None = None,
        reopened_at: datetime | None = None,
        facts: tuple[Fact, ...] = (),
        suggestions: tuple[Suggestion, ...] = (),
        coach: CoachState | None = None,
        started_at: datetime | None = None,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.date = date
        self.status = status
        self.opened_at = opened_at
        self.planned = planned
        self.planned_at = planned_at
        self.went_well = went_well
        self.blockers = blockers
        self.energy = energy
        self.top3 = top3
        self.choices: dict[str, TodoChoice] = dict(choices or {})
        self.closed_at = closed_at
        #: The summary as it was when the day closed (shown for a closed day, M4-D10).
        self.closing: dict[str, Any] | None = dict(closing) if closing is not None else None
        self.reopened_at = reopened_at
        #: The day coach (S4.3): the facts the rules found, its suggestions and its runs.
        self.facts = facts
        self.suggestions = suggestions
        self.coach = coach or CoachState()
        #: When I started the day from the start-of-day panel, or skipped it (S4.4).
        self.started_at = started_at

    @staticmethod
    def open(day: date, planned: list[PlannedTodo], at: datetime) -> "DailyReview":
        snapshot = tuple(dict.fromkeys(planned))[:MAX_PLANNED]
        review = DailyReview(
            DailyReviewId.new(),
            date=day,
            status=DayStatus.OPEN,
            opened_at=at,
            planned=snapshot,
            planned_at=at,
        )
        review._record(
            DayOpened(aggregate_id=str(review.id), occurred_at=at, date=day, planned=len(snapshot))
        )
        return review

    @property
    def planned_ids(self) -> frozenset[str]:
        return frozenset(p.todo_id for p in self.planned)

    # ------------------------------------------------------------------ changes (S4.2)

    def _ensure_open(self) -> None:
        if self.status is not DayStatus.OPEN:
            raise InvariantViolation(
                f"the day {self.date} is {self.status}: reopen it to change it"
            )

    def edit(
        self,
        *,
        at: datetime,
        went_well: str | None = None,
        blockers: str | None = None,
        energy: int | None = None,
        clear_energy: bool = False,
        top3: list[TopItem] | None = None,
    ) -> None:
        """Reflections, energy and tomorrow's top 3, saved as I type (PRF-FR-12, 14; M4-D9)."""
        self._ensure_open()
        changed = False
        for name, value in (("went_well", went_well), ("blockers", blockers)):
            if value is None:
                continue
            if len(value) > MAX_REFLECTION:
                raise InvalidValue(f"a reflection is at most {MAX_REFLECTION} characters")
            if value != getattr(self, name):
                setattr(self, name, value)
                changed = True
        if energy is not None and not 1 <= energy <= 5:
            raise InvalidValue("energy goes from 1 to 5")
        new_energy = None if clear_energy else energy if energy is not None else self.energy
        if new_energy != self.energy:
            self.energy, changed = new_energy, True
        if top3 is not None:
            if len(top3) > MAX_TOP:
                raise InvalidValue(f"tomorrow's top 3 has at most {MAX_TOP} items")
            if tuple(top3) != self.top3:
                self.top3, changed = tuple(top3), True
        if changed:
            self._record(DayEdited(aggregate_id=str(self.id), occurred_at=at))

    def choose(self, todo_id: str, choice: TodoChoice, at: datetime) -> None:
        """What happens to an unfinished todo at close; the default is Move to tomorrow."""
        self._ensure_open()
        if self.choices.get(todo_id) == choice:
            return
        self.choices[todo_id] = choice
        self._record(DayEdited(aggregate_id=str(self.id), occurred_at=at))

    def choice_for(self, todo_id: str) -> TodoChoice:
        return self.choices.get(todo_id, MOVE_TOMORROW)

    def close(
        self,
        closing: Mapping[str, Any],
        *,
        todos_done: int,
        todos_planned: int,
        prs_merged: int | None,
        at: datetime,
        todos_added_done: int = 0,
    ) -> None:
        """Keeps the summary as it is now (P5). The todo choices are applied by the use case."""
        self._ensure_open()
        self.status, self.closed_at, self.closing = DayStatus.CLOSED, at, dict(closing)
        self._record(
            DayClosed(
                aggregate_id=str(self.id),
                occurred_at=at,
                date=self.date,
                todos_done=todos_done,
                todos_planned=todos_planned,
                prs_merged=prs_merged,
                todos_added_done=todos_added_done,
            )
        )

    def reopen(self, at: datetime, *, next_day_closed: bool) -> None:
        """Closed → open, until the next day closes (P5)."""
        if self.status is not DayStatus.CLOSED:
            raise InvariantViolation(f"the day {self.date} isn't closed")
        if next_day_closed:
            raise InvariantViolation("a day can be reopened only until the next day is closed")
        self.status, self.reopened_at = DayStatus.OPEN, at
        self._record(DayReopened(aggregate_id=str(self.id), occurred_at=at))

    def skip(self, at: datetime) -> None:
        """Not closed and passed over (M4-D8, S4.4)."""
        self._ensure_open()
        self.status = DayStatus.SKIPPED
        self._record(DaySkipped(aggregate_id=str(self.id), occurred_at=at))

    # ------------------------------------------------------------------ the coach (S4.3)

    def coach_started(self, run_id: str, at: datetime) -> None:
        self._ensure_open()
        c = self.coach
        self.coach = CoachState(
            CoachStatus.RUNNING, c.source, run_id, c.runs + 1, c.cost_usd, at, None
        )
        self._record(CoachStarted(aggregate_id=str(self.id), occurred_at=at, run_id=run_id))

    def propose(
        self,
        facts: list[Fact],
        suggestions: list[Suggestion],
        *,
        source: CoachSource,
        at: datetime,
        cost_usd: float = 0.0,
        note: str | None = None,
    ) -> None:
        """New suggestions replace the open ones; added and dismissed ones are kept."""
        kept = [s for s in self.suggestions if s.state is not SuggestionState.OPEN]
        taken = {s.id for s in kept}
        fresh, n = [], 0
        for suggestion in suggestions:
            n += 1
            while f"s{n}" in taken:
                n += 1
            fresh.append(_with_id(suggestion, f"s{n}"))
        c = self.coach
        self.facts = tuple(facts)
        self.suggestions = (*kept, *fresh)
        self.coach = CoachState(
            CoachStatus.DONE,
            source,
            c.run_id,
            c.runs,
            round(c.cost_usd + cost_usd, 4),
            c.started_at,
            note,
        )
        self._record(
            SuggestionsProposed(
                aggregate_id=str(self.id), occurred_at=at, source=source, count=len(fresh)
            )
        )

    def suggestion(self, suggestion_id: str) -> Suggestion:
        for s in self.suggestions:
            if s.id == suggestion_id:
                return s
        raise InvalidValue(f"no suggestion {suggestion_id!r} on {self.date}")

    def accept(self, suggestion_id: str, made: str, at: datetime) -> Suggestion:
        """*Add* (PRF-FR-14): the todo or goal is made by the use case; this marks it."""
        self._ensure_open()
        found = self.suggestion(suggestion_id)
        if found.state is not SuggestionState.OPEN:
            raise InvariantViolation(f"that suggestion is already {found.state}")
        accepted = replace(found, state=SuggestionState.ADDED, made=made)
        self.suggestions = tuple(accepted if s.id == suggestion_id else s for s in self.suggestions)
        self._record(
            SuggestionAccepted(
                aggregate_id=str(self.id), occurred_at=at, title=found.title, made=made
            )
        )
        return accepted

    def dismiss(self, suggestion_id: str, at: datetime) -> None:
        self._ensure_open()
        found = self.suggestion(suggestion_id)
        if found.state is SuggestionState.DISMISSED:
            return
        if found.state is SuggestionState.ADDED:
            raise InvariantViolation("an added suggestion can't be dismissed")
        dismissed = replace(found, state=SuggestionState.DISMISSED)
        self.suggestions = tuple(
            dismissed if s.id == suggestion_id else s for s in self.suggestions
        )
        self._record(
            SuggestionDismissed(
                aggregate_id=str(self.id), occurred_at=at, suggestion_id=suggestion_id
            )
        )

    @property
    def start_due(self) -> bool:
        """The start-of-day panel shows until I start or skip it (M4-D2)."""
        return self.status is DayStatus.OPEN and self.started_at is None

    def start(self, planned: list[PlannedTodo], at: datetime) -> None:
        """Retakes the planned snapshot: "planned" is the Today list when I start (M4-D7)."""
        self._ensure_open()
        self.planned = tuple(dict.fromkeys(planned))[:MAX_PLANNED]
        self.planned_at = at
        self.started_at = at
        self._record(
            DayStarted(
                aggregate_id=str(self.id), occurred_at=at, date=self.date, planned=len(self.planned)
            )
        )

    def skip_start(self, at: datetime) -> None:
        """Skip the panel for today; the snapshot taken when the day opened stays."""
        if self.started_at is not None:
            return
        self.started_at = at
        self._record(
            DayStarted(
                aggregate_id=str(self.id),
                occurred_at=at,
                date=self.date,
                planned=len(self.planned),
                skipped=True,
            )
        )


def _with_id(s: Suggestion, new_id: str) -> Suggestion:
    return replace(s, id=new_id)

    # ------------------------------------------------------------------ start of day (S4.4)
