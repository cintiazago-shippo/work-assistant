"""The work day and the daily review record (M4-D6, M4-D7, S4.1)."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from work_assistant.modules.performance.domain.day import (
    ChoiceKind,
    DailyReview,
    DayClosed,
    DayEdited,
    DayOpened,
    DaySkipped,
    DayStarted,
    DayStatus,
    PlannedTodo,
    TodoChoice,
    TopItem,
    WorkDay,
    parse_day_start,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation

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


def opened() -> DailyReview:
    review = DailyReview.open(date(2026, 12, 16), [], datetime(2026, 12, 16, 7, tzinfo=UTC))
    review.pull_events()
    return review


AT = datetime(2026, 12, 16, 21, tzinfo=UTC)


def test_prf_fr_12_reflections_energy_and_top3_while_open() -> None:
    review = opened()
    review.edit(at=AT, went_well="Planner nailed it", energy=4, top3=[TopItem("Review #418")])
    assert (review.went_well, review.energy, [t.title for t in review.top3]) == (
        "Planner nailed it",
        4,
        ["Review #418"],
    )
    (event,) = review.pull_events()
    assert isinstance(event, DayEdited)
    review.edit(at=AT, went_well="Planner nailed it")  # no change, no event
    assert review.pull_events() == []
    review.edit(at=AT, clear_energy=True)
    assert review.energy is None
    with pytest.raises(InvalidValue, match="1 to 5"):
        review.edit(at=AT, energy=6)
    with pytest.raises(InvalidValue, match="at most 3"):
        review.edit(at=AT, top3=[TopItem(str(i)) for i in range(4)])
    with pytest.raises(InvalidValue, match="needs a title"):
        TopItem("  ")


def test_m4_d3_unfinished_todos_move_to_tomorrow_unless_chosen() -> None:
    review = opened()
    assert review.choice_for("t1") == TodoChoice(ChoiceKind.MOVE_TOMORROW)
    review.choose("t1", TodoChoice(ChoiceKind.DROP), AT)
    review.choose("t2", TodoChoice(ChoiceKind.RESCHEDULE, date(2026, 12, 21)), AT)
    assert review.choice_for("t1").kind is ChoiceKind.DROP
    assert review.choice_for("t2").due == date(2026, 12, 21)
    with pytest.raises(InvalidValue):
        TodoChoice(ChoiceKind.RESCHEDULE)
    with pytest.raises(InvalidValue):
        TodoChoice(ChoiceKind.DROP, date(2026, 12, 21))


def test_p5_close_keeps_the_snapshot_and_reopens_until_the_next_close() -> None:
    review = opened()
    review.close({"v": 1}, todos_done=6, todos_planned=9, prs_merged=2, at=AT)
    assert (review.status, review.closed_at, review.closing) == (DayStatus.CLOSED, AT, {"v": 1})
    (event,) = review.pull_events()
    assert isinstance(event, DayClosed)
    assert event.activity().summary == "Closed the day: 6 of 9 planned todos done, 2 PRs merged"

    with pytest.raises(InvariantViolation, match="reopen it"):
        review.edit(at=AT, went_well="late")
    with pytest.raises(InvariantViolation, match="next day"):
        review.reopen(AT, next_day_closed=True)
    review.reopen(AT, next_day_closed=False)
    assert (review.status, review.reopened_at) == (DayStatus.OPEN, AT)
    with pytest.raises(InvariantViolation, match="isn't closed"):
        review.reopen(AT, next_day_closed=False)


def test_m4_d8_skip_an_open_day() -> None:
    review = opened()
    review.skip(AT)
    assert review.status is DayStatus.SKIPPED
    assert isinstance(review.pull_events()[0], DaySkipped)


# ---------------------------------------------------------------- start of the day (S4.4)


def test_dsh_fr_07_starting_retakes_the_snapshot_once() -> None:
    at = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    review = DailyReview.open(date(2026, 12, 16), [PlannedTodo("a", "A", "none")], at)
    review.pull_events()
    assert review.start_due

    later = at + timedelta(hours=1)
    review.start([PlannedTodo("a", "A", "none"), PlannedTodo("b", "B", "high")], later)

    assert [p.todo_id for p in review.planned] == ["a", "b"]
    assert (review.planned_at, review.started_at, review.start_due) == (later, later, False)
    [event] = review.pull_events()
    assert isinstance(event, DayStarted)
    assert event.activity().summary == "Started the day: 2 todos planned"


def test_skipping_the_start_keeps_the_snapshot() -> None:
    at = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    review = DailyReview.open(date(2026, 12, 16), [PlannedTodo("a", "A", "none")], at)
    review.pull_events()

    review.skip_start(at + timedelta(minutes=1))
    review.skip_start(at + timedelta(minutes=2))  # once

    assert not review.start_due
    assert [p.todo_id for p in review.planned] == ["a"]
    [event] = review.pull_events()
    assert isinstance(event, DayStarted)
    assert event.skipped


def test_a_closed_day_cannot_start() -> None:
    at = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    review = DailyReview.open(date(2026, 12, 16), [], at)
    review.skip(at)
    assert not review.start_due
    with pytest.raises(InvariantViolation):
        review.start([], at)


@pytest.mark.parametrize(
    ("done", "planned", "added", "summary"),
    [
        (2, 4, 1, "Closed the day: 2 of 4 planned todos done, plus 1 added"),
        (0, 0, 3, "Closed the day: 3 todos done"),
        (0, 0, 1, "Closed the day: 1 todo done"),
    ],
)
def test_the_close_line_counts_planned_and_added_apart(
    done: int, planned: int, added: int, summary: str
) -> None:
    event = DayClosed(
        aggregate_id="day_1",
        occurred_at=AT,
        date=AT.date(),
        todos_done=done,
        todos_planned=planned,
        todos_added_done=added,
        prs_merged=None,
    )
    assert event.activity().summary == summary
