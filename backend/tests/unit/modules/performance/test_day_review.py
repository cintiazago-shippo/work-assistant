"""Closing, reopening and History (M4-D3, D9, D10; P4, P5; S4.2)."""

from datetime import date, timedelta

import pytest

from tests.unit.modules.performance.test_day_summary import NOW, TODAY, World, entry, todo
from work_assistant.modules.performance.application.day_review import (
    ChooseTodoHandler,
    CloseDayHandler,
    EditDay,
    EditDayHandler,
    ListDaysHandler,
    ReopenDayHandler,
)
from work_assistant.modules.performance.application.ports import GitHubDayRows, PullRequestRow
from work_assistant.modules.performance.domain.day import (
    ChoiceKind,
    DailyReview,
    DayStatus,
    TodoChoice,
    TopItem,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation

TOMORROW = TODAY + timedelta(days=1)


@pytest.fixture
def world() -> World:
    w = World()
    w.todos.today = [todo("a"), todo("b"), todo("c"), todo("gone")]
    return w


async def test_m4_d9_edit_saves_reflections_and_top3(world: World) -> None:
    await world.open()()
    view = await world.handler(EditDayHandler)(
        EditDay("today", went_well="Good", energy=3, top3=[TopItem("Review #418", "b")])
    )
    assert (view.went_well, view.energy, view.version) == ("Good", 3, 1)
    assert [t.todo_id for t in view.top3] == ["b"]
    assert view.tomorrow == TOMORROW


async def test_m4_d3_close_applies_choices_and_creates_typed_top3(world: World) -> None:
    await world.open()()
    choose = world.handler(ChooseTodoHandler)
    await choose("today", "b", TodoChoice(ChoiceKind.DROP))
    await choose("today", "c", TodoChoice(ChoiceKind.RESCHEDULE, date(2026, 12, 21)))
    await world.handler(EditDayHandler)(
        EditDay("today", top3=[TopItem("Write the plan review"), TopItem("todo a", "a")])
    )

    view = await world.handler(CloseDayHandler)("today")

    assert world.todos.rescheduled == [(["a", "gone"], TOMORROW), (["c"], date(2026, 12, 21))]
    assert world.todos.dropped == ["b"]
    assert [t.title for t in world.todos.added] == ["Write the plan review"]
    assert view.status == "closed"
    applied = view.applied
    assert applied is not None
    assert (applied.moved_tomorrow, applied.rescheduled, applied.dropped) == (1, 1, 1)
    assert (applied.skipped, applied.top3_created) == (1, 1)
    assert [t.todo_id for t in view.top3] == ["new-0", "a"]
    assert view.can_reopen
    # the closed view is the snapshot: unfinished as it was at close
    assert [t.id for t in view.summary.todos.unfinished] == ["a", "b", "c", "gone"]


async def test_choices_only_while_open_and_after_the_day(world: World) -> None:
    await world.open()()
    with pytest.raises(InvalidValue, match="after this one"):
        await world.handler(ChooseTodoHandler)(
            "today", "a", TodoChoice(ChoiceKind.RESCHEDULE, TODAY)
        )
    await world.handler(CloseDayHandler)("today")
    with pytest.raises(InvariantViolation):
        await world.handler(EditDayHandler)(EditDay("today", went_well="late"))
    with pytest.raises(InvalidValue, match="closed"):
        await world.handler(CloseDayHandler)("today")


async def test_m4_d10_work_after_closing_is_flagged(world: World) -> None:
    await world.open()()
    world.clock.at = NOW
    await world.handler(CloseDayHandler)("today")
    later = NOW + timedelta(hours=3)
    world.todos.done = [todo("a", done=later)]
    world.activity.rows = [entry("agents.run_finished", "r1", "Agent run finished", cost_usd=1)]
    pr = PullRequestRow("goshippo/rating", 1, "x", "u", later)
    world.github.rows = GitHubDayRows([pr], [], [], later)

    view = await world.get()("today")

    after = view.after_close
    assert after is not None
    assert ([t.id for t in after.todos_done], after.runs, len(after.merged)) == (["a"], 1, 1)
    assert after.count == 3


async def test_p5_reopen_until_the_next_day_closes(world: World) -> None:
    await world.open()()
    await world.handler(CloseDayHandler)("today")
    view = await world.handler(ReopenDayHandler)("today")
    assert (view.status, view.can_reopen) == ("open", False)

    yesterday = DailyReview.open(TODAY - timedelta(days=1), [], NOW - timedelta(days=1))
    yesterday.close({}, todos_done=0, todos_planned=0, prs_merged=None, at=NOW)
    world.days.store[yesterday.date] = yesterday
    await world.handler(CloseDayHandler)("today")  # today closed: yesterday can't reopen
    with pytest.raises(InvariantViolation, match="next day"):
        await world.handler(ReopenDayHandler)(str(yesterday.date))


async def test_prf_fr_15_history_month_rows_and_totals(world: World) -> None:
    await world.open()()
    await world.handler(EditDayHandler)(EditDay("today", went_well="Line one\nline two", energy=4))
    await world.handler(CloseDayHandler)("today")
    skipped = DailyReview.open(TODAY - timedelta(days=2), [], NOW - timedelta(days=2))
    skipped.skip(NOW)
    world.days.store[skipped.date] = skipped

    month = await world.handler(ListDaysHandler)("2026-12")

    assert [(r.date, r.status) for r in month.rows] == [
        (TODAY, "closed"),
        (skipped.date, DayStatus.SKIPPED.value),
    ]
    assert month.rows[0].went_well == "Line one"
    assert (month.rows[0].todos_planned, month.rows[0].energy) == (4, 4)
    assert (month.days_closed, month.days_skipped, month.energy_avg) == (1, 1, 4.0)
    assert month.planned_done_pct == 0
    with pytest.raises(InvalidValue, match="hasn't started"):
        await world.handler(ListDaysHandler)("2027-01")
