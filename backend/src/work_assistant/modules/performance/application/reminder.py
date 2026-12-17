"""The reminder to close the day (F6 PRF-FR-10; M4-D5, D14-D16; S4.5).

The Electron main process owns the timer: it reads ``next_at`` and, when it fires, reads the
reminder again (still due?), shows the notification and reports it shown.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time

from work_assistant.modules.performance.application.days import _DayService
from work_assistant.modules.performance.application.ports import PerformanceUnitOfWork
from work_assistant.modules.performance.domain.day import DayStatus
from work_assistant.modules.performance.domain.reminder import (
    DEFAULT_AT,
    WEEKDAYS,
    Reminder,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue


@dataclass(frozen=True)
class SetReminder:
    enabled: bool
    at: time = DEFAULT_AT
    weekdays: frozenset[int] = field(default_factory=lambda: WEEKDAYS)


@dataclass(frozen=True)
class ReminderView:
    enabled: bool
    at: time
    weekdays: list[int]
    #: False until I answer it in the start-of-day panel or Settings (M4-D16).
    answered: bool
    #: The work day it is now, for ``:shown``.
    day: date
    today_closed: bool
    #: When the notification should show next; now or earlier = due (M4-D14). None: off.
    next_at: datetime | None
    #: The notification's text, only while it's due: "6 of 9 planned todos done".
    message: str | None = None


async def save_reminder(uow: PerformanceUnitOfWork, cmd: SetReminder, now: datetime) -> None:
    """My answer (M4-D16): creates the one reminder or changes it."""
    reminder = await uow.reminder.get()
    created = reminder is None
    reminder = reminder or Reminder.unanswered()
    reminder.set(enabled=cmd.enabled, at=cmd.at, weekdays=cmd.weekdays, now=now)
    if created:
        await uow.reminder.add(reminder)
    else:
        await uow.reminder.save(reminder)


class _ReminderService(_DayService):
    async def _view(self) -> ReminderView:
        today = self._today()
        now = self._clock.now()
        async with self._uow() as uow:
            reminder = await uow.reminder.get() or Reminder.unanswered()
            record = await uow.days.by_date(today.date)
        closed = record is not None and record.status is not DayStatus.OPEN
        next_at = reminder.next_at(now, starts_at=today.starts_at, tz=today.tz, today_closed=closed)
        message = None
        if next_at is not None and next_at <= now:
            summary = await self._summary(today, record, with_github=False)
            t = summary.todos
            message = (
                f"{t.done_of_planned} of {t.planned} planned todos done"
                if t.planned
                else "Close it to get tomorrow's suggestions"
            )
        return ReminderView(
            enabled=reminder.enabled,
            at=reminder.at,
            weekdays=sorted(reminder.weekdays),
            answered=reminder.answered,
            day=today.date,
            today_closed=closed,
            next_at=next_at,
            message=message,
        )


class GetReminderHandler(_ReminderService):
    async def __call__(self) -> ReminderView:
        return await self._view()


class SetReminderHandler(_ReminderService):
    """From Settings → Performance (and the panel, through *Start the day*)."""

    async def __call__(self, cmd: SetReminder) -> ReminderView:
        async with self._uow() as uow:
            await save_reminder(uow, cmd, self._clock.now())
            await uow.commit()
        return await self._view()


class ReminderShownHandler(_ReminderService):
    """The notification showed for ``day``: once per work day, also across a relaunch.
    Raises ``InvariantViolation`` (409) when it already showed, ``InvalidValue`` (422) when
    the reminder is off."""

    async def __call__(self, day: date) -> ReminderView:
        async with self._uow() as uow:
            reminder = await uow.reminder.get()
            if reminder is None or not reminder.enabled:
                raise InvalidValue("there is no reminder to show")
            reminder.shown(day, self._clock.now())
            await uow.reminder.save(reminder)
            await uow.commit()
        return await self._view()
