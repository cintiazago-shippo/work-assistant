"""The reminder to close the day (F6 PRF-FR-10; M4-D5, D14-D16; S4.5)."""

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from tests.unit.modules.performance.test_day_summary import NOW, TODAY, World
from work_assistant.modules.performance.application.reminder import (
    GetReminderHandler,
    ReminderShownHandler,
    SetReminder,
    SetReminderHandler,
)
from work_assistant.modules.performance.application.start import (
    GetStartHandler,
    SkipStartHandler,
    StartDay,
    StartDayHandler,
)
from work_assistant.modules.performance.domain.reminder import (
    Reminder,
    ReminderChanged,
    ReminderShown,
    describe_days,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation

TZ = ZoneInfo("America/Sao_Paulo")  # UTC-3, no DST

START = time(4, 0)
THU = date(2026, 12, 17)  # a Thursday


def local(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=TZ).astimezone(UTC)


def on(at: time = time(18, 0), days: frozenset[int] = frozenset(range(5))) -> Reminder:
    reminder = Reminder.unanswered()
    reminder.set(enabled=True, at=at, weekdays=days, now=local(THU, 9))
    reminder.pull_events()
    return reminder


def next_at(reminder: Reminder, now: datetime, *, closed: bool = False) -> datetime | None:
    return reminder.next_at(now, starts_at=START, tz=TZ, today_closed=closed)


def test_m4_d16_unanswered_until_set_and_off_means_no_reminder() -> None:
    reminder = Reminder.unanswered()
    assert not reminder.answered
    assert next_at(reminder, local(THU, 9)) is None

    reminder.set(enabled=False, at=time(18, 0), weekdays=frozenset(), now=local(THU, 9))

    assert reminder.answered
    assert reminder.weekdays == frozenset(range(5))  # kept for next time
    assert next_at(reminder, local(THU, 9)) is None
    [event] = reminder.pull_events()
    assert isinstance(event, ReminderChanged)
    assert event.activity().summary == "Reminder to close the day turned off"


def test_setting_logs_the_change_once() -> None:
    reminder = on()
    reminder.set(enabled=True, at=time(18, 0), weekdays=frozenset(range(5)), now=local(THU, 10))
    assert reminder.pull_events() == []
    reminder.set(enabled=True, at=time(17, 30), weekdays=frozenset({0, 2}), now=local(THU, 10))
    [event] = reminder.pull_events()
    assert isinstance(event, ReminderChanged)
    assert event.activity().summary == "Reminder to close the day: 17:30, Mon, Wed"


@pytest.mark.parametrize(
    ("at", "days"),
    [(time(18, 0, 30), frozenset({0})), (time(18, 0), frozenset({7})), (time(18, 0), frozenset())],
)
def test_invalid_settings(at: time, days: frozenset[int]) -> None:
    with pytest.raises(InvalidValue):
        Reminder.unanswered().set(enabled=True, at=at, weekdays=days, now=local(THU, 9))


def test_m4_d5_today_at_the_time_when_the_day_is_open() -> None:
    assert next_at(on(), local(THU, 9)) == local(THU, 18)


def test_m4_d5_none_today_once_closed_or_shown() -> None:
    friday = date(2026, 12, 18)
    assert next_at(on(), local(THU, 9), closed=True) == local(friday, 18)
    reminder = on()
    reminder.shown(THU, local(THU, 18))
    assert next_at(reminder, local(THU, 18, 1)) == local(friday, 18)
    assert isinstance(reminder.pull_events()[0], ReminderShown)
    with pytest.raises(InvariantViolation):
        reminder.shown(THU, local(THU, 19))


def test_m4_d14_a_missed_time_is_due_now_until_the_day_ends() -> None:
    reminder = on()
    late = local(THU, 22, 40)
    assert next_at(reminder, late) == late
    after_midnight = local(date(2026, 12, 18), 2)  # still Thursday's work day
    assert next_at(reminder, after_midnight) == after_midnight
    assert next_at(reminder, local(date(2026, 12, 18), 4, 1)) == local(date(2026, 12, 18), 18)


def test_weekends_are_skipped_and_a_late_reminder_belongs_to_the_day_before() -> None:
    friday_night = local(date(2026, 12, 18), 18, 0)
    reminder = on()
    reminder.shown(date(2026, 12, 18), friday_night)
    assert next_at(reminder, friday_night) == local(date(2026, 12, 21), 18)  # Monday

    late = on(at=time(1, 30), days=frozenset({3}))  # Thursday's work day, at 01:30 Friday
    assert next_at(late, local(THU, 9)) == local(date(2026, 12, 18), 1, 30)


def test_days_read_naturally() -> None:
    assert describe_days(frozenset(range(7))) == "every day"
    assert describe_days(frozenset({5, 6})) == "weekends"
    assert describe_days(frozenset(range(5))) == "Mon\u2013Fri"


# ---------------------------------------------------------------- use cases


async def test_m4_d16_only_start_the_day_saves_the_answer() -> None:
    world = World()
    assert not (await world.handler(GetStartHandler)()).reminder_asked
    await world.handler(SkipStartHandler)()
    assert not (await world.handler(GetStartHandler)()).reminder_asked

    world2 = World()
    await world2.handler(StartDayHandler)(
        StartDay(reminder=SetReminder(True, time(17, 30), frozenset({0, 1, 2})))
    )
    assert (await world2.handler(GetStartHandler)()).reminder_asked
    view = await world2.handler(GetReminderHandler)()
    assert (view.enabled, view.at, view.weekdays) == (True, time(17, 30), [0, 1, 2])


async def test_m4_d5_reminder_due_shows_once_and_not_once_closed() -> None:
    world = World()  # Wednesday 18:00
    get = world.handler(GetReminderHandler)
    assert (await get()).next_at is None

    view = await world.handler(SetReminderHandler)(SetReminder(True, time(17, 0)))
    assert view.answered
    assert view.next_at == NOW.astimezone(UTC)  # 17:00 passed: due now (M4-D14)
    assert view.message is not None

    shown = world.handler(ReminderShownHandler)
    view = await shown(TODAY)
    assert view.next_at == datetime(2026, 12, 17, 17, 0, tzinfo=TZ)
    assert view.message is None
    with pytest.raises(InvariantViolation):
        await shown(TODAY)

    await world.handler(SetReminderHandler)(SetReminder(True, time(19, 0)))
    await world.handler(GetStartHandler)()  # the day's record
    world.days.store[TODAY].skip(NOW)  # closed or skipped: nothing more today
    view = await get()
    assert view.today_closed
    assert view.next_at == datetime(2026, 12, 17, 19, 0, tzinfo=TZ)


async def test_reminder_shown_needs_a_reminder_on() -> None:
    world = World()
    with pytest.raises(InvalidValue):
        await world.handler(ReminderShownHandler)(TODAY)
