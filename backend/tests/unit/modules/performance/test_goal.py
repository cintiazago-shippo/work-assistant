"""Goal rules (F6 PRF-FR-01..03)."""

from datetime import UTC, date, datetime

import pytest

from work_assistant.modules.performance.domain.goal import (
    Goal,
    GoalAchieved,
    GoalCreated,
    GoalKind,
    GoalProgressed,
    GoalRestored,
    GoalStatus,
)
from work_assistant.modules.performance.domain.progress import (
    TODO_COMPLETED,
    TODO_REOPENED,
    count_closed_todos,
)
from work_assistant.shared_kernel.domain.activity import ActivityEvent
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.values import Period, PeriodKind

NOW = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)
TUESDAY = date(2026, 12, 8)
DAY = Period.containing(PeriodKind.DAY, TUESDAY)
WEEK = Period.containing(PeriodKind.WEEK, TUESDAY)
MONTH = Period.containing(PeriodKind.MONTH, TUESDAY)


def goal(
    kind: GoalKind = GoalKind.COUNTER,
    target: int | None = 3,
    period: Period = DAY,
    parent: Goal | None = None,
) -> Goal:
    created = Goal.create(
        title="Merge PRs", period=period, kind=kind, target=target, at=NOW, parent=parent
    )
    created.pull_events()
    return created


def test_prf_fr_01_create_a_week_goal() -> None:
    created = Goal.create(
        title="  Review  PRs ", period=WEEK, kind=GoalKind.COUNTER, target=5, at=NOW
    )

    assert (created.title, created.period.start, created.target, created.progress) == (
        "Review PRs",
        date(2026, 12, 7),  # Monday
        5,
        0,
    )
    [event] = created.pull_events()
    assert isinstance(event, GoalCreated)


@pytest.mark.parametrize(
    ("kind", "target", "message"),
    [
        (GoalKind.COUNTER, None, "target"),
        (GoalKind.TODOS_CLOSED, 0, "target"),
        (GoalKind.COUNTER, 1001, "target"),
        (GoalKind.CHECKBOX, 3, "no target"),
    ],
)
def test_targets_are_checked(kind: GoalKind, target: int | None, message: str) -> None:
    with pytest.raises(InvalidValue, match=message):
        Goal.create(title="x", period=DAY, kind=kind, target=target, at=NOW)


def test_prf_fr_02_counter_progress_and_achievement_once() -> None:
    counter = goal()

    counter.set_progress(2, NOW)
    counter.set_progress(3, NOW)
    counter.set_progress(4, NOW)  # beyond the target: still achieved, no second GoalAchieved

    events = counter.pull_events()
    assert [type(e) for e in events] == [
        GoalProgressed,
        GoalProgressed,
        GoalAchieved,
        GoalProgressed,
    ]
    achieved = events[2]
    assert isinstance(achieved, ActivityEvent)
    assert achieved.activity().kind == "performance.goal_achieved"
    assert counter.achieved


def test_prf_fr_02_checkbox_goals_are_ticked() -> None:
    box = goal(GoalKind.CHECKBOX, None)

    box.check(True, NOW)
    assert (box.progress, box.target, box.achieved) == (1, 1, True)
    box.check(False, NOW)
    assert not box.achieved
    with pytest.raises(InvariantViolation, match="checkbox"):
        goal().check(True, NOW)


def test_prf_fr_02_only_the_activity_log_moves_automatic_goals() -> None:
    auto = goal(GoalKind.TODOS_CLOSED, 2)

    with pytest.raises(InvariantViolation, match="typed progress"):
        auto.set_progress(1, NOW)
    auto.count(2, NOW)
    assert auto.achieved
    with pytest.raises(InvariantViolation, match="by hand"):
        goal().count(1, NOW)


def test_lowering_the_target_can_achieve_a_goal() -> None:
    counter = goal(target=5)
    counter.set_progress(3, NOW)
    counter.pull_events()

    counter.edit(at=NOW, target=3)

    assert [type(e) for e in counter.pull_events()] == [GoalProgressed, GoalAchieved]


@pytest.mark.parametrize(
    ("child", "parent", "ok"),
    [
        (DAY, WEEK, True),
        (DAY, MONTH, True),
        (WEEK, MONTH, True),
        (WEEK, DAY, False),
        (DAY, DAY, False),
        (MONTH, MONTH, False),
        (DAY, Period.containing(PeriodKind.WEEK, date(2026, 12, 20)), False),  # other week
    ],
)
def test_prf_fr_03_roll_up_into_a_longer_period_that_contains_it(
    child: Period, parent: Period, ok: bool
) -> None:
    parent_goal = goal(period=parent)
    if ok:
        assert goal(period=child, parent=parent_goal).parent_id == parent_goal.id
    else:
        with pytest.raises(InvalidValue):
            goal(period=child, parent=parent_goal)


def test_archived_goals_do_not_change() -> None:
    archived = goal()
    archived.archive(NOW)

    with pytest.raises(InvariantViolation, match="archived"):
        archived.set_progress(1, NOW)
    archived_week = goal(period=WEEK)
    archived_week.archive(NOW)
    with pytest.raises(InvalidValue, match="archived"):
        goal(period=DAY, parent=archived_week)


@pytest.mark.parametrize(
    ("entries", "count"),
    [
        ([], 0),
        ([(TODO_COMPLETED, "a"), (TODO_COMPLETED, "b")], 2),
        ([(TODO_COMPLETED, "a"), (TODO_REOPENED, "a")], 0),
        ([(TODO_COMPLETED, "a"), (TODO_REOPENED, "a"), (TODO_COMPLETED, "a")], 1),
        ([(TODO_REOPENED, "a")], 0),  # completed in an earlier period
    ],
)
def test_prf_fr_02_closed_todos_are_counted_once(
    entries: list[tuple[str, str]], count: int
) -> None:
    assert count_closed_todos(entries) == count


def test_s2_9_restore_brings_an_archived_goal_back() -> None:
    archived = goal()
    archived.archive(NOW)
    archived.pull_events()

    archived.restore(NOW)
    assert archived.status is GoalStatus.ACTIVE
    [event] = archived.pull_events()
    assert isinstance(event, GoalRestored)

    archived.restore(NOW)  # already active: nothing happens
    assert archived.pull_events() == []
    archived.set_progress(1, NOW)  # changes are allowed again
