"""HTTP adapter of the agents platform (``/api/v1/agents``)."""

from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response, status
from pydantic import BaseModel, Field

from work_assistant.platform.agents.application.ports import RunEvent
from work_assistant.platform.agents.application.use_cases import (
    AnswerApproval,
    AnswerApprovalHandler,
    CancelRunHandler,
    ClaudeAccess,
    DiscardWorkspaceHandler,
    GetRunHandler,
    ListProfilesHandler,
    ListRunsHandler,
    ResumeRunHandler,
    RunLogHandler,
    RunView,
    SendMessage,
    SendMessageHandler,
    StartRun,
    StartRunHandler,
    SummaryHandler,
)
from work_assistant.platform.agents.domain.profile import WorkspaceKind
from work_assistant.platform.agents.domain.run import (
    MAX_INSTRUCTIONS,
    MAX_TITLE,
    Approval,
    ApprovalDecision,
    RunStatus,
)
from work_assistant.shared_kernel.application.pagination import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    PageRequest,
)


class ApprovalResponse(BaseModel):
    id: str
    action: str
    reason: str
    tool: str
    detail: str
    requested_at: datetime
    decision: ApprovalDecision | None
    note: str | None
    decided_at: datetime | None

    @staticmethod
    def of(approval: Approval) -> "ApprovalResponse":
        return ApprovalResponse(**asdict(approval))


class RepoRefResponse(BaseModel):
    path: str
    base_branch: str | None


class RunDocumentResponse(BaseModel):
    file_name: str
    title: str
    kind: str
    source: str | None
    size: int
    unit: str


class WorkspaceResponse(BaseModel):
    kind: WorkspaceKind
    repo_path: str | None
    base_branch: str | None
    branch: str | None
    path: str | None
    #: Read-only runs: the other repositories they read (M3-D16).
    extra_repos: list[RepoRefResponse] = []
    #: What the branch was made from, when not the base branch (S3.5).
    start_point: str | None = None


class RunResponse(BaseModel):
    id: str
    profile: str
    title: str
    instructions: str
    workspace: WorkspaceResponse
    status: RunStatus
    status_reason: str | None
    approvals: list[ApprovalResponse]
    cost_usd: float
    max_cost_usd: float
    turns: int
    summary: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    version: int
    mcp_servers: list[str]
    #: Structured output (profiles with an output schema, M3-D6).
    output: dict[str, Any] | None = None
    #: The context documents the run was given (S3.4b).
    context_docs: list[RunDocumentResponse] = []
    #: The run whose worktree it took over, and whether it continues that conversation
    #: (S3.5, M3-D25).
    continues_id: str | None = None
    resumed: bool = False

    @staticmethod
    def of(view: RunView) -> "RunResponse":
        ws = view.workspace
        return RunResponse(
            id=view.id,
            profile=view.profile,
            title=view.title,
            instructions=view.instructions,
            workspace=WorkspaceResponse(
                kind=ws.kind,
                repo_path=ws.repo_path,
                base_branch=ws.base_branch,
                branch=ws.branch,
                path=ws.path,
                extra_repos=[
                    RepoRefResponse(path=r.path, base_branch=r.base_branch) for r in ws.extra_repos
                ],
                start_point=ws.start_point,
            ),
            status=view.status,
            status_reason=view.status_reason,
            approvals=[ApprovalResponse.of(a) for a in view.approvals],
            cost_usd=view.cost_usd,
            max_cost_usd=view.max_cost_usd,
            turns=view.turns,
            summary=view.summary,
            created_at=view.created_at,
            started_at=view.started_at,
            finished_at=view.finished_at,
            version=view.version,
            mcp_servers=list(view.mcp_servers),
            output=view.output,
            context_docs=[
                RunDocumentResponse(
                    file_name=d.file_name,
                    title=d.title,
                    kind=d.kind,
                    source=d.source,
                    size=d.size,
                    unit=d.unit,
                )
                for d in view.context_docs
            ],
            continues_id=view.continues_id,
            resumed=view.resumed,
        )


class RunPage(BaseModel):
    items: list[RunResponse]
    next_cursor: str | None


class RunEventResponse(BaseModel):
    seq: int
    kind: str
    payload: dict[str, Any]
    at: datetime

    @staticmethod
    def of(event: RunEvent) -> "RunEventResponse":
        return RunEventResponse(
            seq=event.seq, kind=event.kind, payload=dict(event.payload), at=event.at
        )


class RunLogResponse(BaseModel):
    items: list[RunEventResponse]


class StartRunRequest(BaseModel):
    profile: str = Field(examples=["general"])
    instructions: str = Field(min_length=1, max_length=MAX_INSTRUCTIONS)
    title: str | None = Field(default=None, max_length=MAX_TITLE)
    repo_path: str | None = Field(default=None, description="For profiles that use a worktree")
    base_branch: str | None = None
    mcp_servers: list[str] | None = Field(
        default=None, max_length=20, description="MCP servers to use; default: the profile's"
    )
    branch: str | None = Field(
        default=None, max_length=200, description="Worktree profiles: the branch to work on"
    )
    start_point: str | None = Field(
        default=None, max_length=200, description="What a new branch starts from"
    )
    reuse_workspace_of: str | None = Field(
        default=None, description="A finished run whose worktree this run takes over"
    )
    resume: bool = Field(default=False, description="Also continue that run's conversation")


class AnswerApprovalRequest(BaseModel):
    approved: bool
    note: str | None = Field(default=None, max_length=2000)


class MessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=10_000)


class ProfileResponse(BaseModel):
    id: str
    name: str
    description: str
    runtime: str
    workspace: WorkspaceKind
    max_cost_usd: float
    mcp_servers: list[str]


class ClaudeStatusResponse(BaseModel):
    connected: bool
    source: str | None = Field(description="keychain | environment")
    kind: str | None = Field(description="oauth_token (Claude Code login) | api_key")
    cli_path: str | None
    cli_version: str | None


class ClaudeTokenRequest(BaseModel):
    token: str = Field(min_length=10, max_length=500, description="From `claude setup-token`")


class ClaudeTestResponse(BaseModel):
    ok: bool
    message: str
    model: str | None


class SummaryResponse(BaseModel):
    waiting_approvals: int
    active_runs: int
    queued_runs: int
    cost_today_usd: float
    daily_budget_usd: float


def build_router(
    *,
    start: StartRunHandler,
    answer: AnswerApprovalHandler,
    cancel: CancelRunHandler,
    resume: ResumeRunHandler,
    discard: DiscardWorkspaceHandler,
    message: SendMessageHandler,
    list_runs: ListRunsHandler,
    get_run: GetRunHandler,
    run_log: RunLogHandler,
    summary: SummaryHandler,
    profiles: ListProfilesHandler,
    claude: ClaudeAccess,
) -> APIRouter:
    router = APIRouter()

    @router.get("/claude", response_model=ClaudeStatusResponse, operation_id="getClaudeStatus")
    async def claude_status() -> ClaudeStatusResponse:
        """Whether agents can reach Claude (token, Claude Code CLI)."""
        return ClaudeStatusResponse(**asdict(await claude.status()))

    @router.put(
        "/claude/token", response_model=ClaudeStatusResponse, operation_id="saveClaudeToken"
    )
    async def save_claude_token(body: ClaudeTokenRequest) -> ClaudeStatusResponse:
        """Save the token from `claude setup-token` in the Keychain (M2-D1)."""
        return ClaudeStatusResponse(**asdict(await claude.save(body.token)))

    @router.delete(
        "/claude/token", response_model=ClaudeStatusResponse, operation_id="removeClaudeToken"
    )
    async def remove_claude_token() -> ClaudeStatusResponse:
        return ClaudeStatusResponse(**asdict(await claude.remove()))

    @router.post("/claude:test", response_model=ClaudeTestResponse, operation_id="testClaude")
    async def test_claude() -> ClaudeTestResponse:
        """Send Claude a one-word question to check the connection."""
        return ClaudeTestResponse(**asdict(await claude.test()))

    @router.get("/profiles", response_model=list[ProfileResponse], operation_id="listAgentProfiles")
    async def list_profiles() -> list[ProfileResponse]:
        return [
            ProfileResponse(**{**asdict(p), "mcp_servers": list(p.mcp_servers)})
            for p in await profiles()
        ]

    @router.get("/summary", response_model=SummaryResponse, operation_id="getAgentsSummary")
    async def get_summary() -> SummaryResponse:
        """Approvals waiting for me, active/queued runs, today's estimated cost."""
        return SummaryResponse(**asdict(await summary()))

    @router.get("/runs", response_model=RunPage, operation_id="listAgentRuns")
    async def list_items(
        status_: Annotated[list[RunStatus] | None, Query(alias="status")] = None,
        limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
        cursor: str | None = None,
    ) -> RunPage:
        page = await list_runs(status_ or [], PageRequest(limit=limit, cursor=cursor))
        return RunPage(items=[RunResponse.of(r) for r in page.items], next_cursor=page.next_cursor)

    @router.post(
        "/runs",
        status_code=status.HTTP_201_CREATED,
        response_model=RunResponse,
        operation_id="startAgentRun",
    )
    async def start_item(body: StartRunRequest) -> RunResponse:
        """Queue a run; it starts as soon as a slot and budget are free."""
        view = await start(
            StartRun(
                profile=body.profile,
                instructions=body.instructions,
                title=body.title,
                repo_path=body.repo_path,
                base_branch=body.base_branch,
                mcp_servers=body.mcp_servers,
                branch=body.branch,
                start_point=body.start_point,
                reuse_workspace_of=body.reuse_workspace_of,
                resume=body.resume,
            )
        )
        return RunResponse.of(view)

    @router.get("/runs/{run_id}", response_model=RunResponse, operation_id="getAgentRun")
    async def get_item(run_id: str) -> RunResponse:
        return RunResponse.of(await get_run(run_id))

    @router.get("/runs/{run_id}/log", response_model=RunLogResponse, operation_id="getAgentRunLog")
    async def get_log(
        run_id: str,
        after: Annotated[int, Query(ge=0, description="Lines after this seq")] = 0,
        limit: Annotated[int, Query(ge=1, le=1000)] = 500,
    ) -> RunLogResponse:
        events = await run_log(run_id, after, limit)
        return RunLogResponse(items=[RunEventResponse.of(e) for e in events])

    @router.post(
        "/runs/{run_id}/approvals/{approval_id}:answer",
        response_model=RunResponse,
        operation_id="answerAgentApproval",
    )
    async def answer_item(
        run_id: str, approval_id: str, body: AnswerApprovalRequest
    ) -> RunResponse:
        """Approve or deny what the agent wants to do (specs/04 §5)."""
        view = await answer(
            AnswerApproval(run_id, approval_id, approved=body.approved, note=body.note)
        )
        return RunResponse.of(view)

    @router.post("/runs/{run_id}:cancel", response_model=RunResponse, operation_id="cancelAgentRun")
    async def cancel_item(run_id: str) -> RunResponse:
        return RunResponse.of(await cancel(run_id))

    @router.post("/runs/{run_id}:resume", response_model=RunResponse, operation_id="resumeAgentRun")
    async def resume_item(run_id: str) -> RunResponse:
        return RunResponse.of(await resume(run_id))

    @router.post(
        "/runs/{run_id}:discard", response_model=RunResponse, operation_id="discardAgentWorkspace"
    )
    async def discard_item(run_id: str) -> RunResponse:
        """Delete a finished run's worktree (its branch stays)."""
        return RunResponse.of(await discard(run_id))

    @router.post(
        "/runs/{run_id}/messages",
        status_code=status.HTTP_202_ACCEPTED,
        operation_id="sendAgentRunMessage",
    )
    async def message_item(run_id: str, body: MessageRequest) -> Response:
        """A follow-up message for a working run."""
        await message(SendMessage(run_id, body.text))
        return Response(status_code=status.HTTP_202_ACCEPTED)

    return router
