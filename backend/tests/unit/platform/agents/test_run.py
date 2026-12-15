"""AgentRun rules: lifecycle, approvals, activity (specs/04 §4-5)."""

from datetime import UTC, datetime, timedelta

import pytest

from work_assistant.platform.agents.domain.profile import RunLimits, WorkspaceKind
from work_assistant.platform.agents.domain.run import (
    AgentRun,
    Approval,
    ApprovalDecision,
    ApprovalRequested,
    ApprovalResolved,
    RepoRef,
    RunFinished,
    RunQueued,
    RunStatus,
    RunStatusChanged,
    Workspace,
    repo_folders,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.values import WorkItemRef

NOW = datetime(2026, 12, 9, 14, 0, tzinfo=UTC)
LATER = NOW + timedelta(minutes=1)


def queued(title: str = "Fix the flaky test") -> AgentRun:
    run = AgentRun.queue(
        profile="demo",
        title=title,
        instructions="Make test_x stable",
        workspace=Workspace(WorkspaceKind.NONE),
        limits=RunLimits(),
        at=NOW,
    )
    run.pull_events()
    return run


def running() -> AgentRun:
    run = queued()
    run.start(NOW)
    run.pull_events()
    return run


def status(run: AgentRun) -> RunStatus:
    """(A function call, so mypy doesn't keep an earlier ``status`` narrowed.)"""
    return run.status


def ask(run: AgentRun, action: str = "git push") -> Approval:
    approval = Approval.new(action=action, reason="r", tool="Bash", detail="git push", at=NOW)
    run.request_approval(approval)
    return approval


def test_queue_validates_and_announces() -> None:
    run = AgentRun.queue(
        profile="demo",
        title="  Fix   it ",
        instructions=" do it ",
        workspace=Workspace(WorkspaceKind.NONE),
        limits=RunLimits(),
        at=NOW,
    )
    assert (run.title, run.instructions, run.status) == ("Fix it", "do it", RunStatus.QUEUED)
    assert [type(e) for e in run.pull_events()] == [RunQueued]
    with pytest.raises(InvalidValue):
        AgentRun.queue(
            profile="demo",
            title="x",
            instructions="  ",
            workspace=Workspace(WorkspaceKind.NONE),
            limits=RunLimits(),
            at=NOW,
        )


def test_a_worktree_needs_a_repository() -> None:
    with pytest.raises(InvalidValue, match="repository"):
        Workspace(WorkspaceKind.GIT_WORKTREE)


def test_approval_waits_and_resumes() -> None:
    run = running()
    approval = ask(run)

    assert status(run) is RunStatus.WAITING_APPROVAL
    events = run.pull_events()
    assert [type(e) for e in events] == [ApprovalRequested, RunStatusChanged]

    run.resolve_approval(approval.id, approved=True, note=" go ", at=LATER)

    assert status(run) is RunStatus.RUNNING
    assert (approval.decision, approval.note, approval.decided_at) == (
        ApprovalDecision.APPROVED,
        "go",
        LATER,
    )
    assert [e.event_type for e in run.pull_events()] == [
        ApprovalResolved.event_type,
        RunStatusChanged.event_type,
    ]
    with pytest.raises(InvariantViolation, match="already answered"):
        run.resolve_approval(approval.id, approved=False, note=None, at=LATER)


def test_two_pending_approvals_need_both_answers() -> None:
    run = running()
    first, second = ask(run), ask(run, "pull request")

    run.resolve_approval(first.id, approved=False, note=None, at=LATER)
    assert status(run) is RunStatus.WAITING_APPROVAL
    run.resolve_approval(second.id, approved=True, note=None, at=LATER)
    assert status(run) is RunStatus.RUNNING


def test_finishing_records_activity_and_denies_what_is_pending() -> None:
    run = running()
    approval = ask(run)
    run.progress(cost_usd=0.42, turns=3, session_id="s1")

    run.cancel(LATER)

    assert status(run) is RunStatus.CANCELLED
    assert approval.decision is ApprovalDecision.DENIED
    finished = [e for e in run.pull_events() if isinstance(e, RunFinished)]
    record = finished[0].activity()
    assert record.kind == "agents.run_finished"
    assert record.summary == "Agent run cancelled: Fix the flaky test"
    assert record.metadata["cost_usd"] == 0.42
    run.cancel(LATER)  # cancelling twice changes nothing


def test_succeeded_runs_cannot_fail_and_only_active_runs_are_interrupted() -> None:
    run = running()
    run.succeed("All green", LATER)

    assert run.summary == "All green"
    with pytest.raises(InvariantViolation, match="already"):
        run.fail("late", LATER)
    run.interrupt(LATER)
    assert status(run) is RunStatus.SUCCEEDED

    other = running()
    other.interrupt(LATER)
    assert other.status is RunStatus.INTERRUPTED


def test_pause_and_start_again() -> None:
    run = queued()
    run.pause("budget", NOW)
    assert (run.status, run.status_reason) == (RunStatus.PAUSED, "budget")

    run.start(LATER)
    assert status(run) is RunStatus.RUNNING
    with pytest.raises(InvariantViolation):
        run.start(LATER)


def test_progress_only_goes_up() -> None:
    run = running()
    run.progress(cost_usd=1.0, turns=5, session_id="a")
    run.progress(cost_usd=0.5, turns=2, session_id=None)

    assert (run.cost_usd, run.turns, run.session_id) == (1.0, 5, "a")


def test_only_finished_runs_discard_their_workspace() -> None:
    run = running()
    run.prepared(Workspace(WorkspaceKind.TEMP_DIR, path="/w/run"))
    with pytest.raises(InvariantViolation, match="cancel"):
        run.discard_workspace()

    run.cancel(LATER)
    old = run.discard_workspace()

    assert old.path == "/w/run"
    assert run.workspace.path is None


def test_m2_d13_a_run_keeps_its_mcp_servers_once_each() -> None:
    run = AgentRun.queue(
        profile="general",
        title="t",
        instructions="i",
        workspace=Workspace(WorkspaceKind.NONE),
        limits=RunLimits(),
        at=NOW,
        mcp_servers=["github", " newrelic ", "github", ""],
    )
    assert run.mcp_servers == ("github", "newrelic")
    with pytest.raises(InvalidValue, match="MCP servers"):
        AgentRun.queue(
            profile="general",
            title="t",
            instructions="i",
            workspace=Workspace(WorkspaceKind.NONE),
            limits=RunLimits(),
            at=NOW,
            mcp_servers=[f"s{i}" for i in range(21)],
        )


def test_s3_4_a_finished_run_keeps_its_output_and_names_its_owner() -> None:
    owner = WorkItemRef("tasks", "task", "task_1")
    run = AgentRun.queue(
        profile="planner",
        title="Plan: CET-88",
        instructions="Plan it",
        workspace=Workspace(
            WorkspaceKind.GIT_WORKTREE_READONLY,
            repo_path="/r/api",
            extra_repos=(RepoRef("/r/web", "develop"),),
        ),
        limits=RunLimits(),
        at=NOW,
        owner=owner,
    )
    run.start(NOW)
    run.pull_events()

    run.succeed("Planned", LATER, {"steps": []})

    assert run.output == {"steps": []}
    finished = [e for e in run.pull_events() if isinstance(e, RunFinished)]
    assert [e.owner for e in finished] == [owner]
    assert [r.path for r in run.workspace.repos] == ["/r/api", "/r/web"]
    run.discard_workspace()  # the worktrees go; what it read stays on record
    assert [r.path for r in run.workspace.repos] == ["/r/api", "/r/web"]


def test_read_only_workspaces_name_one_folder_per_repo() -> None:
    repos = [RepoRef("/a/api"), RepoRef("/b/api"), RepoRef("/c/web/")]
    assert repo_folders(repos) == ["api", "api-2", "web"]
    with pytest.raises(InvalidValue, match="read-only workspace"):
        Workspace(WorkspaceKind.GIT_WORKTREE, repo_path="/a", extra_repos=(RepoRef("/b"),))
    with pytest.raises(InvalidValue, match="at most 5"):
        Workspace(
            WorkspaceKind.GIT_WORKTREE_READONLY,
            repo_path="/a",
            extra_repos=tuple(RepoRef(f"/r{i}") for i in range(5)),
        )


def test_s3_5_only_a_git_worktree_takes_a_branch() -> None:
    Workspace(WorkspaceKind.GIT_WORKTREE, repo_path="/r", branch="wa/x", start_point="wa/y")
    with pytest.raises(InvalidValue, match="branch"):
        Workspace(WorkspaceKind.TEMP_DIR, branch="wa/x")


def test_m3_d25_a_finished_run_hands_over_its_worktree_once() -> None:
    owner = WorkItemRef("tasks", "task", "t1")
    run = AgentRun.queue(
        profile="implementer",
        title="Step 1",
        instructions="Do",
        workspace=Workspace(WorkspaceKind.GIT_WORKTREE, repo_path="/r", branch="wa/x"),
        limits=RunLimits(),
        at=NOW,
        owner=owner,
    )
    run.start(NOW)
    with pytest.raises(InvariantViolation, match="finished"):
        run.hand_over_workspace()
    run.prepared(Workspace(WorkspaceKind.GIT_WORKTREE, repo_path="/r", branch="wa/x", path="/w/1"))
    run.succeed("done", LATER)
    given = run.hand_over_workspace()
    assert (given.path, given.branch) == ("/w/1", "wa/x")
    assert run.workspace.path is None
    with pytest.raises(InvariantViolation, match="gone"):
        run.hand_over_workspace()


def test_s3_5_status_changes_name_the_owner() -> None:
    owner = WorkItemRef("tasks", "task", "t1")
    run = AgentRun.queue(
        profile="demo",
        title="x",
        instructions="y",
        workspace=Workspace(WorkspaceKind.NONE),
        limits=RunLimits(),
        at=NOW,
        owner=owner,
    )
    run.start(NOW)
    changed = [e for e in run.pull_events() if isinstance(e, RunStatusChanged)]
    assert changed[-1].owner == owner
