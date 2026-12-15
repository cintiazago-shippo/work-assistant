"""Draft PRs and outcomes (TSK-FR-06, 07; M3-D28..D31)."""

import pytest

from tests.unit.modules.tasks.test_steps_use_cases import approved
from tests.unit.modules.tasks.test_use_cases import World
from work_assistant.modules.tasks.application.ports import FinishedRun
from work_assistant.modules.tasks.application.steps import (
    FollowUpStep,
    OpenPullRequest,
    StartAllSteps,
    StartStep,
)
from work_assistant.modules.tasks.application.use_cases import TaskView
from work_assistant.modules.tasks.domain.steps import PrStatus
from work_assistant.modules.tasks.domain.task import OutcomeSource, TaskStatus
from work_assistant.shared_kernel.domain.errors import InvariantViolation
from work_assistant.shared_kernel.domain.values import OutcomeKind

OUTPUT: dict[str, object] = {
    "summary": "Keyed the cache by carrier; tests pass.",
    "pr_title": "feat(rating): key the rate cache by carrier (CET-88)",
    "pr_body": "## What\nKeys include carrier.\n\nStep 1 of CET-88.",
}


@pytest.fixture
def world() -> World:
    return World()


async def done_step(world: World, n: int = 1, output: dict[str, object] | None = None) -> TaskView:
    task_id = (await world.list())[0].id if await world.list() else (await approved(world)).id
    await world.steps.start(StartStep(task_id, n))
    run_id = (await world.get(task_id)).steps[n - 1].run_id or ""
    world.runs.results[run_id] = FinishedRun(
        succeeded=True, output=OUTPUT if output is None else output, summary="final message"
    )
    await world.steps.run_finished(task_id, run_id)
    return await world.get(task_id)


async def test_m3_d29_a_done_step_proposes_its_draft_pr(world: World) -> None:
    view = await done_step(world)

    pr = view.steps[0].pr
    assert pr is not None
    assert pr.status is PrStatus.PROPOSED
    assert (pr.title, pr.body) == (OUTPUT["pr_title"], OUTPUT["pr_body"])
    assert (pr.head, pr.base) == ("wa/CET-88-1-key-the-rate-cache", "main")
    assert pr.commits[0].sha == "abc1234"
    assert "a.py | 2" in pr.diff_stat
    assert world.prs.opened == []  # nothing is pushed before I approve


async def test_m3_d31_the_steps_summary_becomes_an_outcome_once(world: World) -> None:
    view = await done_step(world)
    [summary] = [o for o in view.outcomes if o.kind is OutcomeKind.SUMMARY]
    assert (summary.title, summary.step, summary.source) == (
        "Step 1 · Key the rate cache",
        1,
        OutcomeSource.AGENT,
    )
    assert summary.content_md == OUTPUT["summary"]  # the structured summary wins

    # A follow-up that finishes replaces the text, not adding another.
    await world.steps.follow_up(FollowUpStep(view.id, 1, "Also the null case"))
    run_id = (await world.get(view.id)).steps[0].run_id or ""
    world.runs.results[run_id] = FinishedRun(
        succeeded=True, output={**OUTPUT, "summary": "Now with the null case."}
    )
    await world.steps.run_finished(view.id, run_id)
    after = await world.get(view.id)
    summaries = [o for o in after.outcomes if o.kind is OutcomeKind.SUMMARY]
    assert [o.content_md for o in summaries] == ["Now with the null case."]


async def test_without_output_the_pr_falls_back_to_the_step(world: World) -> None:
    view = await done_step(world, output={})
    pr = view.steps[0].pr
    assert pr is not None
    assert pr.title == "CET-88: Key the rate cache"
    assert pr.body == "final message"


async def test_no_commits_no_card(world: World) -> None:
    world.prs.commits["wa/CET-88-1-key-the-rate-cache"] = ()
    view = await done_step(world)
    assert view.steps[0].pr is None
    with pytest.raises(InvariantViolation) as nothing:
        await world.steps.propose_pr(view.id, 1)
    assert nothing.value.code == "NO_CHANGES"


async def test_m3_d28_approving_opens_one_draft_pr_and_moves_to_review(world: World) -> None:
    view = await done_step(world)

    opened = await world.steps.open_pr(
        OpenPullRequest(view.id, 1, " feat: edited title ", "Edited body")
    )

    assert world.prs.opened == [
        {
            "repo": view.repos[0].path,
            "head": "wa/CET-88-1-key-the-rate-cache",
            "base": "main",
            "title": "feat: edited title",
            "body": "Edited body",
        }
    ]
    pr = opened.steps[0].pr
    assert pr is not None
    assert (pr.status, pr.number) == (PrStatus.OPEN, 101)
    assert opened.status is TaskStatus.IN_REVIEW
    [outcome] = [o for o in opened.outcomes if o.kind is OutcomeKind.PULL_REQUEST]
    assert (outcome.title, outcome.url, outcome.step) == (
        "#101 feat: edited title",
        "https://github.com/goshippo/rating/pull/101",
        1,
    )
    types = [e.event_type for e in world.uow.committed_events]
    assert "Tasks.PullRequestOpened" in types
    # Opening again is refused: the card is gone.
    with pytest.raises(InvariantViolation) as again:
        await world.steps.open_pr(OpenPullRequest(view.id, 1, "x", ""))
    assert again.value.code == "PR_NOT_PROPOSED"


async def test_a_failure_leaves_the_card_to_try_again(world: World) -> None:
    view = await done_step(world)
    world.prs.fail = "git push failed: rejected"

    failed = await world.steps.open_pr(OpenPullRequest(view.id, 1, "t", "b"))
    pr = failed.steps[0].pr
    assert pr is not None
    assert (pr.status, pr.error) == (PrStatus.FAILED, "git push failed: rejected")
    assert failed.status is TaskStatus.IN_PROGRESS

    world.prs.fail = None
    retried = await world.steps.open_pr(OpenPullRequest(view.id, 1, "t", "b"))
    assert retried.steps[0].pr is not None
    assert retried.steps[0].pr.status is PrStatus.OPEN


async def test_m3_d29_not_now_then_open_pr_again(world: World) -> None:
    view = await done_step(world)
    dismissed = await world.steps.dismiss_pr(view.id, 1)
    assert dismissed.steps[0].pr is not None
    assert dismissed.steps[0].pr.status is PrStatus.DISMISSED
    with pytest.raises(InvariantViolation):
        await world.steps.open_pr(OpenPullRequest(view.id, 1, "t", "b"))

    again = await world.steps.propose_pr(view.id, 1)
    pr = again.steps[0].pr
    assert pr is not None
    assert (pr.status, pr.title) == (PrStatus.PROPOSED, OUTPUT["pr_title"])  # kept


async def test_m3_d2_a_stacked_pr_targets_the_previous_step_and_waits_for_its_pr(
    world: World,
) -> None:
    first = await done_step(world, 1)
    second = await done_step(world, 2)
    pr = second.steps[1].pr
    assert pr is not None
    assert pr.base == "wa/CET-88-1-key-the-rate-cache"
    with pytest.raises(InvariantViolation) as early:
        await world.steps.open_pr(OpenPullRequest(first.id, 2, "t", "b"))
    assert early.value.code == "BASE_NOT_PUSHED"
    # The refused approval left the card as it was.
    assert (await world.get(first.id)).steps[1].pr.status is PrStatus.PROPOSED  # type: ignore[union-attr]

    await world.steps.open_pr(OpenPullRequest(first.id, 1, "one", ""))
    opened = await world.steps.open_pr(OpenPullRequest(first.id, 2, "two", ""))
    assert world.prs.opened[-1]["base"] == "wa/CET-88-1-key-the-rate-cache"
    assert [o.title for o in opened.outcomes if o.kind is OutcomeKind.PULL_REQUEST] == [
        "#101 one",
        "#102 two",
    ]


async def test_m3_d30_start_all_doesnt_wait_for_prs(world: World) -> None:
    task = await approved(world)
    await world.steps.start_all(StartAllSteps(task.id))
    world.runs.results["run_2"] = FinishedRun(succeeded=True, output=OUTPUT)
    await world.steps.run_finished(task.id, "run_2")

    view = await world.get(task.id)
    assert view.steps[0].pr is not None
    assert view.steps[0].pr.status is PrStatus.PROPOSED
    assert view.steps[1].run_id == "run_3"  # step 2 started anyway
