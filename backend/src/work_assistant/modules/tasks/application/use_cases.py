"""Use cases (commands and queries). Depend only on ports and the domain."""

from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import datetime

from work_assistant.modules.tasks.application.context import ContextView
from work_assistant.modules.tasks.application.ports import (
    AgentRuns,
    JiraTickets,
    RepoScan,
    RepoScanner,
    RunContext,
    TasksUnitOfWork,
)
from work_assistant.modules.tasks.domain.plan import (
    Plan,
    PlanDraft,
    PlanStep,
    draft_from_output,
    repo_folders,
)
from work_assistant.modules.tasks.domain.repos import Suggestion, TaskRepo, suggest
from work_assistant.modules.tasks.domain.steps import StepRun
from work_assistant.modules.tasks.domain.task import (
    JiraSnapshot,
    OutcomeSource,
    Task,
    TaskId,
    TaskOutcome,
    TaskStatus,
)
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.values import OutcomeKind, WorkItemRef

type UowFactory = Callable[[], TasksUnitOfWork]


@dataclass(frozen=True)
class JiraView:
    key: str
    url: str
    status: str | None
    issue_type: str | None
    priority: str | None
    project: str | None
    parent_key: str | None
    labels: tuple[str, ...]
    components: tuple[str, ...]

    @staticmethod
    def of(jira: JiraSnapshot) -> "JiraView":
        return JiraView(
            key=jira.key,
            url=jira.url,
            status=jira.status,
            issue_type=jira.issue_type,
            priority=jira.priority,
            project=jira.project,
            parent_key=jira.parent_key,
            labels=jira.labels,
            components=jira.components,
        )


@dataclass(frozen=True)
class OutcomeView:
    id: str
    kind: OutcomeKind
    title: str
    url: str | None
    content_md: str | None
    source: OutcomeSource
    run_id: str | None
    created_at: datetime
    #: The plan step it came from (S3.6).
    step: int | None = None

    @staticmethod
    def of(item: TaskOutcome) -> "OutcomeView":
        outcome = item.outcome
        return OutcomeView(
            id=item.id,
            kind=outcome.kind,
            title=outcome.title,
            url=outcome.ref.url if outcome.ref else None,
            content_md=outcome.content_md,
            source=item.source,
            run_id=item.run_id,
            created_at=outcome.created_at,
            step=item.step,
        )


@dataclass(frozen=True)
class TaskRepoView:
    path: str
    name: str
    base_branch: str


@dataclass(frozen=True)
class TaskView:
    """Read DTO returned to the interface layer."""

    id: str
    title: str
    status: TaskStatus
    description_md: str
    notes_md: str
    jira: JiraView | None
    outcomes: tuple[OutcomeView, ...]
    repos: tuple[TaskRepoView, ...]
    active_run_ids: tuple[str, ...]
    created_at: datetime
    updated_at: datetime
    version: int
    plan: Plan | None = None
    planner_run_id: str | None = None
    planning_error: str | None = None
    context: tuple[ContextView, ...] = ()
    #: The plan's steps that have started (S3.5), and the *Start all* queue.
    steps: tuple[StepRun, ...] = ()
    step_queue: tuple[int, ...] = ()
    cost_usd: float = 0.0
    #: PR sync (S3.7): steps needing a retarget or able to rebase, the done hint, the
    #: last sync, and what cleanup would remove.
    retarget_steps: tuple[int, ...] = ()
    rebase_steps: tuple[int, ...] = ()
    done_suggested: bool = False
    prs_synced_at: datetime | None = None
    prs_sync_error: str | None = None
    cleanup_branches: tuple[str, ...] = ()
    cleaned_up_at: datetime | None = None
    #: Where it came from (S6.4): an Incidents investigation.
    origin: WorkItemRef | None = None

    @staticmethod
    def of(task: Task) -> "TaskView":
        return TaskView(
            id=str(task.id),
            title=task.title,
            status=task.status,
            description_md=task.description_md,
            notes_md=task.notes_md,
            jira=JiraView.of(task.jira) if task.jira else None,
            outcomes=tuple(OutcomeView.of(o) for o in task.outcomes),
            repos=tuple(TaskRepoView(r.path, r.name, r.base_branch) for r in task.repos),
            active_run_ids=task.active_run_ids,
            created_at=task.created_at,
            updated_at=task.updated_at,
            version=task.version,
            plan=task.plan,
            planner_run_id=task.planner_run_id,
            planning_error=task.planning_error,
            context=tuple(ContextView.of(d) for d in task.context),
            steps=task.steps,
            step_queue=task.step_queue,
            cost_usd=task.total_cost_usd,
            retarget_steps=tuple(s.n for s in task.steps if task.needs_retarget(s.n)),
            rebase_steps=tuple(s.n for s in task.steps if task.can_rebase(s.n)),
            done_suggested=task.done_suggested,
            prs_synced_at=task.prs_synced_at,
            prs_sync_error=task.prs_sync_error,
            cleanup_branches=task.cleanup_targets()[1],
            cleaned_up_at=task.cleaned_up_at,
            origin=task.origin,
        )


class _Handler:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock


# ------------------------------------------------------------------ commands


@dataclass(frozen=True)
class CreateTask:
    """From a Jira key, or by hand with a title (TSK-FR-01). With a key, ``title`` and
    ``description_md`` default to the ticket's."""

    jira_key: str | None = None
    title: str | None = None
    description_md: str | None = None


class CreateTaskHandler(_Handler):
    def __init__(self, uow: UowFactory, clock: Clock, jira: JiraTickets) -> None:
        super().__init__(uow, clock)
        self._jira = jira

    async def __call__(self, cmd: CreateTask) -> TaskView:
        if cmd.jira_key and cmd.jira_key.strip():
            task = await self._from_jira(cmd)
        elif cmd.title:
            task = Task.create(
                title=cmd.title, description_md=cmd.description_md, at=self._clock.now()
            )
        else:
            raise InvalidValue("give a Jira key or a title")
        async with self._uow() as uow:
            if task.jira and (existing := await uow.tasks.open_for_jira(task.jira.key)):
                raise InvariantViolation(
                    f"{task.jira.key} already has a task: “{existing.title}”",
                    code="TASK_EXISTS",
                )
            await uow.tasks.add(task)
            await uow.commit()
        return TaskView.of(task)

    async def _from_jira(self, cmd: CreateTask) -> Task:
        ticket = await self._jira.ticket(cmd.jira_key or "")
        snapshot = JiraSnapshot(
            key=ticket.key,
            url=ticket.url,
            status=ticket.status,
            issue_type=ticket.issue_type,
            priority=ticket.priority,
            project=ticket.project,
            parent_key=ticket.parent_key,
            labels=ticket.labels,
            components=ticket.components,
        )
        description = (
            cmd.description_md if cmd.description_md is not None else ticket.description_md
        )
        return Task.create(
            title=cmd.title or ticket.summary or ticket.key,
            description_md=description,
            jira=snapshot,
            at=self._clock.now(),
        )


@dataclass(frozen=True)
class EditTask:
    task_id: str
    title: str | None = None
    description_md: str | None = None
    notes_md: str | None = None
    expected_version: int | None = None


class EditTaskHandler(_Handler):
    async def __call__(self, cmd: EditTask) -> TaskView:
        async with self._uow() as uow:
            task = await uow.tasks.get(TaskId.parse(cmd.task_id))
            task.edit(
                title=cmd.title,
                description_md=cmd.description_md,
                notes_md=cmd.notes_md,
                at=self._clock.now(),
            )
            await uow.tasks.save(task, expected_version=cmd.expected_version)
            await uow.commit()
        return TaskView.of(task)


@dataclass(frozen=True)
class ChangeStatus:
    task_id: str
    status: TaskStatus
    expected_version: int | None = None


class ChangeStatusHandler(_Handler):
    async def __call__(self, cmd: ChangeStatus) -> TaskView:
        async with self._uow() as uow:
            task = await uow.tasks.get(TaskId.parse(cmd.task_id))
            task.move_to(cmd.status, self._clock.now())
            await uow.tasks.save(task, expected_version=cmd.expected_version)
            await uow.commit()
        return TaskView.of(task)


@dataclass(frozen=True)
class AddOutcome:
    task_id: str
    kind: OutcomeKind
    title: str = ""
    url: str | None = None
    content_md: str | None = None


class AddOutcomeHandler(_Handler):
    async def __call__(self, cmd: AddOutcome) -> TaskView:
        async with self._uow() as uow:
            task = await uow.tasks.get(TaskId.parse(cmd.task_id))
            task.add_outcome(
                kind=cmd.kind,
                title=cmd.title,
                url=cmd.url,
                content_md=cmd.content_md,
                at=self._clock.now(),
            )
            await uow.tasks.save(task)
            await uow.commit()
        return TaskView.of(task)


class RemoveOutcomeHandler(_Handler):
    async def __call__(self, task_id: str, outcome_id: str) -> TaskView:
        async with self._uow() as uow:
            task = await uow.tasks.get(TaskId.parse(task_id))
            task.remove_outcome(outcome_id, self._clock.now())
            await uow.tasks.save(task)
            await uow.commit()
        return TaskView.of(task)


@dataclass(frozen=True)
class RepoChoice:
    path: str
    #: Default: the repository's default branch.
    base_branch: str | None = None


@dataclass(frozen=True)
class SetTaskRepos:
    task_id: str
    repos: tuple[RepoChoice, ...]
    expected_version: int | None = None


class SetTaskReposHandler(_Handler):
    """Which repositories a task works in (TSK-FR-02). Each must be one the scan found; the
    choice is remembered for the ticket's Jira project (M3-D9)."""

    def __init__(self, uow: UowFactory, clock: Clock, scanner: RepoScanner) -> None:
        super().__init__(uow, clock)
        self._scanner = scanner

    async def __call__(self, cmd: SetTaskRepos) -> TaskView:
        repos = await self._resolve(cmd.repos)
        now = self._clock.now()
        async with self._uow() as uow:
            task = await uow.tasks.get(TaskId.parse(cmd.task_id))
            before = {r.path for r in task.repos}
            task.set_repos(repos, now)
            await uow.tasks.save(task, expected_version=cmd.expected_version)
            added = [r.path for r in repos if r.path not in before]
            if task.jira and task.jira.project and added:
                await uow.repo_memory.record(task.jira.project, added, now)
            await uow.commit()
        return TaskView.of(task)

    async def _resolve(self, choices: tuple[RepoChoice, ...]) -> list[TaskRepo]:
        scan = await self._scanner.scan()
        if any(scan.find(c.path) is None for c in choices):
            scan = await self._scanner.scan(refresh=True)  # cloned since the last scan?
        resolved = []
        for choice in choices:
            found = scan.find(choice.path)
            if found is None:
                raise InvalidValue(f"{choice.path} isn't a git repository under {scan.root}")
            resolved.append(
                TaskRepo(found.path, found.name, choice.base_branch or found.base_branch)
            )
        return resolved


# ------------------------------------------------------------------ queries


@dataclass(frozen=True)
class RepoView:
    path: str
    name: str
    base_branch: str
    remote: str | None
    score: int
    reasons: tuple[str, ...]
    #: Already chosen for the task asked about.
    chosen: bool


@dataclass(frozen=True)
class RepoListView:
    root: str
    root_exists: bool
    scanned_at: datetime
    repos: tuple[RepoView, ...]


class ListReposHandler(_Handler):
    """The repos under the root; for a task, ranked by how well they fit it (TSK-FR-02)."""

    def __init__(self, uow: UowFactory, clock: Clock, scanner: RepoScanner) -> None:
        super().__init__(uow, clock)
        self._scanner = scanner

    async def __call__(
        self, *, suggest_for: str | None = None, refresh: bool = False
    ) -> RepoListView:
        scan = await self._scanner.scan(refresh=refresh)
        if suggest_for is None:
            ranked = suggest(scan.repos)
            chosen: set[str] = set()
        else:
            async with self._uow() as uow:
                task = await uow.tasks.get(TaskId.parse(suggest_for))
                project = task.jira.project if task.jira else None
                used = await uow.repo_memory.uses(project) if project else {}
            jira = task.jira
            ranked = suggest(
                scan.repos,
                text=f"{task.title}\n{task.description_md}",
                components=jira.components if jira else (),
                labels=jira.labels if jira else (),
                project=project,
                used=used,
            )
            chosen = {r.path for r in task.repos}
        return _list_view(scan, ranked, chosen)


def _list_view(scan: RepoScan, ranked: Sequence[Suggestion], chosen: set[str]) -> RepoListView:
    return RepoListView(
        root=scan.root,
        root_exists=scan.root_exists,
        scanned_at=scan.scanned_at,
        repos=tuple(
            RepoView(
                path=s.repo.path,
                name=s.repo.name,
                base_branch=s.repo.base_branch,
                remote=s.repo.remote,
                score=s.score,
                reasons=s.reasons,
                chosen=s.repo.path in chosen,
            )
            for s in ranked
        ),
    )


class GetTaskHandler(_Handler):
    async def __call__(self, task_id: str) -> TaskView:
        async with self._uow() as uow:
            return TaskView.of(await uow.tasks.get(TaskId.parse(task_id)))


class ListTasksHandler(_Handler):
    async def __call__(self, statuses: Collection[TaskStatus] | None = None) -> list[TaskView]:
        async with self._uow() as uow:
            return [TaskView.of(t) for t in await uow.tasks.list(statuses)]


# ------------------------------------------------------------------ plan (S3.4)


@dataclass(frozen=True)
class PlanTask:
    """Start the planner (TSK-FR-03). With ``notes`` and a plan: *Re-plan with my notes*
    (M3-D17). ``context_ids``: the task's context documents for this run, ``None`` = all
    (M3-D20)."""

    task_id: str
    notes: str | None = None
    context_ids: tuple[str, ...] | None = None


MAX_PLAN_NOTES = 10_000


class PlanTaskHandler(_Handler):
    def __init__(
        self,
        uow: UowFactory,
        clock: Clock,
        runs: AgentRuns,
        context: Callable[[Task, Sequence[str] | None], Awaitable[RunContext | None]],
    ) -> None:
        super().__init__(uow, clock)
        self._runs = runs
        self._context = context

    async def __call__(self, cmd: PlanTask) -> TaskView:
        notes = (cmd.notes or "").strip()
        if len(notes) > MAX_PLAN_NOTES:
            raise InvalidValue(f"notes must be at most {MAX_PLAN_NOTES} characters")
        task_id = TaskId.parse(cmd.task_id)
        async with self._uow() as uow:
            task = await uow.tasks.get(task_id)
        task.check_can_plan()
        context = await self._context(task, cmd.context_ids)
        run_id = await self._runs.start_planner(
            task_id=str(task.id),
            title=task.jira_key or task.title,
            instructions=planner_instructions(task, notes),
            repos=task.repos,
            context=context,
        )
        async with self._uow() as uow:
            task = await uow.tasks.get(task_id)
            task.planning_started(run_id, self._clock.now())
            await uow.tasks.save(task)
            await uow.commit()
        return TaskView.of(task)


class RunFinishedHandler(_Handler):
    """``Agents.RunFinished`` for one of my tasks' runs: the planner's output becomes the
    plan, a failure is recorded (idempotent: delivery is at-least-once)."""

    def __init__(self, uow: UowFactory, clock: Clock, runs: AgentRuns) -> None:
        super().__init__(uow, clock)
        self._runs = runs

    async def __call__(self, task_id: str, run_id: str) -> None:
        async with self._uow() as uow:
            task = await uow.tasks.get(TaskId.parse(task_id))
            if run_id not in task.active_run_ids and run_id != task.planner_run_id:
                return
        finished = await self._runs.finished(run_id)
        draft, failure = None, finished.reason
        if finished.succeeded:
            try:
                draft = draft_from_output(finished.output or {})
            except InvalidValue as invalid:
                failure = f"the plan isn't usable: {invalid}"
        async with self._uow() as uow:
            task = await uow.tasks.get(TaskId.parse(task_id))
            task.run_finished(run_id, self._clock.now(), draft=draft, failure=failure)
            await uow.tasks.save(task)
            await uow.commit()


@dataclass(frozen=True)
class EditPlan:
    task_id: str
    draft: PlanDraft
    expected_version: int | None = None


class EditPlanHandler(_Handler):
    async def __call__(self, cmd: EditPlan) -> TaskView:
        async with self._uow() as uow:
            task = await uow.tasks.get(TaskId.parse(cmd.task_id))
            task.edit_plan(cmd.draft, self._clock.now())
            await uow.tasks.save(task, expected_version=cmd.expected_version)
            await uow.commit()
        return TaskView.of(task)


class ApprovePlanHandler(_Handler):
    async def __call__(self, task_id: str, expected_version: int | None = None) -> TaskView:
        async with self._uow() as uow:
            task = await uow.tasks.get(TaskId.parse(task_id))
            task.approve_plan(self._clock.now())
            await uow.tasks.save(task, expected_version=expected_version)
            await uow.commit()
        return TaskView.of(task)


def planner_instructions(task: Task, notes: str = "") -> str:
    """What the planner gets about the task (the profile's prompt adds how to plan)."""
    lines = ["## The task", ""]
    jira = task.jira
    if jira:
        lines.append(f"Jira ticket {jira.key} (read it with the Atlassian tools if you need more):")
        facts = [
            ("Title", task.title),
            ("Status", jira.status),
            ("Type", jira.issue_type),
            ("Priority", jira.priority),
            ("Parent", jira.parent_key),
            ("Components", ", ".join(jira.components)),
            ("Labels", ", ".join(jira.labels)),
        ]
        lines += [f"- {k}: {v}" for k, v in facts if v]
    else:
        lines.append(f"Title: {task.title}")
    lines += ["", "### Description", "", task.description_md or "(none)"]
    if task.notes_md:
        lines += ["", "### My notes", "", task.notes_md]
    folders = repo_folders(task.repos)
    lines += [
        "",
        "## Repositories",
        "",
        "Each step's `repo` must be one of these folder names: " + ", ".join(folders) + ".",
    ]
    if task.plan is not None and notes:
        lines += ["", f"## The current plan (version {task.plan.version})", ""]
        lines += [task.plan.summary, ""] if task.plan.summary else []
        for step, folder in _steps_with_folders(task):
            lines.append(f"{step.n}. [{folder}] {step.title}")
        lines += [
            "",
            "## What I want changed",
            "",
            notes,
            "",
            "Return the whole revised plan.",
        ]
    elif notes:
        lines += ["", "## Notes for planning", "", notes]
    return "\n".join(lines)


def _steps_with_folders(task: Task) -> list[tuple[PlanStep, str]]:
    plan = task.plan
    if plan is None:
        return []
    by_path = dict(zip((r.path for r in task.repos), repo_folders(task.repos), strict=True))
    return [(s, by_path.get(s.repo_path, s.repo_path)) for s in plan.steps]
