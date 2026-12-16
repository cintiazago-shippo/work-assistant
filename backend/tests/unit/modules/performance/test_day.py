"""The work day and the daily review record (M4-D6, M4-D7, S4.1)."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from work_assistant.modules.performance.domain.day import (
    DailyReview,
    DayOpened,
    DayStatus,
    PlannedTodo,
    WorkDay,
    parse_day_start,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue

SAO_PAULO = ZoneInfo("America/Sao_Paulo")
NEW_YORK = ZoneInfo("America/New_York")
FOUR = time(4, 0)


def test_prf_fr_11_a_day_runs_from_4am_to_4am() -> None:
    day = WorkDay(date(2026, 12, 16), FOUR, SAO_PAULO)
    assert day.start == datetime(2026, 12, 16, 7, 0, tzinfo=UTC)  # 04:00 at UTC-3
    assert day.end == datetime(2026, 12, 17, 7, 0, tzinfo=UTC)
    assert day.contains(datetime(2026, 12, 17, 6, 59, tzinfo=UTC))
    assert not day.contains(day.end)


def test_work_at_2am_counts_for_the_day_before() -> None:
    two_am = datetime(2026, 12, 17, 2, 0, tzinfo=SAO_PAULO)
    assert WorkDay.containing(two_am, FOUR, SAO_PAULO).date == date(2026, 12, 16)
    four_am = datetime(2026, 12, 17, 4, 0, tzinfo=SAO_PAULO)
    assert WorkDay.containing(four_am, FOUR, SAO_PAULO).date == date(2026, 12, 17)


def test_dst_nights_are_23_and_25_hours_long() -> None:
    spring = WorkDay(date(2026, 3, 7), FOUR, NEW_YORK)  # clocks jump at 02:00 on Mar 8
    assert spring.end - spring.start == timedelta(hours=23)
    autumn = WorkDay(date(2026, 10, 31), FOUR, NEW_YORK)  # clocks go back on Nov 1
    assert autumn.end - autumn.start == timedelta(hours=25)


def test_a_boundary_in_the_dst_gap_moves_to_the_first_valid_minute() -> None:
    day = WorkDay(date(2026, 3, 8), time(2, 30), NEW_YORK)  # 02:30 doesn't exist that night
    assert day.start.astimezone(NEW_YORK).replace(tzinfo=None) == datetime(2026, 3, 8, 3, 0)


def test_parse_day_start() -> None:
    assert parse_day_start("04:00") == FOUR
    assert parse_day_start(" 23:30 ") == time(23, 30)
    for bad in ("4am", "25:00", "04:00:30"):
        with pytest.raises(InvalidValue):
            parse_day_start(bad)


def test_m4_d7_opening_a_day_keeps_the_planned_snapshot() -> None:
    at = datetime(2026, 12, 16, 7, 5, tzinfo=UTC)
    todo = PlannedTodo("t1", "Review PR #418", "high")
    review = DailyReview.open(date(2026, 12, 16), [todo, todo, PlannedTodo("t2", "x", "none")], at)
    assert review.status is DayStatus.OPEN
    assert [p.todo_id for p in review.planned] == ["t1", "t2"]
    assert review.planned_ids == {"t1", "t2"}
    assert review.planned_at == at
    (event,) = review.pull_events()
    assert isinstance(event, DayOpened)
    assert (event.date, event.planned) == (date(2026, 12, 16), 2)
