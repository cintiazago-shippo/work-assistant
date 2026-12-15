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
