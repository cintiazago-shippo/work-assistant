"""Starting steps, *Start all*, follow-ups (TSK-FR-04, 05, 08; M3-D24, D25)."""

import pytest

from tests.unit.modules.tasks.test_use_cases import ROOT, World
from work_assistant.modules.tasks.application.ports import FinishedRun
from work_assistant.modules.tasks.application.steps import (
    FollowUpStep,
    StartAllSteps,
    StartStep,
    TickCriterion,
)
from work_assistant.modules.tasks.application.use_cases import (
    CreateTask,
    PlanTask,
    RepoChoice,
    SetTaskRepos,
    TaskView,
)
from work_assistant.modules.tasks.domain.steps import StepStatus
from work_assistant.modules.tasks.domain.task import TaskStatus
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation

TWO_STEPS: dict[str, object] = {
    "summary": "Two steps in rating",
    "spec_md": "## Approach\nKey, then warm.",
    "acceptance_criteria": ["Keys include carrier", "Warm-up under 30 s"],
    "risks": [],
    "steps": [
        {
            "title": "Key the rate cache",
            "description_md": "By carrier.",
            "acceptance_criteria": ["Keys tested"],
            "repo": "rating",
            "files": ["rating/cache/keys.py"],
        },
        {"title": "Warm the cache on deploy", "description_md": "", "repo": "rating"},
    ],
}


@pytest.fixture
def world() -> World:
    return World()


async def approved(world: World) -> TaskView:
    task = await world.create(CreateTask(jira_key="CET-88"))
    await world.set_repos(SetTaskRepos(task.id, (RepoChoice(f"{ROOT}/rating"),)))
    await world.plan(PlanTask(task.id))
    world.runs.results["run_1"] = FinishedRun(succeeded=True, output=TWO_STEPS)
    await world.run_finished(task.id, "run_1")
    return await world.approve_plan(task.id, None)


async def test_tsk_fr_04_a_step_runs_the_implementer_on_its_branch(world: World) -> None:
    task = await approved(world)

    started = await world.steps.start(StartStep(task.id, 1, ("doc_1",)))

    run = world.runs.started[-1]
    assert run["branch"] == "wa/CET-88-1-key-the-rate-cache"
    assert (run["start_point"], run["reuse_of"], run["resume"]) == (None, None, False)
    assert run["title"] == "CET-88 · step 1 · Key the rate cache"
    instructions = str(run["instructions"])
    assert "## Your step: 1. Key the rate cache" in instructions
    assert "→ 1. [rating] Key the rate cache" in instructions
    assert "  2. [rating] Warm the cache on deploy" in instructions
    assert "Done when:\n- Keys tested" in instructions
    assert "branch wa/CET-88-1-key-the-rate-cache, made from main" in instructions
    assert world.contexts[-1] == (task.id, ("doc_1",))
    assert started.status is TaskStatus.IN_PROGRESS
    [step] = started.steps
    assert (step.status, step.run_ids) == (StepStatus.RUNNING, ("run_2",))


async def test_m3_d2_step_2_starts_from_step_1s_branch(world: World) -> None:
    task = await approved(world)
    await world.steps.start(StartStep(task.id, 1))
    with pytest.raises(InvariantViolation) as early:
        await world.steps.start(StartStep(task.id, 2))
    assert early.value.code == "STEP_NOT_READY"

    world.runs.results["run_2"] = FinishedRun(succeeded=True, cost_usd=0.71, summary="Keyed")
    assert await world.steps.run_finished(task.id, "run_2") is True
    await world.steps.start(StartStep(task.id, 2))

    run = world.runs.started[-1]
    assert run["start_point"] == "wa/CET-88-1-key-the-rate-cache"
    assert "made from step 1's branch wa/CET-88-1-key-the-rate-cache" in str(run["instructions"])
    view = await world.get(task.id)
    assert view.steps[0].summary == "Keyed"
    assert view.cost_usd == 0.71


async def test_a_run_that_ended_before_the_task_knew_it_is_caught_up(world: World) -> None:
    task = await approved(world)
    world.runs.results["run_2"] = FinishedRun(succeeded=False, reason="tests fail")

    view = await world.steps.start(StartStep(task.id, 1))

    assert view.steps[0].status is StepStatus.FAILED
    assert view.steps[0].reason == "tests fail"
    assert view.active_run_ids == ()


async def test_a_re_run_takes_over_the_steps_worktree(world: World) -> None:
    task = await approved(world)
    await world.steps.start(StartStep(task.id, 1))
    world.runs.results["run_2"] = FinishedRun(succeeded=False, cancelled=True, reason="cancelled")
    await world.steps.run_finished(task.id, "run_2")
    assert (await world.get(task.id)).steps[0].status is StepStatus.CANCELLED

    await world.steps.start(StartStep(task.id, 1))
    assert world.runs.started[-1]["reuse_of"] == "run_2"
    assert world.runs.started[-1]["resume"] is False


async def test_a_re_run_whose_worktree_is_gone_starts_on_the_branch_as_it_is(
    world: World,
) -> None:
    task = await approved(world)
    await world.steps.start(StartStep(task.id, 1))
    world.runs.results["run_2"] = FinishedRun(succeeded=False, reason="x")
    await world.steps.run_finished(task.id, "run_2")
    world.runs.refuse_reuse = "WORKSPACE_GONE"

    view = await world.steps.start(StartStep(task.id, 1))

    assert world.runs.started[-1]["reuse_of"] is None
    assert world.runs.started[-1]["branch"] == "wa/CET-88-1-key-the-rate-cache"
    assert view.steps[0].run_ids == ("run_2", "run_3")


async def test_m3_d24_start_all_moves_on_and_stops_on_a_failure(world: World) -> None:
    task = await approved(world)

    view = await world.steps.start_all(StartAllSteps(task.id, ("doc_1",)))
    assert view.step_queue == (2,)
    world.runs.results["run_2"] = FinishedRun(succeeded=True)
    await world.steps.run_finished(task.id, "run_2")
    view = await world.get(task.id)
    assert view.step_queue == ()
    assert [s.status for s in view.steps] == [StepStatus.DONE, StepStatus.RUNNING]
    assert world.contexts[-1] == (task.id, ("doc_1",))  # the chain's documents

    # Step 2 fails: nothing else was queued; run it again later by hand.
    world.runs.results["run_3"] = FinishedRun(succeeded=False, reason="tests fail")
    await world.steps.run_finished(task.id, "run_3")
    assert (await world.get(task.id)).steps[1].status is StepStatus.FAILED


async def test_m3_d24_a_failure_stops_the_rest(world: World) -> None:
    task = await approved(world)
    await world.steps.start_all(StartAllSteps(task.id))
    world.runs.results["run_2"] = FinishedRun(succeeded=False, reason="tests fail")

    await world.steps.run_finished(task.id, "run_2")

    view = await world.get(task.id)
    assert view.step_queue == ()
    assert len(world.runs.started) == 2  # step 2 never started
    types = [e.event_type for e in world.uow.committed_events]
    assert "Tasks.StepsStopped" in types


async def test_stop_after_this_step(world: World) -> None:
    task = await approved(world)
    await world.steps.start_all(StartAllSteps(task.id))
    assert (await world.steps.stop(task.id)).step_queue == ()
    world.runs.results["run_2"] = FinishedRun(succeeded=True)
    await world.steps.run_finished(task.id, "run_2")
    assert len(world.runs.started) == 2


async def test_tsk_fr_08_a_follow_up_goes_to_the_running_agent(world: World) -> None:
    task = await approved(world)
    await world.steps.start(StartStep(task.id, 1))

    await world.steps.follow_up(FollowUpStep(task.id, 1, " also handle the null case "))

    assert world.runs.messages == [("run_2", "also handle the null case")]
    assert len(world.runs.started) == 2  # no new run


async def test_m3_d25_a_follow_up_continues_a_finished_step(world: World) -> None:
    task = await approved(world)
    await world.steps.start(StartStep(task.id, 1))
    world.runs.results["run_2"] = FinishedRun(succeeded=True)
    await world.steps.run_finished(task.id, "run_2")

    view = await world.steps.follow_up(FollowUpStep(task.id, 1, "Rename the key", ("doc_2",)))

    run = world.runs.started[-1]
    assert (run["reuse_of"], run["resume"], run["instructions"]) == (
        "run_2",
        True,
        "Rename the key",
    )
    assert world.contexts[-1] == (task.id, ("doc_2",))
    assert view.steps[0].status is StepStatus.RUNNING
    assert view.steps[0].run_ids == ("run_2", "run_3")
    with pytest.raises(InvalidValue):
        await world.steps.follow_up(FollowUpStep(task.id, 1, "  "))


async def test_waiting_for_approval_shows_on_the_step(world: World) -> None:
    task = await approved(world)
    await world.steps.start(StartStep(task.id, 1))
    await world.steps.run_status_changed(task.id, "run_2", waiting=True)
    assert (await world.get(task.id)).steps[0].status is StepStatus.WAITING
    await world.steps.run_status_changed(task.id, "run_2", waiting=False)
    assert (await world.get(task.id)).steps[0].status is StepStatus.RUNNING


async def test_the_planners_run_is_not_a_step_run(world: World) -> None:
    task = await approved(world)
    assert await world.steps.run_finished(task.id, "run_1") is False


async def test_tsk_fr_05_ticking_criteria(world: World) -> None:
    task = await approved(world)
    view = await world.steps.tick(TickCriterion(task.id, 1, True))
    assert view.plan is not None
    assert view.plan.checked == (1,)
