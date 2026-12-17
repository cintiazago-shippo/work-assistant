"""The start of the day (F1 DSH-FR-07, F7 TOD-FR-06; M4-D2, D7, D8, D11-D13; S4.4)."""

from datetime import UTC, date, datetime, timedelta

import pytest

from tests.unit.modules.performance.test_day_summary import NOW, TODAY, TZ, World, todo
from work_assistant.modules.performance.application.day_review import (
    CloseDayHandler,
    EditDay,
    EditDayHandler,
)
from work_assistant.modules.performance.application.ports import TodoRow
from work_assistant.modules.performance.application.start import (
    GetStartHandler,
    NewGoal,
    SkipDayHandler,
    SkipStartHandler,
    StartDay,
    StartDayHandler,
)
from work_assistant.modules.performance.domain.day import DailyReview, DayStatus, TopItem
from work_assistant.modules.performance.domain.goal import Goal, GoalKind
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.values import Period, PeriodKind

YESTERDAY = TODAY - timedelta(days=1)


def due(i: str, day: date) -> TodoRow:
    return TodoRow(i, f"todo {i}", "none", day, NOW - timedelta(days=3), None)


def day_goal(title: str, target: int | None = None) -> Goal:
    return Goal.create(
        title=title,
        period=Period.containing(PeriodKind.DAY, TODAY),
        kind=GoalKind.COUNTER if target else GoalKind.CHECKBOX,
        target=target,
        at=NOW,
    )


@pytest.fixture
def world() -> World:
    return World()


async def test_dsh_fr_07_the_panel_is_due_until_started(world: World) -> None:
    world.todos.today = [due("old", TODAY - timedelta(days=4)), due("y", YESTERDAY), todo("t")]
    world.goals.goals = [day_goal("Plan at most 2 todos"), day_goal("Ship it")]

    panel = await world.handler(GetStartHandler)()

    assert panel.due
    assert panel.date == TODAY
    assert panel.next_boundary == datetime(2026, 12, 17, 4, 0, tzinfo=TZ)
    # M4-D13: overdue from the previous work day ticked, older unticked
    assert [(o.id, o.ticked) for o in panel.overdue] == [("old", False), ("y", True)]
    assert panel.today_count == 1
    assert panel.plan_limit == 2
    assert [g.title for g in panel.goals] == ["Plan at most 2 todos", "Ship it"]
    assert panel.unclosed is None
    assert panel.yesterday is None


async def test_m4_d7_start_moves_ticked_changes_goals_and_retakes_planned(world: World) -> None:
    world.todos.today = [due("y", YESTERDAY), todo("t")]
    old = day_goal("Old goal")
    world.goals.goals = [old]
    await world.handler(GetStartHandler)()  # 04:00 snapshot
    world.todos.today.append(todo("added at 9"))

    panel = await world.handler(StartDayHandler)(
        StartDay(move=["y"], remove_goals=[str(old.id)], add_goals=[NewGoal("Review 3 PRs", 3)])
    )

    assert world.todos.rescheduled == [(["y"], TODAY)]
    assert old.is_archived
    assert [(g.title, g.kind, g.target) for g in panel.goals] == [
        ("Review 3 PRs", GoalKind.COUNTER, 3)
    ]
    review = world.days.store[TODAY]
    assert [p.todo_id for p in review.planned] == ["y", "t", "added at 9"]
    assert not panel.due
    assert panel.started_at == NOW.astimezone(UTC)


async def test_skip_for_today_keeps_the_04_00_snapshot(world: World) -> None:
    world.todos.today = [todo("t")]
    await world.handler(GetStartHandler)()
    world.todos.today.append(todo("later"))

    panel = await world.handler(SkipStartHandler)()

    assert not panel.due
    assert [p.todo_id for p in world.days.store[TODAY].planned] == ["t"]


async def test_m4_d8_an_unclosed_day_is_offered_and_older_ones_skipped(world: World) -> None:
    for back in (1, 3):
        d = TODAY - timedelta(days=back)
        world.days.store[d] = DailyReview.open(d, [], NOW - timedelta(days=back))

    panel = await world.handler(GetStartHandler)()

    assert panel.unclosed is not None
    assert panel.unclosed.date == YESTERDAY
    assert world.days.store[TODAY - timedelta(days=3)].status is DayStatus.SKIPPED

    await world.handler(SkipDayHandler)(YESTERDAY.isoformat())
    assert world.days.store[YESTERDAY].status is DayStatus.SKIPPED
    assert (await world.handler(GetStartHandler)()).unclosed is None


async def test_only_an_earlier_day_can_be_skipped(world: World) -> None:
    await world.handler(GetStartHandler)()
    with pytest.raises(InvalidValue):
        await world.handler(SkipDayHandler)(TODAY.isoformat())


async def test_m4_d12_yesterdays_top3_is_pinned_and_shown(world: World) -> None:
    world.clock.at = NOW - timedelta(days=1)
    world.todos.today = [due("a", YESTERDAY)]
    await world.open()()
    await world.handler(EditDayHandler)(
        EditDay("today", top3=[TopItem("todo a", "a"), TopItem("Write the doc")])
    )
    await world.handler(CloseDayHandler)("today")
    assert world.todos.pinned == [(["a", "new-0"], TODAY)]

    world.clock.at = NOW
    world.todos.done = [todo("a", done=NOW - timedelta(hours=1))]
    panel = await world.handler(GetStartHandler)()

    assert panel.yesterday is not None
    assert panel.yesterday.date == YESTERDAY
    assert panel.yesterday.closed_at is not None
    assert [(t.title, t.done) for t in panel.yesterday.top3] == [
        ("todo a", True),
        ("Write the doc", False),
    ]
    assert panel.top3_today == ["Write the doc"]


async def test_where_todays_todos_come_from(world: World) -> None:
    world.clock.at = NOW - timedelta(days=1)
    world.todos.today = [due("a", YESTERDAY), due("left", YESTERDAY)]
    await world.open()()
    await world.handler(EditDayHandler)(EditDay("today", top3=[TopItem("todo a", "a")]))
    await world.handler(CloseDayHandler)("today")

    world.clock.at = NOW
    world.todos.today = [due("a", TODAY), due("left", TODAY), due("new", TODAY)]
    panel = await world.handler(GetStartHandler)()

    s = panel.sources
    assert (s.top3, s.carried, s.suggestions, s.due_today) == (1, 1, 0, 1)
