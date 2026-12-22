"""HTTP API of the Tasks module (F3), mounted at ``/api/v1/tasks``."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, File, Header, Query, UploadFile, status
from pydantic import BaseModel, Field

from work_assistant.modules.tasks.application.context import (
    AddContextFileHandler,
    AddContextLinkHandler,
    ContextView,
    PreviewContextHandler,
    ReadContextAgainHandler,
    RemoveContextHandler,
    UploadedFile,
)
from work_assistant.modules.tasks.application.steps import (
    FollowUpStep,
    OpenPullRequest,
    StartAllSteps,
    StartStep,
    StepsService,
    TickCriterion,
)
from work_assistant.modules.tasks.application.sync import PrSyncService, RebaseStep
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
    JiraView,
    ListReposHandler,
    ListTasksHandler,
    OutcomeView,
    PlanTask,
    PlanTaskHandler,
    RemoveOutcomeHandler,
    RepoChoice,
    RepoListView,
    SetTaskRepos,
    SetTaskReposHandler,
    TaskView,
)
from work_assistant.modules.tasks.domain.context import (
    MAX_FILE_BYTES,
    MAX_URL,
    ContextKind,
    FileType,
)
from work_assistant.modules.tasks.domain.plan import (
    MAX_ITEM,
    MAX_STEP_TITLE,
    MAX_STEPS,
    MAX_TEXT,
    Plan,
    PlanDraft,
    StepDraft,
)
from work_assistant.modules.tasks.domain.repos import MAX_REPOS_PER_TASK
from work_assistant.modules.tasks.domain.steps import (
    CiState,
    PrState,
    PrStatus,
    PrSync,
    PullRequestProposal,
    ReviewState,
    StepRun,
    StepStatus,
)
from work_assistant.modules.tasks.domain.task import (
    MAX_DESCRIPTION,
    MAX_NOTES,
    MAX_TITLE,
    OutcomeSource,
    TaskStatus,
)
from work_assistant.shared_kernel.domain.values import OutcomeKind

IfMatch = Annotated[int | None, Header(description="Version the change is based on")]


class JiraResponse(BaseModel):
    key: str
    url: str
    status: str | None
    issue_type: str | None
    priority: str | None
    project: str | None
    parent_key: str | None
    labels: list[str]
    components: list[str]

    @staticmethod
    def of(view: JiraView) -> "JiraResponse":
        return JiraResponse(
            key=view.key,
            url=view.url,
            status=view.status,
            issue_type=view.issue_type,
            priority=view.priority,
            project=view.project,
            parent_key=view.parent_key,
            labels=list(view.labels),
            components=list(view.components),
        )


class OutcomeResponse(BaseModel):
    id: str
    kind: OutcomeKind
    title: str
    url: str | None
    content_md: str | None
    source: OutcomeSource
    run_id: str | None
    #: The plan step it came from (S3.6).
    step: int | None = None
    created_at: datetime

    @staticmethod
    def of(view: OutcomeView) -> "OutcomeResponse":
        return OutcomeResponse(
            id=view.id,
            kind=view.kind,
            title=view.title,
            url=view.url,
            content_md=view.content_md,
            source=view.source,
            run_id=view.run_id,
            step=view.step,
            created_at=view.created_at,
        )


class TaskRepoResponse(BaseModel):
    path: str
    name: str
    base_branch: str


class PlanStepResponse(BaseModel):
    n: int
    title: str
    description_md: str
    acceptance_criteria: list[str]
    #: The task repo it changes (a path from the task's ``repos``).
    repo_path: str
    files: list[str]


class CommitResponse(BaseModel):
    sha: str
    subject: str


class PullRequestResponse(BaseModel):
    """A done step's draft PR (S3.6, M3-D28): the card, then the PR."""

    status: PrStatus
    title: str
    body: str
    base: str
    head: str
    diff_stat: str
    commits: list[CommitResponse]
    number: int | None
    url: str | None
    error: str | None
    opened_at: datetime | None
    #: The branch was rebased: approving force-pushes it with a lease (M3-D33).
    rewritten: bool = False
    #: GitHub's view, once open (S3.7).
    sync: "PrSyncResponse | None" = None

    @staticmethod
    def of(pr: PullRequestProposal) -> "PullRequestResponse":
        return PullRequestResponse(
            status=pr.status,
            title=pr.title,
            body=pr.body,
            base=pr.base,
            head=pr.head,
            diff_stat=pr.diff_stat,
            commits=[CommitResponse(sha=c.sha, subject=c.subject) for c in pr.commits],
            number=pr.number,
            url=pr.url,
            error=pr.error,
            opened_at=pr.opened_at,
            rewritten=pr.rewritten,
            sync=PrSyncResponse.of(pr.sync) if pr.sync else None,
        )


class PrSyncResponse(BaseModel):
    state: PrState
    ci: CiState
    review: ReviewState
    base: str
    synced_at: datetime
    merged_at: datetime | None

    @staticmethod
    def of(sync: PrSync) -> "PrSyncResponse":
        return PrSyncResponse(
            state=sync.state,
            ci=sync.ci,
            review=sync.review,
            base=sync.base,
            synced_at=sync.synced_at,
            merged_at=sync.merged_at,
        )


class StepRunResponse(BaseModel):
    """A plan step at work (S3.5)."""

    n: int
    branch: str
    #: The earlier step's branch it started from; null: the base branch.
    start_point: str | None
    status: StepStatus
    #: Its agent runs, oldest first; the last one is the current run.
    run_ids: list[str]
    run_id: str | None
    started_at: datetime | None
    finished_at: datetime | None
    cost_usd: float
    summary: str | None
    reason: str | None
    pr: PullRequestResponse | None = None

    @staticmethod
    def of(run: StepRun) -> "StepRunResponse":
        return StepRunResponse(
            n=run.n,
            branch=run.branch,
            start_point=run.start_point,
            status=run.status,
            run_ids=list(run.run_ids),
            run_id=run.run_id,
            started_at=run.started_at,
            finished_at=run.finished_at,
            cost_usd=run.cost_usd,
            summary=run.summary,
            reason=run.reason,
            pr=PullRequestResponse.of(run.pr) if run.pr else None,
        )


class PlanResponse(BaseModel):
    version: int
    summary: str
    spec_md: str
    acceptance_criteria: list[str]
    risks: list[str]
    steps: list[PlanStepResponse]
    #: The planner run that wrote it, or ``me``.
    source: str
    created_at: datetime
    approved_at: datetime | None
    #: Acceptance criteria I ticked (indexes, S3.5).
    checked: list[int] = []

    @staticmethod
    def of(plan: Plan) -> "PlanResponse":
        return PlanResponse(
            version=plan.version,
            summary=plan.summary,
            spec_md=plan.spec_md,
            acceptance_criteria=list(plan.acceptance_criteria),
            risks=list(plan.risks),
            steps=[
                PlanStepResponse(
                    n=st.n,
                    title=st.title,
                    description_md=st.description_md,
                    acceptance_criteria=list(st.acceptance_criteria),
                    repo_path=st.repo_path,
                    files=list(st.files),
                )
                for st in plan.steps
            ],
            source=plan.source,
            created_at=plan.created_at,
            approved_at=plan.approved_at,
            checked=list(plan.checked),
        )


class ContextFileResponse(BaseModel):
    name: str
    size: int
    media_type: str
    #: text | pdf | image
    type: FileType


class LastReadResponse(BaseModel):
    at: datetime
    chars: int


class ContextDocResponse(BaseModel):
    id: str
    kind: ContextKind
    title: str
    url: str | None
    file: ContextFileResponse | None
    added_at: datetime
    #: What the app got the last time it read it (links and text files).
    last_read: LastReadResponse | None

    @staticmethod
    def of(view: ContextView) -> "ContextDocResponse":
        f, r = view.file, view.last_read
        return ContextDocResponse(
            id=view.id,
            kind=view.kind,
            title=view.title,
            url=view.url,
            file=ContextFileResponse(name=f.name, size=f.size, media_type=f.media_type, type=f.type)
            if f
            else None,
            added_at=view.added_at,
            last_read=LastReadResponse(at=r.at, chars=r.chars) if r else None,
        )


class ContextPreviewResponse(BaseModel):
    doc: ContextDocResponse
    #: The text the agent gets (first 20 000 characters); null for PDFs and images.
    text: str | None
    truncated: bool
    pages: int | None


class OriginResponse(BaseModel):
    module: str
    type: str
    id: str


class TaskResponse(BaseModel):
    id: str
    title: str
    status: TaskStatus
    description_md: str
    notes_md: str
    jira: JiraResponse | None
    outcomes: list[OutcomeResponse]
    repos: list[TaskRepoResponse]
    active_run_ids: list[str]
    created_at: datetime
    updated_at: datetime
    version: int
    plan: PlanResponse | None = None
    #: The planner run working on a new plan, if any (S3.4).
    planner_run_id: str | None = None
    #: Why the last planner run gave no plan.
    planning_error: str | None = None
    #: Links and files its agent runs can read (S3.4b).
    context: list[ContextDocResponse] = []
    #: The plan's steps that have started (S3.5).
    steps: list[StepRunResponse] = []
    #: *Start all*: step numbers still to start, in order (M3-D24).
    step_queue: list[int] = []
    #: The steps' runs, in total.
    cost_usd: float = 0.0
    #: S3.7: steps whose PR needs retargeting (M3-D32) or can be rebased (M3-D33).
    retarget_steps: list[int] = []
    rebase_steps: list[int] = []
    #: "All PRs merged — mark done?" (M3-D5, D35).
    done_suggested: bool = False
    prs_synced_at: datetime | None = None
    prs_sync_error: str | None = None
    #: The merged local branches cleanup would delete (M3-D34).
    cleanup_branches: list[str] = []
    cleaned_up_at: datetime | None = None
    origin: OriginResponse | None = Field(
        default=None, description="Where it came from: an Incidents investigation (S6.4)"
    )

    @staticmethod
    def of(view: TaskView) -> "TaskResponse":
        return TaskResponse(
            id=view.id,
            title=view.title,
            status=view.status,
            description_md=view.description_md,
            notes_md=view.notes_md,
            jira=JiraResponse.of(view.jira) if view.jira else None,
            outcomes=[OutcomeResponse.of(o) for o in view.outcomes],
            repos=[
                TaskRepoResponse(path=r.path, name=r.name, base_branch=r.base_branch)
                for r in view.repos
            ],
            active_run_ids=list(view.active_run_ids),
            created_at=view.created_at,
            updated_at=view.updated_at,
            version=view.version,
            plan=PlanResponse.of(view.plan) if view.plan else None,
            planner_run_id=view.planner_run_id,
            planning_error=view.planning_error,
            context=[ContextDocResponse.of(d) for d in view.context],
            steps=[StepRunResponse.of(r) for r in view.steps],
            step_queue=list(view.step_queue),
            cost_usd=view.cost_usd,
            retarget_steps=list(view.retarget_steps),
            rebase_steps=list(view.rebase_steps),
            done_suggested=view.done_suggested,
            prs_synced_at=view.prs_synced_at,
            prs_sync_error=view.prs_sync_error,
            cleanup_branches=list(view.cleanup_branches),
            cleaned_up_at=view.cleaned_up_at,
            origin=(
                OriginResponse(module=view.origin.module, type=view.origin.type, id=view.origin.id)
                if view.origin
                else None
            ),
        )


class CreateTaskRequest(BaseModel):
    """A Jira key (title and description come from the ticket), or a title."""

    jira_key: str | None = Field(default=None, max_length=50, examples=["CET-88"])
    title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE)
    description_md: str | None = Field(default=None, max_length=MAX_DESCRIPTION)


class EditTaskRequest(BaseModel):
    """Only the fields present are changed."""

    title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE)
    description_md: str | None = Field(default=None, max_length=MAX_DESCRIPTION)
    notes_md: str | None = Field(default=None, max_length=MAX_NOTES)


class ChangeStatusRequest(BaseModel):
    status: TaskStatus


class AddOutcomeRequest(BaseModel):
    kind: OutcomeKind
    title: str = Field(default="", max_length=MAX_TITLE)
    url: str | None = Field(default=None, max_length=2000)
    content_md: str | None = Field(default=None, max_length=MAX_DESCRIPTION)


class RepoResponse(BaseModel):
    path: str
    name: str
    base_branch: str
    remote: str | None
    #: How well it fits the task asked about (0: no match); the list is best first.
    score: int
    reasons: list[str]
    #: Already chosen for that task.
    chosen: bool


class RepoListResponse(BaseModel):
    root: str
    root_exists: bool
    scanned_at: datetime
    repos: list[RepoResponse]

    @staticmethod
    def of(view: RepoListView) -> "RepoListResponse":
        return RepoListResponse(
            root=view.root,
            root_exists=view.root_exists,
            scanned_at=view.scanned_at,
            repos=[
                RepoResponse(
                    path=r.path,
                    name=r.name,
                    base_branch=r.base_branch,
                    remote=r.remote,
                    score=r.score,
                    reasons=list(r.reasons),
                    chosen=r.chosen,
                )
                for r in view.repos
            ],
        )


class RepoChoiceRequest(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    base_branch: str | None = Field(default=None, max_length=200)


class SetReposRequest(BaseModel):
    """The task's repositories, in order (replaces the current ones)."""

    repos: list[RepoChoiceRequest] = Field(max_length=MAX_REPOS_PER_TASK)


class PlanRequest(BaseModel):
    #: *Re-plan with my notes* (M3-D17): what to change in the current plan.
    notes: str | None = Field(default=None, max_length=10_000)
    #: The task's context documents for this run; null = all of them (M3-D20).
    context_ids: list[str] | None = Field(default=None, max_length=20)


class StartStepRequest(BaseModel):
    #: The task's context documents for this run; null = all of them (M3-D20).
    context_ids: list[str] | None = Field(default=None, max_length=20)


class FollowUpRequest(BaseModel):
    text: str = Field(min_length=1, max_length=10_000)
    #: A finished step: the documents its continuing run gets; null = all (M3-D25).
    context_ids: list[str] | None = Field(default=None, max_length=20)


class OpenPullRequestRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(default="", max_length=60_000)


class TickRequest(BaseModel):
    checked: bool


class AddLinkRequest(BaseModel):
    url: str = Field(min_length=1, max_length=MAX_URL)
    #: Default: the page's or ticket's own title.
    title: str | None = Field(default=None, max_length=200)


Item = Annotated[str, Field(max_length=MAX_ITEM)]


class PlanStepRequest(BaseModel):
    title: str = Field(min_length=1, max_length=MAX_STEP_TITLE)
    description_md: str = Field(default="", max_length=MAX_TEXT)
    acceptance_criteria: list[Item] = Field(default=[], max_length=30)
    #: A repo path from the task's ``repos`` (or its name).
    repo_path: str = Field(min_length=1, max_length=1000)
    files: list[Item] = Field(default=[], max_length=50)


class EditPlanRequest(BaseModel):
    """The whole plan as I want it; steps are numbered in this order."""

    summary: str = Field(default="", max_length=MAX_TEXT)
    spec_md: str = Field(default="", max_length=MAX_TEXT)
    acceptance_criteria: list[Item] = Field(default=[], max_length=30)
    risks: list[Item] = Field(default=[], max_length=30)
    steps: list[PlanStepRequest] = Field(min_length=1, max_length=MAX_STEPS)

    def draft(self) -> PlanDraft:
        return PlanDraft(
            summary=self.summary,
            spec_md=self.spec_md,
            acceptance_criteria=self.acceptance_criteria,
            risks=self.risks,
            steps=tuple(
                StepDraft(
                    title=st.title,
                    description_md=st.description_md,
                    acceptance_criteria=st.acceptance_criteria,
                    repo=st.repo_path,
                    files=st.files,
                )
                for st in self.steps
            ),
        )


def build_router(
    *,
    create: CreateTaskHandler,
    get: GetTaskHandler,
    list_tasks: ListTasksHandler,
    edit: EditTaskHandler,
    change_status: ChangeStatusHandler,
    add_outcome: AddOutcomeHandler,
    remove_outcome: RemoveOutcomeHandler,
    list_repos: ListReposHandler,
    set_repos: SetTaskReposHandler,
    plan: PlanTaskHandler,
    edit_plan: EditPlanHandler,
    approve_plan: ApprovePlanHandler,
    add_context_link: AddContextLinkHandler,
    add_context_file: AddContextFileHandler,
    remove_context: RemoveContextHandler,
    read_context_again: ReadContextAgainHandler,
    preview_context: PreviewContextHandler,
    steps: StepsService,
    sync: PrSyncService,
) -> APIRouter:
    router = APIRouter()

    # Before "/{task_id}", which would read "repos" as a task id.
    @router.get("/repos", response_model=RepoListResponse, operation_id="listRepos")
    async def list_repos_route(
        suggest_for: Annotated[
            str | None, Query(description="A task id: rank the repos for it")
        ] = None,
        refresh: Annotated[bool, Query(description="Scan the folder again")] = False,
    ) -> RepoListResponse:
        """Git repositories under the repos root (``~/dev/projects``)."""
        return RepoListResponse.of(await list_repos(suggest_for=suggest_for, refresh=refresh))

    @router.get("", response_model=list[TaskResponse], operation_id="listTasks")
    async def list_items(
        status_: Annotated[
            list[TaskStatus] | None, Query(alias="status", description="Default: all")
        ] = None,
    ) -> list[TaskResponse]:
        """Most recently updated first."""
        return [TaskResponse.of(t) for t in await list_tasks(status_)]

    @router.post(
        "",
        response_model=TaskResponse,
        status_code=status.HTTP_201_CREATED,
        operation_id="createTask",
    )
    async def create_item(body: CreateTaskRequest) -> TaskResponse:
        """From a Jira key (read through Atlassian's MCP, never written) or by hand."""
        view = await create(
            CreateTask(jira_key=body.jira_key, title=body.title, description_md=body.description_md)
        )
        return TaskResponse.of(view)

    @router.get("/{task_id}", response_model=TaskResponse, operation_id="getTask")
    async def get_item(task_id: str) -> TaskResponse:
        return TaskResponse.of(await get(task_id))

    @router.patch("/{task_id}", response_model=TaskResponse, operation_id="editTask")
    async def edit_item(
        task_id: str, body: EditTaskRequest, if_match: IfMatch = None
    ) -> TaskResponse:
        view = await edit(
            EditTask(
                task_id,
                title=body.title,
                description_md=body.description_md,
                notes_md=body.notes_md,
                expected_version=if_match,
            )
        )
        return TaskResponse.of(view)

    @router.post("/{task_id}:status", response_model=TaskResponse, operation_id="changeTaskStatus")
    async def status_item(
        task_id: str, body: ChangeStatusRequest, if_match: IfMatch = None
    ) -> TaskResponse:
        view = await change_status(ChangeStatus(task_id, body.status, expected_version=if_match))
        return TaskResponse.of(view)

    @router.post(
        "/{task_id}/outcomes",
        response_model=TaskResponse,
        status_code=status.HTTP_201_CREATED,
        operation_id="addTaskOutcome",
    )
    async def add_outcome_item(task_id: str, body: AddOutcomeRequest) -> TaskResponse:
        view = await add_outcome(
            AddOutcome(
                task_id, body.kind, title=body.title, url=body.url, content_md=body.content_md
            )
        )
        return TaskResponse.of(view)

    @router.delete(
        "/{task_id}/outcomes/{outcome_id}",
        response_model=TaskResponse,
        operation_id="removeTaskOutcome",
    )
    async def remove_outcome_item(task_id: str, outcome_id: str) -> TaskResponse:
        return TaskResponse.of(await remove_outcome(task_id, outcome_id))

    @router.put("/{task_id}/repos", response_model=TaskResponse, operation_id="setTaskRepos")
    async def set_repos_route(
        task_id: str, body: SetReposRequest, if_match: IfMatch = None
    ) -> TaskResponse:
        view = await set_repos(
            SetTaskRepos(
                task_id,
                tuple(RepoChoice(r.path, r.base_branch) for r in body.repos),
                expected_version=if_match,
            )
        )
        return TaskResponse.of(view)

    @router.post("/{task_id}:plan", response_model=TaskResponse, operation_id="planTask")
    async def plan_route(task_id: str, body: PlanRequest | None = None) -> TaskResponse:
        """Start the planner (TSK-FR-03). With ``notes``: re-plan the current plan (M3-D17)."""
        notes = body.notes if body else None
        chosen = tuple(body.context_ids) if body and body.context_ids is not None else None
        return TaskResponse.of(await plan(PlanTask(task_id, notes, chosen)))

    @router.put("/{task_id}/plan", response_model=TaskResponse, operation_id="editTaskPlan")
    async def edit_plan_route(
        task_id: str, body: EditPlanRequest, if_match: IfMatch = None
    ) -> TaskResponse:
        """My edit: a new plan version, to approve again."""
        view = await edit_plan(EditPlan(task_id, body.draft(), expected_version=if_match))
        return TaskResponse.of(view)

    @router.post(
        "/{task_id}/plan:approve", response_model=TaskResponse, operation_id="approveTaskPlan"
    )
    async def approve_plan_route(task_id: str, if_match: IfMatch = None) -> TaskResponse:
        return TaskResponse.of(await approve_plan(task_id, if_match))

    _step_routes(router, steps)
    _sync_routes(router, sync)

    # ------------------------------------------------------------------ context (S3.4b)

    @router.post(
        "/{task_id}/context/links",
        response_model=TaskResponse,
        status_code=status.HTTP_201_CREATED,
        operation_id="addContextLink",
    )
    async def add_link_route(task_id: str, body: AddLinkRequest) -> TaskResponse:
        """Read the link now (Confluence, GitHub, Jira or a web page) and keep it; one that
        can't be read is refused with why (422)."""
        await add_context_link(task_id, body.url, body.title)
        return TaskResponse.of(await get(task_id))

    @router.post(
        "/{task_id}/context/files",
        response_model=TaskResponse,
        status_code=status.HTTP_201_CREATED,
        operation_id="addContextFile",
    )
    async def add_file_route(task_id: str, file: Annotated[UploadFile, File()]) -> TaskResponse:
        """Text, markdown, code, PDF or an image, up to 20 MB."""
        data = await file.read(MAX_FILE_BYTES + 1)
        upload = UploadedFile(file.filename or "file", file.content_type or "", data)
        await add_context_file(task_id, upload)
        return TaskResponse.of(await get(task_id))

    @router.delete(
        "/{task_id}/context/{doc_id}", response_model=TaskResponse, operation_id="removeContext"
    )
    async def remove_context_route(task_id: str, doc_id: str) -> TaskResponse:
        await remove_context(task_id, doc_id)
        return TaskResponse.of(await get(task_id))

    @router.post(
        "/{task_id}/context/{doc_id}:read", response_model=TaskResponse, operation_id="readContext"
    )
    async def read_context_route(task_id: str, doc_id: str) -> TaskResponse:
        """*Read again*: a link's text now."""
        await read_context_again(task_id, doc_id)
        return TaskResponse.of(await get(task_id))

    @router.get(
        "/{task_id}/context/{doc_id}/preview",
        response_model=ContextPreviewResponse,
        operation_id="previewContext",
    )
    async def preview_context_route(task_id: str, doc_id: str) -> ContextPreviewResponse:
        """What the agent gets."""
        view = await preview_context(task_id, doc_id)
        return ContextPreviewResponse(
            doc=ContextDocResponse.of(view.doc),
            text=view.text,
            truncated=view.truncated,
            pages=view.pages,
        )

    return router


def _ids(body: "StartStepRequest | FollowUpRequest | None") -> tuple[str, ...] | None:
    return tuple(body.context_ids) if body and body.context_ids is not None else None


def _step_routes(router: APIRouter, steps: StepsService) -> None:
    """Plan steps at work (S3.5)."""

    @router.post(
        "/{task_id}/steps/{n}:start", response_model=TaskResponse, operation_id="startTaskStep"
    )
    async def start_step_route(
        task_id: str, n: int, body: StartStepRequest | None = None
    ) -> TaskResponse:
        """Start (or run again) step ``n``'s implementer on its branch (TSK-FR-04)."""
        return TaskResponse.of(await steps.start(StartStep(task_id, n, _ids(body))))

    @router.post(
        "/{task_id}/steps:start-all", response_model=TaskResponse, operation_id="startAllSteps"
    )
    async def start_all_route(task_id: str, body: StartStepRequest | None = None) -> TaskResponse:
        """The steps not done yet, one after another; a failure stops the rest (M3-D24)."""
        return TaskResponse.of(await steps.start_all(StartAllSteps(task_id, _ids(body))))

    @router.post(
        "/{task_id}/steps:stop-queue", response_model=TaskResponse, operation_id="stopTaskSteps"
    )
    async def stop_queue_route(task_id: str) -> TaskResponse:
        """The running step finishes; the rest of *Start all* won't start."""
        return TaskResponse.of(await steps.stop(task_id))

    @router.post(
        "/{task_id}/steps/{n}:follow-up",
        response_model=TaskResponse,
        operation_id="followUpTaskStep",
    )
    async def follow_up_route(task_id: str, n: int, body: FollowUpRequest) -> TaskResponse:
        """To the running agent, or continuing a finished step's conversation (TSK-FR-08)."""
        cmd = FollowUpStep(task_id, n, body.text, _ids(body))
        return TaskResponse.of(await steps.follow_up(cmd))

    @router.post(
        "/{task_id}/steps/{n}/pr:open",
        response_model=TaskResponse,
        operation_id="openStepPullRequest",
    )
    async def open_pr_route(task_id: str, n: int, body: OpenPullRequestRequest) -> TaskResponse:
        """My approval of this one draft PR: push the step's branch and open it (M3-D28)."""
        cmd = OpenPullRequest(task_id, n, body.title, body.body)
        return TaskResponse.of(await steps.open_pr(cmd))

    @router.post(
        "/{task_id}/steps/{n}/pr:dismiss",
        response_model=TaskResponse,
        operation_id="dismissStepPullRequest",
    )
    async def dismiss_pr_route(task_id: str, n: int) -> TaskResponse:
        """*Not now*: the step keeps an *Open PR* button (M3-D29)."""
        return TaskResponse.of(await steps.dismiss_pr(task_id, n))

    @router.post(
        "/{task_id}/steps/{n}/pr:propose",
        response_model=TaskResponse,
        operation_id="proposeStepPullRequest",
    )
    async def propose_pr_route(task_id: str, n: int) -> TaskResponse:
        """*Open PR*: the card again, with the branch's changes read again."""
        return TaskResponse.of(await steps.propose_pr(task_id, n))

    @router.put(
        "/{task_id}/plan/criteria/{index}",
        response_model=TaskResponse,
        operation_id="tickTaskCriterion",
    )
    async def tick_route(task_id: str, index: int, body: TickRequest) -> TaskResponse:
        """Tick an acceptance criterion on the Progress tab (TSK-FR-05)."""
        return TaskResponse.of(await steps.tick(TickCriterion(task_id, index, body.checked)))


def _sync_routes(router: APIRouter, sync: PrSyncService) -> None:
    """After the draft PRs (S3.7)."""

    @router.post("/{task_id}/prs:sync", response_model=TaskResponse, operation_id="syncTaskPrs")
    async def sync_route(task_id: str) -> TaskResponse:
        """*Refresh*: read the task's open PRs from GitHub now (M3-D4)."""
        return TaskResponse.of(await sync.sync(task_id))

    @router.post(
        "/{task_id}/steps/{n}/pr:retarget",
        response_model=TaskResponse,
        operation_id="retargetStepPullRequest",
    )
    async def retarget_route(task_id: str, n: int) -> TaskResponse:
        """My approval of "Retarget #124 to main?" (M3-D32)."""
        return TaskResponse.of(await sync.retarget(task_id, n))

    @router.post(
        "/{task_id}/steps/{n}:rebase", response_model=TaskResponse, operation_id="rebaseTaskStep"
    )
    async def rebase_route(
        task_id: str, n: int, body: StartStepRequest | None = None
    ) -> TaskResponse:
        """*Rebase onto main*: a follow-up to the step's implementer (M3-D33)."""
        return TaskResponse.of(await sync.rebase(RebaseStep(task_id, n, _ids(body))))

    @router.post(
        "/{task_id}:dismiss-done", response_model=TaskResponse, operation_id="dismissTaskDoneHint"
    )
    async def dismiss_done_route(task_id: str) -> TaskResponse:
        """*Not yet* on "All PRs merged — mark done?" (M3-D5)."""
        return TaskResponse.of(await sync.dismiss_done(task_id))

    @router.post("/{task_id}:cleanup", response_model=TaskResponse, operation_id="cleanUpTask")
    async def cleanup_route(task_id: str) -> TaskResponse:
        """After I confirm: its worktrees and merged local branches (TSK-FR-14, M3-D34)."""
        return TaskResponse.of(await sync.cleanup(task_id))
