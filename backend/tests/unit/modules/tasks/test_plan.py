"""The plan: built from the planner's output or my edits, approved (TSK-FR-03, M3-D17/D19)."""

from datetime import UTC, datetime, timedelta

import pytest

from work_assistant.modules.tasks.domain.plan import (
    ME,
    PlanDraft,
    StepDraft,
    build_plan,
    draft_from_output,
    repo_folders,
)
from work_assistant.modules.tasks.domain.repos import TaskRepo
from work_assistant.modules.tasks.domain.task import (
    JiraSnapshot,
    PlanApproved,
    PlanEdited,
    PlanningFailed,
    PlanningStarted,
    PlanProposed,
    Task,
    TaskStatus,
    TaskStatusChanged,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation

NOW = datetime(2026, 12, 15, 13, 0, tzinfo=UTC)
LATER = NOW + timedelta(minutes=5)
API = TaskRepo("/p/api", "api", "main")
WEB = TaskRepo("/p/web/api", "api", "develop")  # same folder name as API
RATING = TaskRepo("/p/rating", "rating", "main")

OUTPUT = {
    "summary": "Two steps.",
    "spec_md": "## Approach",
    "acceptance_criteria": ["The tab shows manifests", "  "],
    "risks": ["Slow queries"],
    "steps": [
        {
            "title": "  Add the   endpoint ",
            "description_md": "x",
            "acceptance_criteria": ["works"],
            "repo": "api",
            "files": ["a.py"],
        },
        {"title": "Show it", "description_md": "", "acceptance_criteria": [], "repo": "rating"},
    ],
}


def task(*repos: TaskRepo) -> Task:
    t = Task.create(
        title="Manifests tab",
        at=NOW,
        jira=JiraSnapshot("CET-88", "https://x/CET-88", project="CET"),
    )
    t.set_repos(repos, NOW)
    t.pull_events()
    return t


def test_the_planners_output_becomes_numbered_steps_in_the_tasks_repos() -> None:
    plan = build_plan(draft_from_output(OUTPUT), [API, RATING], version=1, source="run_1", at=NOW)
    assert [(s.n, s.title, s.repo_path) for s in plan.steps] == [
        (1, "Add the endpoint", "/p/api"),
        (2, "Show it", "/p/rating"),
    ]
    assert plan.acceptance_criteria == ("The tab shows manifests",)
    assert (plan.version, plan.source, plan.approved) == (1, "run_1", False)


def test_repos_are_matched_by_path_name_or_workspace_folder() -> None:
    assert repo_folders([API, WEB, RATING]) == ["api", "api-2", "rating"]
    draft = PlanDraft(steps=[StepDraft("a", repo="api-2"), StepDraft("b", repo="/p/rating")])
    plan = build_plan(draft, [API, WEB, RATING], version=1, source=ME, at=NOW)
    assert [s.repo_path for s in plan.steps] == ["/p/web/api", "/p/rating"]
    # With one repo, a step may leave it out.
    one = build_plan(PlanDraft(steps=[StepDraft("a")]), [API], version=1, source=ME, at=NOW)
    assert one.steps[0].repo_path == "/p/api"


@pytest.mark.parametrize(
    ("draft", "message"),
    [
        (PlanDraft(steps=[]), "1 to 10 steps"),
        (PlanDraft(steps=[StepDraft("x", repo="api")] * 11), "1 to 10 steps"),
        (PlanDraft(steps=[StepDraft("  ", repo="api")]), "step 1: the title"),
        (PlanDraft(steps=[StepDraft("x", repo="nope")]), "nope isn't one of the task's repos"),
    ],
)
def test_bad_plans_say_what_is_wrong(draft: PlanDraft, message: str) -> None:
    with pytest.raises(InvalidValue, match=message):
        build_plan(draft, [API, RATING], version=1, source=ME, at=NOW)


def test_tsk_fr_03_planning_moves_the_task_and_the_run_proposes_a_plan() -> None:
    t = task(API, RATING)
    t.planning_started("run_1", NOW)

    assert (t.status, t.planner_run_id, t.active_run_ids) == (
        TaskStatus.PLANNING,
        "run_1",
        ("run_1",),
    )
    with pytest.raises(InvariantViolation, match="already working") as busy:
        t.planning_started("run_2", NOW)
    assert busy.value.code == "TASK_PLANNING"
    with pytest.raises(InvariantViolation, match="cancel it or wait"):
        t.move_to(TaskStatus.DONE, NOW)

    t.run_finished("run_1", LATER, draft=draft_from_output(OUTPUT))
    assert (t.planner_run_id, t.active_run_ids) == (None, ())
    assert t.plan is not None
    assert len(t.plan.steps) == 2
    events = t.pull_events()
    assert [type(e) for e in events] == [
        PlanningStarted,
        TaskStatusChanged,
        PlanProposed,
    ]
    proposed = events[-1]
    assert isinstance(proposed, PlanProposed)
    assert proposed.activity().summary == "Plan ready for CET-88 (2 steps)"

    t.run_finished("run_1", LATER, draft=draft_from_output(OUTPUT))  # delivered twice
    assert t.pull_events() == []


def test_planning_needs_a_repo() -> None:
    with pytest.raises(InvariantViolation, match="repositories first") as error:
        task().check_can_plan()
    assert error.value.code == "TASK_NO_REPOS"


def test_a_failed_or_unusable_run_keeps_the_old_plan() -> None:
    t = task(API)
    t.planning_started("run_1", NOW)
    t.run_finished("run_1", NOW, draft=PlanDraft(steps=[StepDraft("Only step")]))
    first = t.plan

    t.planning_started("run_2", NOW)
    t.run_finished("run_2", LATER, failure="stopped at the run budget of $5")
    t.planning_started("run_3", NOW)
    t.run_finished("run_3", LATER, draft=PlanDraft(steps=[StepDraft("x", repo="rating")]))

    assert t.plan == first
    assert t.planning_error is not None
    assert t.planning_error.startswith("the plan isn't usable")
    t.planning_started("run_4", NOW)
    assert t.planning_error is None  # a new run starts clean
    failures = [e for e in t.pull_events() if isinstance(e, PlanningFailed)]
    assert [f.activity().summary for f in failures] == [
        "Planning failed: CET-88 — stopped at the run budget of $5",
        "Planning failed: CET-88 — the plan isn't usable: step 1: rating isn't one of the"
        " task's repos (api)",
    ]


def test_m3_d19_approving_keeps_the_status_and_an_edit_needs_approval_again() -> None:
    t = task(API, RATING)
    with pytest.raises(InvariantViolation, match="no plan to approve"):
        t.approve_plan(NOW)
    t.planning_started("run_1", NOW)
    t.run_finished("run_1", NOW, draft=draft_from_output(OUTPUT))
    t.pull_events()

    t.approve_plan(LATER)
    assert t.plan is not None
    assert t.plan.approved_at == LATER
    assert t.status is TaskStatus.PLANNING
    t.approve_plan(LATER)  # nothing new
    [approved] = t.pull_events()
    assert isinstance(approved, PlanApproved)
    assert approved.activity().summary == "Plan approved: CET-88"

    same = draft_from_output(OUTPUT)
    t.edit_plan(same, LATER)  # nothing changed: still approved, same version
    assert (t.plan.version, t.plan.approved) == (1, True)

    edited = PlanDraft(steps=[StepDraft("Add the endpoint", repo="api")], summary="One step")
    t.edit_plan(edited, LATER)
    assert (t.plan.version, t.plan.source, t.plan.approved) == (2, ME, False)
    assert [type(e) for e in t.pull_events()] == [PlanEdited]


def test_m3_d17_the_plan_is_locked_while_the_planner_works_on_a_new_one() -> None:
    t = task(API)
    t.planning_started("run_1", NOW)
    t.run_finished("run_1", NOW, draft=PlanDraft(steps=[StepDraft("a")]))
    t.planning_started("run_2", NOW)  # re-plan
    with pytest.raises(InvariantViolation, match="working on a new plan"):
        t.edit_plan(PlanDraft(steps=[StepDraft("b")]), NOW)
    with pytest.raises(InvariantViolation, match="working on a new plan"):
        t.approve_plan(NOW)
    assert t.status is TaskStatus.PLANNING
