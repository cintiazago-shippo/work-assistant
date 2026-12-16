"""The work day and its daily review (F6 PRF-FR-10..15, M4-D6, M4-D7). Pure Python."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from typing import ClassVar
from zoneinfo import ZoneInfo

from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId

DEFAULT_DAY_START = time(4, 0)
MAX_PLANNED = 200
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


class DayStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    SKIPPED = "skipped"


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


EVENT_TYPES: tuple[type[DomainEvent], ...] = (DayOpened,)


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
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.date = date
        self.status = status
        self.opened_at = opened_at
        self.planned = planned
        self.planned_at = planned_at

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
