"""Plan steps at work (TSK-FR-04, 05, 08; M3-D1, D2, D19, D24, D25)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest

from work_assistant.modules.tasks.domain.plan import PlanDraft, StepDraft
from work_assistant.modules.tasks.domain.repos import TaskRepo
from work_assistant.modules.tasks.domain.steps import StepStatus, slug, step_branch
from work_assistant.modules.tasks.domain.task import (
    JiraSnapshot,
    StepFinished,
    StepsStopped,
    StepStarted,
    Task,
    TaskStatus,
    TaskStatusChanged,
)
from work_assistant.shared_kernel.domain.errors import InvariantViolation, NotFound

NOW = datetime(2026, 12, 15, 13, 0, tzinfo=UTC)
LATER = NOW + timedelta(minutes=5)
API = TaskRepo("/p/api", "api", "main")
RATING = TaskRepo("/p/rating", "rating", "main")


def planned(*, approve: bool = True, jira: bool = True) -> Task:
    """Three steps: 1 and 3 in api, 2 in rating."""
    t = Task.create(
        title="Rate cache warm-up",
        at=NOW,
        jira=JiraSnapshot("CET-102", "https://x/CET-102", project="CET") if jira else None,
    )
    t.set_repos((API, RATING), NOW)
    t.planning_started("run_plan", NOW)
    t.run_finished(
        "run_plan",
        NOW,
        draft=PlanDraft(
            summary="s",
            acceptance_criteria=("Keys include carrier", "Warm-up under 30 s"),
            steps=(
                StepDraft("Key the rate cache by carrier", repo="api"),
                StepDraft("Warm the cache on deploy", repo="rating"),
                StepDraft("Expose warm-up duration as a metric", repo="api"),
            ),
        ),
    )
    if approve:
        t.approve_plan(NOW)
    t.pull_events()
    return t


def status(task: Task) -> TaskStatus:
    """(A call, so mypy doesn't keep an earlier ``status`` narrowed.)"""
    return task.status


def queue(task: Task) -> tuple[int, ...]:
    return task.step_queue


def test_m3_d1_branch_names() -> None:
    assert slug("Key the rate cache by carrier & service level!") == "key-the-rate-cache-by-carrier"
    assert (
        step_branch(n=1, title="Key it", jira_key="CET-102", task_id="t") == "wa/CET-102-1-key-it"
    )
    assert step_branch(n=2, title="???", jira_key=None, task_id="task_01J9ZQ3ABCDEF") == (
        "wa/task-abcdef-2-step"
    )


def test_tsk_fr_04_the_first_step_starts_from_the_base_branch_and_the_task_moves() -> None:
    t = planned()
    assert status(t) is TaskStatus.PLANNING  # M3-D19: approving kept it there

    assert t.check_can_start_step(1) == ("wa/CET-102-1-key-the-rate-cache-by-carrier", None)
    t.step_started(1, "run_1", LATER)

    step = t.step_run(1)
    assert step is not None
    assert (step.status, step.run_ids, step.start_point) == (StepStatus.RUNNING, ("run_1",), None)
    assert status(t) is TaskStatus.IN_PROGRESS
    assert "run_1" in t.active_run_ids
    events = t.pull_events()
    assert [type(e) for e in events] == [StepStarted, TaskStatusChanged]
    started = events[0]
    assert isinstance(started, StepStarted)
    assert started.activity().summary == ("Step 1 started: CET-102 — Key the rate cache by carrier")


def test_m3_d2_a_step_starts_from_the_earlier_step_in_its_repo_once_it_is_done() -> None:
    t = planned()
    # Step 2 is in another repo: it starts from rating's base branch, any time.
    assert t.check_can_start_step(2)[1] is None
    # Step 3 is in api after step 1: not before step 1 is done.
    with pytest.raises(InvariantViolation, match="step 1 isn't done yet") as refused:
        t.check_can_start_step(3)
    assert refused.value.code == "STEP_NOT_READY"
    t.step_started(1, "run_1", NOW)
    with pytest.raises(InvariantViolation, match="step 1 isn't done yet"):
        t.check_can_start_step(3)
    t.step_run_finished("run_1", LATER, status=StepStatus.DONE, cost_usd=0.7, summary="Keyed")
    branch, start = t.check_can_start_step(3)
    assert start == "wa/CET-102-1-key-the-rate-cache-by-carrier"
    assert branch.startswith("wa/CET-102-3-")


def test_steps_need_an_approved_plan_and_an_idle_step() -> None:
    with pytest.raises(InvariantViolation) as refused:
        planned(approve=False).check_can_start_step(1)
    assert refused.value.code == "PLAN_NOT_APPROVED"
    t = planned()
    with pytest.raises(NotFound):
        t.check_can_start_step(4)
    t.step_started(1, "run_1", NOW)
    with pytest.raises(InvariantViolation) as running:
        t.check_can_start_step(1)
    assert running.value.code == "STEP_RUNNING"


def test_the_plan_is_locked_once_a_step_started() -> None:
    t = planned()
    t.step_started(1, "run_1", NOW)
    changes: list[Callable[[], None]] = [
        lambda: t.edit_plan(PlanDraft(steps=(StepDraft("x", repo="api"),)), LATER),
        t.check_can_plan,
    ]
    for change in changes:
        with pytest.raises(InvariantViolation) as locked:
            change()
        assert locked.value.code == "PLAN_LOCKED"


def test_tsk_fr_05_step_status_follows_its_run() -> None:
    t = planned()
    t.step_started(1, "run_1", NOW)
    t.step_waiting("run_1", True, NOW)
    assert t.step_status(1) is StepStatus.WAITING
    t.step_waiting("run_1", False, NOW)
    assert t.step_status(1) is StepStatus.RUNNING
    t.step_waiting("other", True, NOW)  # not a step run: nothing happens
    t.pull_events()

    assert (
        t.step_run_finished("run_1", LATER, status=StepStatus.FAILED, reason="tests fail") is None
    )
    step = t.step_run(1)
    assert step is not None
    assert (step.status, step.reason, step.finished_at) == (StepStatus.FAILED, "tests fail", LATER)
    assert "run_1" not in t.active_run_ids
    [finished] = t.pull_events()
    assert isinstance(finished, StepFinished)
    assert finished.activity().summary == "Step 1 failed: CET-102: tests fail"
    # Idempotent (at-least-once delivery).
    t.step_run_finished("run_1", LATER, status=StepStatus.FAILED, reason="tests fail")
    assert t.pull_events() == []


def test_a_re_run_keeps_the_branch_and_adds_up_the_cost() -> None:
    t = planned()
    t.step_started(1, "run_1", NOW)
    t.step_run_finished("run_1", NOW, status=StepStatus.FAILED, cost_usd=0.5, reason="x")
    branch, start = t.check_can_start_step(1)
    t.step_started(1, "run_2", LATER)
    t.step_run_finished("run_2", LATER, status=StepStatus.DONE, cost_usd=0.25, summary="Done")
    step = t.step_run(1)
    assert step is not None
    assert (step.branch, step.start_point) == (branch, start)
    assert step.run_ids == ("run_1", "run_2")
    assert (step.status, step.cost_usd, step.summary, step.reason) == (
        StepStatus.DONE,
        0.75,
        "Done",
        None,
    )
    assert step.started_at == NOW
    assert t.total_cost_usd == 0.75


def test_m3_d25_a_follow_up_goes_to_a_step_that_ran() -> None:
    t = planned()
    with pytest.raises(InvariantViolation) as refused:
        t.check_follow_up(1)
    assert refused.value.code == "STEP_NOT_STARTED"
    t.step_started(1, "run_1", NOW)
    t.step_run_finished("run_1", NOW, status=StepStatus.DONE, summary="Keyed")
    assert t.check_follow_up(1).run_id == "run_1"
    t.step_started(1, "run_1b", LATER)  # the follow-up run
    assert t.step_status(1) is StepStatus.RUNNING


def test_m3_d24_start_all_runs_the_steps_one_after_another() -> None:
    t = planned()
    first = t.queue_steps(["doc_1"], NOW)
    assert first == 1
    assert t.step_queue == (1, 2, 3)
    assert t.queue_context_ids == ("doc_1",)
    t.step_started(1, "run_1", NOW)
    assert queue(t) == (2, 3)
    assert t.step_status(2) is StepStatus.QUEUED

    assert t.step_run_finished("run_1", LATER, status=StepStatus.DONE) == 2
    t.step_started(2, "run_2", LATER)
    assert t.step_run_finished("run_2", LATER, status=StepStatus.DONE) == 3
    t.step_started(3, "run_3", LATER)
    assert queue(t) == ()
    assert t.step_run_finished("run_3", LATER, status=StepStatus.DONE) is None


@pytest.mark.parametrize(
    ("status", "reason"),
    [(StepStatus.FAILED, "stopped after step 1 failed"),
     (StepStatus.CANCELLED, "stopped after step 1 was cancelled")],
)  # fmt: skip
def test_m3_d24_the_chain_stops_when_a_step_isnt_done(status: StepStatus, reason: str) -> None:
    t = planned()
    t.queue_steps(None, NOW)
    t.step_started(1, "run_1", NOW)
    t.pull_events()

    assert t.step_run_finished("run_1", LATER, status=status) is None
    assert (t.step_queue, t.queue_context_ids) == ((), None)
    assert t.step_status(2) is StepStatus.NOT_STARTED
    stopped = [e for e in t.pull_events() if isinstance(e, StepsStopped)]
    assert stopped[0].activity().summary == f"CET-102: {reason}"


def test_start_all_skips_done_steps_and_can_be_stopped() -> None:
    t = planned()
    t.step_started(1, "run_1", NOW)
    with pytest.raises(InvariantViolation) as running:
        t.queue_steps(None, NOW)
    assert running.value.code == "STEP_RUNNING"
    t.step_run_finished("run_1", NOW, status=StepStatus.DONE)
    assert t.queue_steps(None, NOW) == 2
    assert queue(t) == (2, 3)
    t.stop_queue(LATER)
    assert queue(t) == ()


def test_tsk_fr_05_the_acceptance_checklist_is_ticked_by_hand() -> None:
    t = planned()
    t.tick_criterion(1, True, NOW)
    assert t.plan is not None
    assert t.plan.checked == (1,)
    t.tick_criterion(0, True, NOW)
    t.tick_criterion(1, False, NOW)
    assert t.plan.checked == (0,)
    with pytest.raises(NotFound):
        t.tick_criterion(5, True, NOW)


def test_without_a_jira_key_the_branch_uses_the_task_id() -> None:
    t = planned(jira=False)
    branch, _ = t.check_can_start_step(1)
    assert branch.startswith("wa/task-")
    assert branch.endswith("-1-key-the-rate-cache-by-carrier")
