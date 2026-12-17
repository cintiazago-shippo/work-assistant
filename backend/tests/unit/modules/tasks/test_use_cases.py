"""Tasks use cases with in-memory fakes (TSK-FR-01, 02, 07)."""

from collections.abc import Collection, Sequence
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Self

import pytest

from work_assistant.modules.tasks.application.ports import (
    BranchChanges,
    FinishedRun,
    JiraTicket,
    OpenedPullRequest,
    RepoMemory,
    RepoScan,
    RunContext,
    TaskRepository,
)
from work_assistant.modules.tasks.application.steps import StepsService
from work_assistant.modules.tasks.application.sync import PrSyncService
from work_assistant.modules.tasks.application.use_cases import (
    AddOutcome,
    AddOutcomeHandler,
    ApprovePlanHandler,
    ChangeStatus,
    ChangeStatusHandler,
    CreateTask,
    CreateTaskHandler,
    EditPlan,
    EditPlanHandler,
    EditTask,
    EditTaskHandler,
    GetTaskHandler,
    ListReposHandler,
    ListTasksHandler,
    PlanTask,
    PlanTaskHandler,
    RemoveOutcomeHandler,
    RepoChoice,
    RunFinishedHandler,
    SetTaskRepos,
    SetTaskReposHandler,
)
from work_assistant.modules.tasks.domain.plan import PlanDraft, StepDraft
from work_assistant.modules.tasks.domain.repos import LocalRepo, RepoUse, TaskRepo
from work_assistant.modules.tasks.domain.steps import (
    CiState,
    Commit,
    PrState,
    PrSync,
    ReviewState,
)
from work_assistant.modules.tasks.domain.task import Task, TaskId, TaskStatus
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import (
    ConcurrencyConflict,
    InvalidValue,
    InvariantViolation,
    NotFound,
)
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.values import OutcomeKind
from work_assistant.shared_kernel.testing import FixedClock

NOW = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)
TICKET = JiraTicket(
    key="CET-88",
    url="https://shippo.atlassian.net/browse/CET-88",
    summary="partner instrumentation for `/manifests` requests",
    description_md="AC:\n\n* Add new manifests tab to dashboard",
    status="To Do",
    issue_type="Task",
    priority="Medium",
    project="CET",
    parent_key="CET-1",
    labels=("whatnot",),
    components=("manifests",),
)


class FakeJira:
    def __init__(self) -> None:
        self.reads: list[str] = []

    async def ticket(self, key: str) -> JiraTicket:
        self.reads.append(key)
        if key.strip().upper() != "CET-88":
            raise NotFound(f"Jira has no issue {key}")
        return TICKET


class FakeRepository:
    def __init__(self, uow: "FakeUow") -> None:
        self._uow = uow

    async def add(self, task: Task) -> None:
        task.version = 1
        self._uow.store[task.id] = task
        self._uow.track(task)

    async def get(self, task_id: TaskId) -> Task:
        try:
            task = self._uow.store[task_id]
        except KeyError:
            raise NotFound(str(task_id)) from None
        self._uow.track(task)
        return task

    async def save(self, task: Task, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != task.version:
            raise ConcurrencyConflict("stale")
        if task.pending_events:
            task.version += 1

    async def list(self, statuses: Collection[TaskStatus] | None = None) -> list[Task]:
        items = [t for t in self._uow.store.values() if not statuses or t.status in statuses]
        return sorted(items, key=lambda t: t.updated_at, reverse=True)

    async def done_between(self, start: datetime, end: datetime) -> Sequence[Task]:
        found = [t for t in self._uow.store.values() if t.done_at and start <= t.done_at < end]
        return sorted(found, key=lambda t: t.done_at or start, reverse=True)

    async def open_for_jira(self, key: str) -> Task | None:
        return next(
            (
                t
                for t in self._uow.store.values()
                if t.jira and t.jira.key == key and not t.status.is_closed
            ),
            None,
        )


class FakeRepoMemory:
    def __init__(self) -> None:
        self.by_project: dict[str, dict[str, RepoUse]] = {}

    async def uses(self, project: str) -> dict[str, RepoUse]:
        return dict(self.by_project.get(project, {}))

    async def record(self, project: str, paths: Sequence[str], at: datetime) -> None:
        mine = self.by_project.setdefault(project, {})
        for path in paths:
            mine[path] = RepoUse((mine[path].uses if path in mine else 0) + 1, at)


ROOT = "/home/me/dev/projects"


def repo(name: str, branch: str = "main") -> LocalRepo:
    return LocalRepo(f"{ROOT}/{name}", name, branch, f"goshippo/{name}")


class FakeScanner:
    def __init__(self) -> None:
        self.repos = [repo("rating"), repo("manifest-service"), repo("api", "master")]
        self.later: list[LocalRepo] = []  # appear on the next refresh
        self.refreshes = 0

    async def scan(self, *, refresh: bool = False) -> RepoScan:
        if refresh:
            self.refreshes += 1
            self.repos += self.later
            self.later = []
        return RepoScan(ROOT, True, NOW, tuple(self.repos))


class FakeAgentRuns:
    def __init__(self) -> None:
        self.started: list[dict[str, object]] = []
        self.results: dict[str, FinishedRun] = {}
        self.messages: list[tuple[str, str]] = []
        self.cancelled: list[str] = []
        self.discarded: list[str] = []
        self.no_worktree: set[str] = set()
        #: An error code ``start_implementer`` raises when asked to reuse a worktree.
        self.refuse_reuse: str | None = None

    async def start_planner(
        self,
        *,
        task_id: str,
        title: str,
        instructions: str,
        repos: Sequence[TaskRepo],
        context: RunContext | None = None,
    ) -> str:
        run_id = f"run_{len(self.started) + 1}"
        self.started.append(
            {
                "task_id": task_id,
                "title": title,
                "instructions": instructions,
                "repos": repos,
                "context": context,
            }
        )
        return run_id

    async def start_implementer(
        self,
        *,
        task_id: str,
        title: str,
        instructions: str,
        repo: TaskRepo,
        branch: str,
        start_point: str | None,
        context: RunContext | None = None,
        reuse_of: str | None = None,
        resume: bool = False,
    ) -> str:
        if self.refuse_reuse and reuse_of is not None:
            raise InvariantViolation("gone", code=self.refuse_reuse)
        run_id = f"run_{len(self.started) + 1}"
        self.started.append(
            {
                "task_id": task_id,
                "title": title,
                "instructions": instructions,
                "repo": repo,
                "branch": branch,
                "start_point": start_point,
                "context": context,
                "reuse_of": reuse_of,
                "resume": resume,
            }
        )
        return run_id

    async def send_message(self, run_id: str, text: str) -> None:
        self.messages.append((run_id, text))

    async def cancel(self, run_id: str) -> None:
        self.cancelled.append(run_id)

    async def discard(self, run_id: str) -> bool:
        self.discarded.append(run_id)
        return run_id not in self.no_worktree

    async def finished(self, run_id: str) -> FinishedRun:
        return self.results.get(run_id, FinishedRun(succeeded=False, finished=False))


class FakeUow:
    def __init__(self) -> None:
        self.store: dict[TaskId, Task] = {}
        self.memory = FakeRepoMemory()
        self.committed_events: list[DomainEvent] = []
        self._tracked: list[AggregateRoot[Any]] = []

    async def __aenter__(self) -> Self:
        self._tracked = []
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._tracked = []

    @property
    def tasks(self) -> TaskRepository:
        return FakeRepository(self)

    @property
    def repo_memory(self) -> RepoMemory:
        return self.memory

    def track(self, aggregate: AggregateRoot[Any]) -> None:
        self._tracked.append(aggregate)

    def publish(self, event: DomainEvent) -> None:
        self.committed_events.append(event)

    async def commit(self) -> None:
        for aggregate in self._tracked:
            self.committed_events.extend(aggregate.pull_events())

    async def rollback(self) -> None:
        pass


class FakePullRequests:
    """Local git and gh, recorded (S3.6)."""

    def __init__(self) -> None:
        self.commits: dict[str, tuple[Commit, ...]] = {}
        self.opened: list[dict[str, str]] = []
        self.fail: str | None = None
        self.rewritten_heads: set[str] = set()
        self.retargeted: list[tuple[int, str]] = []
        self.deleted: list[str] = []

    async def default_branch(self, repo_path: str) -> str:
        return "main"

    async def changes(self, repo_path: str, head: str, base: str) -> BranchChanges:
        commits = self.commits.get(head, (Commit("abc1234", f"feat: {head}"),))
        return BranchChanges(f" a.py | 2 +-\n base={base}", commits)

    async def open(
        self,
        repo_path: str,
        *,
        head: str,
        base: str,
        title: str,
        body: str,
        force_with_lease: bool = False,
    ) -> OpenedPullRequest:
        if self.fail:
            raise InvalidValue(self.fail)
        if head in self.rewritten_heads and not force_with_lease:
            raise InvalidValue(f"{head} was rewritten")
        self.opened.append(
            {
                "repo": repo_path,
                "head": head,
                "base": base,
                "title": title,
                "body": body,
                **({"force": "lease"} if force_with_lease else {}),
            }
        )
        existing = next(
            (i for i, o in enumerate(self.opened[:-1]) if o["head"] == head), len(self.opened) - 1
        )
        number = 101 + existing
        return OpenedPullRequest(number, f"https://github.com/goshippo/rating/pull/{number}")

    async def rewritten(self, repo_path: str, head: str) -> bool:
        return head in self.rewritten_heads

    async def retarget(self, repo_path: str, number: int, base: str) -> None:
        self.retargeted.append((number, base))

    async def delete_branch(self, repo_path: str, branch: str) -> bool:
        self.deleted.append(branch)
        return True


class FakePrStatus:
    """GitHub's view of PRs by link (S3.7); a link in ``fail`` can't be read."""

    def __init__(self) -> None:
        self.prs: dict[str, dict[str, str]] = {}
        self.fail: set[str] = set()

    async def read(self, url: str, at: datetime) -> PrSync:
        if url in self.fail:
            raise InvariantViolation("GitHub said no")
        p = {"state": "open", "ci": "passing", "review": "review_required", "base": "main"}
        p |= self.prs.get(url, {})
        return PrSync(
            state=PrState(p["state"]),
            ci=CiState(p["ci"]),
            review=ReviewState(p["review"]),
            base=p["base"],
            synced_at=at,
        )


class World:
    def __init__(self) -> None:
        self.uow = FakeUow()
        self.jira = FakeJira()
        self.scanner = FakeScanner()
        self.runs = FakeAgentRuns()
        clock = FixedClock(NOW)
        deps = (lambda: self.uow, clock)
        self.create = CreateTaskHandler(*deps, jira=self.jira)
        self.get = GetTaskHandler(*deps)
        self.list = ListTasksHandler(*deps)
        self.edit = EditTaskHandler(*deps)
        self.status = ChangeStatusHandler(*deps)
        self.add_outcome = AddOutcomeHandler(*deps)
        self.remove_outcome = RemoveOutcomeHandler(*deps)
        self.set_repos = SetTaskReposHandler(*deps, scanner=self.scanner)
        self.repos = ListReposHandler(*deps, scanner=self.scanner)
        self.contexts: list[tuple[str, object]] = []

        async def no_context(task: Task, chosen: object) -> None:
            self.contexts.append((str(task.id), chosen))

        self.plan = PlanTaskHandler(*deps, runs=self.runs, context=no_context)
        self.run_finished = RunFinishedHandler(*deps, runs=self.runs)
        self.edit_plan = EditPlanHandler(*deps)
        self.approve_plan = ApprovePlanHandler(*deps)
        self.prs = FakePullRequests()
        self.steps = StepsService(*deps, runs=self.runs, context=no_context, prs=self.prs)
        self.github = FakePrStatus()
        self.sync = PrSyncService(
            uow=deps[0],
            clock=deps[1],
            status=self.github,
            prs=self.prs,
            runs=self.runs,
            steps=self.steps,
        )


@pytest.fixture
def world() -> World:
    return World()


async def test_tsk_fr_01_create_from_a_jira_key_imports_the_ticket(world: World) -> None:
    created = await world.create(CreateTask(jira_key=" cet-88 "))

    assert created.title == TICKET.summary
    assert created.description_md == TICKET.description_md
    assert created.status is TaskStatus.BACKLOG
    assert created.jira is not None
    assert (created.jira.key, created.jira.project, created.jira.components) == (
        "CET-88",
        "CET",
        ("manifests",),
    )
    assert [e.event_type for e in world.uow.committed_events] == ["Tasks.TaskCreated"]


async def test_tsk_fr_01_my_title_and_description_win_over_the_ticket(world: World) -> None:
    created = await world.create(
        CreateTask(jira_key="CET-88", title="Manifests tab", description_md="")
    )
    assert (created.title, created.description_md) == ("Manifests tab", "")


async def test_tsk_fr_01_create_by_hand_or_refuse_nothing(world: World) -> None:
    created = await world.create(CreateTask(title="Spike: caching"))
    assert created.jira is None
    assert world.jira.reads == []
    with pytest.raises(InvalidValue, match="Jira key or a title"):
        await world.create(CreateTask())


async def test_one_open_task_per_ticket(world: World) -> None:
    first = await world.create(CreateTask(jira_key="CET-88"))
    with pytest.raises(InvariantViolation, match="CET-88 already has a task") as error:
        await world.create(CreateTask(jira_key="CET-88"))
    assert error.value.code == "TASK_EXISTS"

    await world.status(ChangeStatus(first.id, TaskStatus.CANCELLED))
    again = await world.create(CreateTask(jira_key="CET-88"))  # a closed one doesn't count
    assert again.id != first.id


async def test_unknown_tickets_are_not_found(world: World) -> None:
    with pytest.raises(NotFound):
        await world.create(CreateTask(jira_key="CET-1"))
    assert world.uow.store == {}


async def test_edit_status_and_outcomes_with_versions(world: World) -> None:
    created = await world.create(CreateTask(title="Spike"))
    edited = await world.edit(EditTask(created.id, notes_md="ask Ana", expected_version=1))
    assert (edited.notes_md, edited.version) == ("ask Ana", 2)
    with pytest.raises(ConcurrencyConflict):
        await world.edit(EditTask(created.id, title="x", expected_version=1))

    moved = await world.status(ChangeStatus(created.id, TaskStatus.IN_PROGRESS))
    assert moved.status is TaskStatus.IN_PROGRESS
    assert [t.id for t in await world.list([TaskStatus.IN_PROGRESS])] == [created.id]
    assert await world.list([TaskStatus.DONE]) == []

    with_pr = await world.add_outcome(
        AddOutcome(
            created.id, OutcomeKind.PULL_REQUEST, url="https://github.com/goshippo/api/pull/1"
        )
    )
    [outcome] = with_pr.outcomes
    assert outcome.url == "https://github.com/goshippo/api/pull/1"
    without = await world.remove_outcome(created.id, outcome.id)
    assert without.outcomes == ()
    assert (await world.get(created.id)).version == without.version


async def test_tsk_fr_02_choose_repos_found_by_the_scan(world: World) -> None:
    task = await world.create(CreateTask(jira_key="CET-88"))
    chosen = await world.set_repos(
        SetTaskRepos(
            task.id,
            (RepoChoice(f"{ROOT}/api"), RepoChoice(f"{ROOT}/rating", base_branch="develop")),
            expected_version=1,
        )
    )

    assert [(r.name, r.base_branch) for r in chosen.repos] == [
        ("api", "master"),
        ("rating", "develop"),
    ]
    assert chosen.version == 2
    assert world.uow.committed_events[-1].event_type == "Tasks.TaskReposChanged"
    assert set(world.uow.memory.by_project["CET"]) == {f"{ROOT}/api", f"{ROOT}/rating"}


async def test_tsk_fr_02_a_repo_cloned_since_the_scan_is_found_after_one_refresh(
    world: World,
) -> None:
    task = await world.create(CreateTask(title="Spike"))
    world.scanner.later = [repo("address")]

    chosen = await world.set_repos(SetTaskRepos(task.id, (RepoChoice(f"{ROOT}/address"),)))
    assert [r.name for r in chosen.repos] == ["address"]
    assert world.scanner.refreshes == 1
    assert world.uow.memory.by_project == {}  # no Jira project to remember it for

    with pytest.raises(InvalidValue, match="isn't a git repository"):
        await world.set_repos(SetTaskRepos(task.id, (RepoChoice(f"{ROOT}/nope"),)))


async def test_m3_d9_memory_counts_only_newly_added_repos(world: World) -> None:
    task = await world.create(CreateTask(jira_key="CET-88"))
    await world.set_repos(SetTaskRepos(task.id, (RepoChoice(f"{ROOT}/api"),)))
    await world.set_repos(
        SetTaskRepos(task.id, (RepoChoice(f"{ROOT}/api"), RepoChoice(f"{ROOT}/rating")))
    )
    uses = world.uow.memory.by_project["CET"]
    assert (uses[f"{ROOT}/api"].uses, uses[f"{ROOT}/rating"].uses) == (1, 1)


async def test_tsk_fr_02_suggestions_rank_used_before_then_the_ticket(world: World) -> None:
    task = await world.create(CreateTask(jira_key="CET-88"))
    world.uow.memory.by_project["CET"] = {f"{ROOT}/rating": RepoUse(3, NOW)}
    await world.set_repos(SetTaskRepos(task.id, (RepoChoice(f"{ROOT}/api"),)))

    listed = await world.repos(suggest_for=task.id)

    names = [r.name for r in listed.repos]
    # memory (3 uses, then the 1 just recorded), then the "manifests" component
    assert names == ["rating", "api", "manifest-service"]
    by_name = {r.name: r for r in listed.repos}
    assert (by_name["api"].chosen, by_name["rating"].chosen) == (True, False)
    assert by_name["rating"].reasons[0] == "Used 3 times for CET"
    assert (listed.root, listed.root_exists) == (ROOT, True)


async def test_without_a_task_the_repos_are_listed_by_name(world: World) -> None:
    listed = await world.repos(refresh=True)
    assert [r.name for r in listed.repos] == ["api", "manifest-service", "rating"]
    assert all(r.score == 0 and not r.chosen for r in listed.repos)
    assert world.scanner.refreshes == 1


PLAN_OUTPUT: dict[str, object] = {
    "summary": "One step",
    "spec_md": "",
    "acceptance_criteria": ["Tab shows manifests"],
    "risks": [],
    "steps": [{"title": "Add the tab", "description_md": "", "repo": "rating"}],
}


async def test_tsk_fr_03_plan_runs_the_planner_and_its_output_becomes_the_plan(
    world: World,
) -> None:
    task = await world.create(CreateTask(jira_key="CET-88"))
    await world.set_repos(SetTaskRepos(task.id, (RepoChoice(f"{ROOT}/rating"),)))

    planning = await world.plan(PlanTask(task.id))

    [started] = world.runs.started
    assert started["title"] == "CET-88"
    assert [r.name for r in started["repos"]] == ["rating"]  # type: ignore[attr-defined]
    instructions = str(started["instructions"])
    assert "Jira ticket CET-88" in instructions
    assert "Components: manifests" in instructions
    assert "Add new manifests tab" in instructions
    assert "one of these folder names: rating." in instructions
    assert (planning.status, planning.planner_run_id) == (TaskStatus.PLANNING, "run_1")

    world.runs.results["run_1"] = FinishedRun(succeeded=True, output=PLAN_OUTPUT)
    await world.run_finished(task.id, "run_1")
    await world.run_finished(task.id, "run_1")  # at-least-once delivery

    planned = await world.get(task.id)
    assert planned.plan is not None
    assert [s.title for s in planned.plan.steps] == ["Add the tab"]
    assert (planned.planner_run_id, planned.active_run_ids) == (None, ())
    types = [e.event_type for e in world.uow.committed_events]
    assert types.count("Tasks.PlanProposed") == 1


async def test_m3_d17_re_plan_sends_the_current_plan_and_my_notes(world: World) -> None:
    task = await world.create(CreateTask(jira_key="CET-88"))
    await world.set_repos(SetTaskRepos(task.id, (RepoChoice(f"{ROOT}/rating"),)))
    await world.plan(PlanTask(task.id))
    world.runs.results["run_1"] = FinishedRun(succeeded=True, output=PLAN_OUTPUT)
    await world.run_finished(task.id, "run_1")

    await world.plan(PlanTask(task.id, notes="Split the tab into two steps"))

    instructions = str(world.runs.started[1]["instructions"])
    assert "## The current plan (version 1)" in instructions
    assert "1. [rating] Add the tab" in instructions
    assert "Split the tab into two steps" in instructions


async def test_a_failed_planner_run_is_reported_and_planning_can_start_again(
    world: World,
) -> None:
    task = await world.create(CreateTask(jira_key="CET-88"))
    await world.set_repos(SetTaskRepos(task.id, (RepoChoice(f"{ROOT}/rating"),)))
    await world.plan(PlanTask(task.id))
    world.runs.results["run_1"] = FinishedRun(succeeded=False, reason="cancelled")
    await world.run_finished(task.id, "run_1")

    assert world.uow.committed_events[-1].event_type == "Tasks.PlanningFailed"
    again = await world.plan(PlanTask(task.id))
    assert again.planner_run_id == "run_2"


async def test_edit_and_approve_with_versions(world: World) -> None:
    task = await world.create(CreateTask(jira_key="CET-88"))
    await world.set_repos(SetTaskRepos(task.id, (RepoChoice(f"{ROOT}/rating"),)))
    await world.plan(PlanTask(task.id))
    world.runs.results["run_1"] = FinishedRun(succeeded=True, output=PLAN_OUTPUT)
    await world.run_finished(task.id, "run_1")
    current = await world.get(task.id)

    draft = PlanDraft(steps=[StepDraft("Add the tab", repo=f"{ROOT}/rating"), StepDraft("Test it")])
    with pytest.raises(ConcurrencyConflict):
        await world.edit_plan(EditPlan(task.id, draft, expected_version=current.version - 1))
    edited = await world.edit_plan(EditPlan(task.id, draft, expected_version=current.version))
    assert edited.plan is not None
    assert [s.n for s in edited.plan.steps] == [1, 2]

    approved = await world.approve_plan(task.id, edited.version)
    assert approved.plan is not None
    assert approved.plan.approved_at == NOW
    assert approved.status is TaskStatus.PLANNING  # M3-D19
