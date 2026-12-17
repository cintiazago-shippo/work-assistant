"""The reminder to close the day (F6 PRF-FR-10, M4-D5, D14-D16, S4.5). Pure Python."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import ClassVar
from zoneinfo import ZoneInfo

from work_assistant.modules.performance.domain.day import WorkDay
from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityRecord
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId
from work_assistant.shared_kernel.domain.values import WorkItemRef

DEFAULT_AT = time(18, 0)
WEEKDAYS = frozenset(range(5))  # Mon-Fri; 0 = Monday, as date.weekday()
_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def describe_days(days: frozenset[int]) -> str:
    """'Mon-Fri' (with an en dash), 'every day', 'weekends', or 'Mon, Wed'."""
    if days == frozenset(range(7)):
        return "every day"
    if days == WEEKDAYS:
        return "Mon\u2013Fri"
    if days == frozenset({5, 6}):
        return "weekends"
    return ", ".join(_NAMES[d] for d in sorted(days))


class ReminderId(EntityId):
    prefix = "rem"


@dataclass(frozen=True, kw_only=True)
class ReminderChanged(ActivityEvent):
    event_type: ClassVar[str] = "Performance.ReminderChanged"
    enabled: bool
    at: str  # HH:MM
    weekdays: tuple[int, ...]

    def activity(self) -> ActivityRecord:
        summary = (
            f"Reminder to close the day: {self.at}, {describe_days(frozenset(self.weekdays))}"
            if self.enabled
            else "Reminder to close the day turned off"
        )
        return ActivityRecord(
            kind="performance.reminder_changed",
            item=WorkItemRef("performance", "reminder", self.aggregate_id),
            summary=summary,
            metadata={
                "enabled": self.enabled,
                "at": self.at,
                "weekdays": ",".join(map(str, self.weekdays)),
            },
        )


@dataclass(frozen=True, kw_only=True)
class ReminderShown(DomainEvent):
    """The notification showed for that work day. Not an activity entry."""

    event_type: ClassVar[str] = "Performance.ReminderShown"
    day: date


EVENT_TYPES: tuple[type[DomainEvent], ...] = (ReminderChanged, ReminderShown)


class Reminder(AggregateRoot[ReminderId]):
    """One per user. Not answered yet (``answered_at`` None) = the start-of-day panel asks
    (M4-D16); off = no notification."""

    def __init__(
        self,
        id: ReminderId,  # noqa: A002
        *,
        enabled: bool = False,
        at: time = DEFAULT_AT,
        weekdays: frozenset[int] = WEEKDAYS,
        answered_at: datetime | None = None,
        last_shown_on: date | None = None,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.enabled = enabled
        self.at = at
        self.weekdays = weekdays
        self.answered_at = answered_at
        self.last_shown_on = last_shown_on

    @staticmethod
    def unanswered() -> "Reminder":
        return Reminder(ReminderId.new())

    @property
    def answered(self) -> bool:
        return self.answered_at is not None

    def set(self, *, enabled: bool, at: time, weekdays: frozenset[int], now: datetime) -> None:
        """My answer, from the panel or Settings. Off keeps the time and days for next time."""
        if at.second or at.microsecond or at.tzinfo:
            raise InvalidValue("the reminder time is HH:MM")
        if any(d not in range(7) for d in weekdays):
            raise InvalidValue("weekdays are 0 (Monday) to 6 (Sunday)")
        if enabled and not weekdays:
            raise InvalidValue("pick at least one day, or turn the reminder off")
        changed = (enabled, at, weekdays) != (self.enabled, self.at, self.weekdays)
        first = self.answered_at is None
        self.enabled, self.at, self.answered_at = enabled, at, now
        if weekdays:
            self.weekdays = weekdays
        if changed or first:
            self._record(
                ReminderChanged(
                    aggregate_id=str(self.id),
                    occurred_at=now,
                    enabled=enabled,
                    at=at.strftime("%H:%M"),
                    weekdays=tuple(sorted(self.weekdays)),
                )
            )

    def shown(self, day: date, now: datetime) -> None:
        """Once per work day, also across a relaunch."""
        if self.last_shown_on == day:
            raise InvariantViolation(f"the reminder already showed for {day}")
        self.last_shown_on = day
        self._record(ReminderShown(aggregate_id=str(self.id), occurred_at=now, day=day))

    def next_at(
        self, now: datetime, *, starts_at: time, tz: ZoneInfo, today_closed: bool
    ) -> datetime | None:
        """When the notification should show next: today's time if today is one of my days,
        the day is open and it hasn't shown; a time already past today is due now, until the
        day ends (M4-D14). Else the next day's time. None when off."""
        if not self.enabled or not self.weekdays:
            return None
        today = WorkDay.containing(now, starts_at, tz)
        for offset in range(8):
            day = WorkDay(today.date + timedelta(days=offset), starts_at, tz)
            if day.date.weekday() not in self.weekdays:
                continue
            if offset == 0:
                if today_closed or self.last_shown_on == day.date:
                    continue
                return max(day.at(self.at), now)
            return day.at(self.at)
        return None  # pragma: no cover - a day of the week always matches
