"""PR sync, retarget, rebase, done hint and cleanup (TSK-FR-07, 14; M3-D4, D5, D32..D35)."""

import pytest

from tests.unit.modules.tasks.test_pull_requests import done_step
from tests.unit.modules.tasks.test_use_cases import World
from work_assistant.modules.tasks.application.ports import FinishedRun
from work_assistant.modules.tasks.application.steps import OpenPullRequest
from work_assistant.modules.tasks.application.sync import RebaseStep
from work_assistant.modules.tasks.application.use_cases import ChangeStatus, TaskView
from work_assistant.modules.tasks.domain.steps import (
    CiState,
    PrState,
    PrStatus,
    ReviewState,
    ci_state,
    review_state,
)
from work_assistant.modules.tasks.domain.task import TaskStatus
from work_assistant.shared_kernel.domain.errors import InvariantViolation

PR1 = "https://github.com/goshippo/rating/pull/101"
PR2 = "https://github.com/goshippo/rating/pull/102"
STEP1 = "wa/CET-88-1-key-the-rate-cache"
STEP2 = "wa/CET-88-2-warm-the-cache-on-deploy"


@pytest.fixture
def world() -> World:
    return World()


async def two_open_prs(world: World) -> TaskView:
    first = await done_step(world, 1)
    await done_step(world, 2)
    await world.steps.open_pr(OpenPullRequest(first.id, 1, "one", ""))
    return await world.steps.open_pr(OpenPullRequest(first.id, 2, "two", ""))


def test_ci_and_review_states() -> None:
    assert ci_state([]) is CiState.NONE
    assert ci_state([("completed", "success"), ("completed", "skipped")]) is CiState.PASSING
    assert ci_state([("completed", "success"), ("in_progress", None)]) is CiState.RUNNING
    assert ci_state([("in_progress", None), ("completed", "failure")]) is CiState.FAILING
    assert review_state([]) is ReviewState.REVIEW_REQUIRED
    assert review_state([("ana", "COMMENTED")]) is ReviewState.REVIEW_REQUIRED
    assert review_state([("ana", "CHANGES_REQUESTED"), ("ana", "APPROVED")]) is (
        ReviewState.APPROVED
    )
    assert review_state([("ana", "APPROVED"), ("bo", "CHANGES_REQUESTED")]) is (
        ReviewState.CHANGES_REQUESTED
    )
    assert review_state([("ana", "APPROVED"), ("ana", "DISMISSED")]) is (
        ReviewState.REVIEW_REQUIRED
    )


async def test_m3_d4_sync_reads_each_open_pr(world: World) -> None:
    task = await two_open_prs(world)
    world.github.prs[PR1] = {"ci": "failing", "review": "approved"}

    synced = await world.sync.sync(task.id)

    one = synced.steps[0].pr
    assert one is not None
    assert one.sync is not None
    assert (one.sync.state, one.sync.ci, one.sync.review) == (
        PrState.OPEN,
        CiState.FAILING,
        ReviewState.APPROVED,
    )
    assert synced.prs_synced_at is not None
    assert synced.prs_sync_error is None
    types = [e.event_type for e in world.uow.committed_events]
    assert "Tasks.CiFailing" in types
    # Nothing changed: no new CI-failing line.
    before = len([t for t in types if t == "Tasks.CiFailing"])
    await world.sync.sync(task.id)
    after = [e.event_type for e in world.uow.committed_events].count("Tasks.CiFailing")
    assert after == before


async def test_a_sync_that_cant_reach_github_keeps_the_last_state(world: World) -> None:
    task = await two_open_prs(world)
    await world.sync.sync(task.id)
    world.github.fail = {PR1, PR2}
    failed = await world.sync.sync(task.id)
    assert failed.prs_sync_error == "GitHub said no"
    assert failed.steps[0].pr is not None
    assert failed.steps[0].pr.sync is not None  # kept


async def test_m3_d32_retarget_after_the_base_pr_is_merged(world: World) -> None:
    task = await two_open_prs(world)
    world.github.prs[PR1] = {"state": "merged"}
    world.github.prs[PR2] = {"base": STEP1}  # GitHub didn't retarget it

    synced = await world.sync.sync(task.id)
    assert synced.retarget_steps == (2,)
    types = [e.event_type for e in world.uow.committed_events]
    assert "Tasks.PullRequestMerged" in types
    assert synced.status is TaskStatus.IN_REVIEW  # one PR still open: no done hint
    assert not synced.done_suggested

    retargeted = await world.sync.retarget(task.id, 2)
    assert world.prs.retargeted == [(102, "main")]
    assert retargeted.steps[1].pr is not None
    assert retargeted.steps[1].pr.base == "main"
    assert retargeted.retarget_steps == ()
    assert retargeted.rebase_steps == (2,)  # M3-D33 offered next
    with pytest.raises(InvariantViolation) as again:
        await world.sync.retarget(task.id, 2)
    assert again.value.code == "NO_RETARGET"


async def test_github_retargeting_by_itself_needs_no_card(world: World) -> None:
    task = await two_open_prs(world)
    world.github.prs[PR1] = {"state": "merged"}
    world.github.prs[PR2] = {"base": "main"}
    synced = await world.sync.sync(task.id)
    assert synced.retarget_steps == ()
    assert synced.steps[1].pr is not None
    assert synced.steps[1].pr.base == "main"


async def test_m3_d33_rebase_asks_the_implementer_then_force_pushes_after_the_card(
    world: World,
) -> None:
    task = await two_open_prs(world)
    world.github.prs[PR1] = {"state": "merged"}
    await world.sync.sync(task.id)  # GitHub retargeted step 2 to main (default)

    await world.sync.rebase(RebaseStep(task.id, 2))
    run = world.runs.started[-1]
    assert (run["reuse_of"], run["resume"]) == (task.steps[1].run_id, True)
    assert "git rebase --onto origin/main" in str(run["instructions"])
    assert "Don't push" in str(run["instructions"])

    world.prs.rewritten_heads.add(STEP2)
    run_id = (await world.get(task.id)).steps[1].run_id or ""
    world.runs.results[run_id] = FinishedRun(succeeded=True, output={"summary": "Rebased"})
    await world.steps.run_finished(task.id, run_id)
    view = await world.get(task.id)
    card = view.steps[1].pr
    assert card is not None
    assert (card.status, card.rewritten, card.number) == (PrStatus.PROPOSED, True, 102)

    pushed = await world.steps.open_pr(OpenPullRequest(task.id, 2, card.title, card.body))
    assert world.prs.opened[-1]["force"] == "lease"
    assert pushed.steps[1].pr is not None
    assert (pushed.steps[1].pr.status, pushed.steps[1].pr.rewritten) == (PrStatus.OPEN, False)


async def test_m3_d5_d35_all_prs_merged_or_closed_suggests_done(world: World) -> None:
    task = await two_open_prs(world)
    world.github.prs[PR1] = {"state": "merged"}
    world.github.prs[PR2] = {"state": "closed"}

    synced = await world.sync.sync(task.id)
    assert synced.done_suggested
    assert synced.status is TaskStatus.IN_REVIEW  # never moves by itself

    dismissed = await world.sync.dismiss_done(task.id)
    assert not dismissed.done_suggested


async def test_only_closed_prs_dont_suggest_done(world: World) -> None:
    task = await two_open_prs(world)
    world.github.prs[PR1] = {"state": "closed"}
    world.github.prs[PR2] = {"state": "closed"}
    assert not (await world.sync.sync(task.id)).done_suggested


async def test_tsk_fr_14_cleanup_removes_worktrees_and_merged_branches(world: World) -> None:
    task = await two_open_prs(world)
    world.github.prs[PR1] = {"state": "merged"}
    synced = await world.sync.sync(task.id)
    assert synced.cleanup_branches == (STEP1,)
    await world.status(ChangeStatus(task.id, TaskStatus.DONE))

    cleaned = await world.sync.cleanup(task.id)

    assert world.runs.discarded == [r for s in task.steps for r in s.run_ids]
    assert world.prs.deleted == [STEP1]  # step 2's PR isn't merged: its branch stays
    assert cleaned.cleaned_up_at is not None
    types = [e.event_type for e in world.uow.committed_events]
    assert "Tasks.TaskCleanedUp" in types
