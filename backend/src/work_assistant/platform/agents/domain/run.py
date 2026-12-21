"""AgentRun aggregate (specs/04 §4-5): one execution of a profile, with its approvals.

The detailed log (messages, tool calls, results) is an append-only stream of run events
next to the aggregate (``agents.run_events``), not part of it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import ClassVar
from uuid import uuid4

from work_assistant.platform.agents.domain.profile import RunLimits, WorkspaceKind
from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityRecord
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation, NotFound
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId
from work_assistant.shared_kernel.domain.values import WorkItemRef

MAX_TITLE = 200
MAX_INSTRUCTIONS = 50_000


class AgentRunId(EntityId):
    prefix = "run"


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    #: Stopped by the daily budget; resumes when budget is available again.
    PAUSED = "paused"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    #: The app stopped while it ran.
    INTERRUPTED = "interrupted"

    @property
    def is_finished(self) -> bool:
        return self in _FINISHED

    @property
    def is_active(self) -> bool:
        return self in (RunStatus.RUNNING, RunStatus.WAITING_APPROVAL)


_FINISHED = frozenset(
    {RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED, RunStatus.INTERRUPTED}
)


@dataclass(frozen=True, slots=True)
class RepoRef:
    """One more repository a read-only run reads (M3-D16)."""

    path: str
    base_branch: str | None = None


@dataclass(frozen=True, slots=True)
class RunDocument:
    """A context document a run was given (S3.4b): kept on the run as its audit."""

    file_name: str
    title: str
    kind: str
    source: str | None
    size: int
    #: "characters" or "bytes"
    unit: str


MAX_RUN_DOCUMENTS = 20
MAX_RUN_REPOS = 5
MAX_OUTPUT_BYTES = 200_000


@dataclass(frozen=True, slots=True)
class Workspace:
    kind: WorkspaceKind
    repo_path: str | None = None
    base_branch: str | None = None
    branch: str | None = None
    #: Where the run works (the worktree); set when the workspace is prepared. For a
    #: read-only workspace, the folder holding one worktree per repo.
    path: str | None = None
    #: Read-only workspaces: the repositories after the first (``repo_path``).
    extra_repos: tuple[RepoRef, ...] = ()
    #: What a new ``branch`` starts from (another local branch, S3.5 / M3-D2); ``None``:
    #: the base branch. Read-only (one repo): the commit to check out instead of the base
    #: branch, already in the local clone (a PR's head, S5.3).
    start_point: str | None = None

    def __post_init__(self) -> None:
        git = (WorkspaceKind.GIT_WORKTREE, WorkspaceKind.GIT_WORKTREE_READONLY)
        if self.kind in git and not self.repo_path:
            raise InvalidValue("a git worktree run needs a repository")
        if self.extra_repos and self.kind is not WorkspaceKind.GIT_WORKTREE_READONLY:
            raise InvalidValue("only a read-only workspace reads several repositories")
        if 1 + len(self.extra_repos) > MAX_RUN_REPOS:
            raise InvalidValue(f"at most {MAX_RUN_REPOS} repositories per run")
        if self.branch and self.kind is not WorkspaceKind.GIT_WORKTREE:
            raise InvalidValue("only a git worktree run takes a branch")
        if self.start_point and not (
            self.kind is WorkspaceKind.GIT_WORKTREE
            or (self.kind is WorkspaceKind.GIT_WORKTREE_READONLY and not self.extra_repos)
        ):
            raise InvalidValue("a start point is for a git worktree or one read-only repository")

    @property
    def repos(self) -> tuple[RepoRef, ...]:
        first = (RepoRef(self.repo_path, self.base_branch),) if self.repo_path else ()
        return first + self.extra_repos


def repo_folders(repos: Sequence[RepoRef]) -> list[str]:
    """Folder name of each repo inside a read-only workspace: its own name, ``-2``… when
    two repos share one."""
    names: list[str] = []
    for repo in repos:
        base = repo.path.rstrip("/").rsplit("/", 1)[-1] or "repo"
        name, n = base, 2
        while name in names:
            name, n = f"{base}-{n}", n + 1
        names.append(name)
    return names


class ApprovalDecision(StrEnum):
    APPROVED = "approved"
    DENIED = "denied"


@dataclass
class Approval:
    """A side effect the agent wants to do, waiting for me (specs/04 §5)."""

    id: str
    action: str
    reason: str
    tool: str
    #: What exactly (command, file, MCP call input), shortened for display.
    detail: str
    requested_at: datetime
    decision: ApprovalDecision | None = None
    note: str | None = None
    decided_at: datetime | None = None

    @property
    def pending(self) -> bool:
        return self.decision is None

    @staticmethod
    def new(*, action: str, reason: str, tool: str, detail: str, at: datetime) -> "Approval":
        return Approval(uuid4().hex, action, reason, tool, detail[:4000], at)


# ----------------------------------------------------------------------------- events


@dataclass(frozen=True, kw_only=True)
class RunQueued(DomainEvent):
    event_type: ClassVar[str] = "Agents.RunQueued"
    profile: str
    title: str


@dataclass(frozen=True, kw_only=True)
class RunStatusChanged(DomainEvent):
    event_type: ClassVar[str] = "Agents.RunStatusChanged"
    status: RunStatus
    reason: str | None = None
    #: The item the run works for, so its module can follow it live (S3.5).
    owner: WorkItemRef | None = None


@dataclass(frozen=True, kw_only=True)
class ApprovalRequested(DomainEvent):
    """Something waits for me: notifications and the "Waiting for you" count."""

    event_type: ClassVar[str] = "Agents.ApprovalRequested"
    approval_id: str
    run_title: str
    action: str
    detail: str


@dataclass(frozen=True, kw_only=True)
class ApprovalResolved(DomainEvent):
    event_type: ClassVar[str] = "Agents.ApprovalResolved"
    approval_id: str
    decision: ApprovalDecision


@dataclass(frozen=True, kw_only=True)
class RunFinished(ActivityEvent):
    event_type: ClassVar[str] = "Agents.RunFinished"
    title: str
    profile: str
    status: RunStatus
    cost_usd: float
    #: The item the run works for (a task…), so its module can react (S3.4).
    owner: WorkItemRef | None = None

    def activity(self) -> ActivityRecord:
        verb = {RunStatus.SUCCEEDED: "finished", RunStatus.FAILED: "failed"}.get(
            self.status, str(self.status)
        )
        return ActivityRecord(
            kind="agents.run_finished",
            item=WorkItemRef("agents", "run", self.aggregate_id),
            summary=f"Agent run {verb}: {self.title}",
            metadata={
                "profile": self.profile,
                "status": self.status.value,
                "cost_usd": self.cost_usd,
            },
        )


EVENT_TYPES: tuple[type[DomainEvent], ...] = (
    RunQueued,
    RunStatusChanged,
    ApprovalRequested,
    ApprovalResolved,
    RunFinished,
)


# ----------------------------------------------------------------------------- aggregate

MAX_MCP_SERVERS = 20


def _server_names(names: Sequence[str]) -> tuple[str, ...]:
    unique = tuple(dict.fromkeys(n.strip() for n in names if n.strip()))
    if len(unique) > MAX_MCP_SERVERS:
        raise InvalidValue(f"at most {MAX_MCP_SERVERS} MCP servers per run")
    return unique


class AgentRun(AggregateRoot[AgentRunId]):
    def __init__(
        self,
        id: AgentRunId,  # noqa: A002
        *,
        profile: str,
        title: str,
        instructions: str,
        owner: WorkItemRef | None,
        workspace: Workspace,
        limits: RunLimits,
        status: RunStatus,
        created_at: datetime,
        status_reason: str | None = None,
        approvals: list[Approval] | None = None,
        cost_usd: float = 0.0,
        turns: int = 0,
        session_id: str | None = None,
        summary: str | None = None,
        parent_id: AgentRunId | None = None,
        started_at: datetime | None = None,
        finished_at: datetime | None = None,
        mcp_servers: tuple[str, ...] = (),
        output: dict[str, object] | None = None,
        context_docs: tuple[RunDocument, ...] = (),
        continues_id: AgentRunId | None = None,
        resume_session: str | None = None,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.profile = profile
        self.title = title
        self.instructions = instructions
        self.owner = owner
        self.workspace = workspace
        self.limits = limits
        self.status = status
        self.status_reason = status_reason
        self.approvals = approvals or []
        self.cost_usd = cost_usd
        self.turns = turns
        self.session_id = session_id
        self.summary = summary
        self.parent_id = parent_id
        self.created_at = created_at
        self.started_at = started_at
        self.finished_at = finished_at
        #: MCP servers chosen for this run (M2-D13); resolved when it starts.
        self.mcp_servers = mcp_servers
        #: What the run returned when its profile has an output schema (M3-D6).
        self.output = output
        #: The context documents it was given (S3.4b), in its context folder.
        self.context_docs = context_docs
        #: The finished run whose worktree this one took over (S3.5).
        self.continues_id = continues_id
        #: The runtime session it continues (M3-D25); ``None`` starts a new conversation.
        self.resume_session = resume_session

    @classmethod
    def queue(
        cls,
        *,
        profile: str,
        title: str,
        instructions: str,
        workspace: Workspace,
        limits: RunLimits,
        at: datetime,
        owner: WorkItemRef | None = None,
        parent_id: AgentRunId | None = None,
        mcp_servers: Sequence[str] = (),
        context_docs: Sequence[RunDocument] = (),
        continues_id: AgentRunId | None = None,
        resume_session: str | None = None,
    ) -> "AgentRun":
        title = " ".join(title.split())
        if not title or len(title) > MAX_TITLE:
            raise InvalidValue(f"title must be 1-{MAX_TITLE} characters")
        if not instructions.strip() or len(instructions) > MAX_INSTRUCTIONS:
            raise InvalidValue(f"instructions must be 1-{MAX_INSTRUCTIONS} characters")
        if len(context_docs) > MAX_RUN_DOCUMENTS:
            raise InvalidValue(f"at most {MAX_RUN_DOCUMENTS} context documents per run")
        run = cls(
            AgentRunId.new(),
            profile=profile,
            title=title,
            instructions=instructions.strip(),
            owner=owner,
            workspace=workspace,
            limits=limits,
            status=RunStatus.QUEUED,
            created_at=at,
            parent_id=parent_id,
            mcp_servers=_server_names(mcp_servers),
            context_docs=tuple(context_docs),
            continues_id=continues_id,
            resume_session=resume_session,
        )
        run._record(
            RunQueued(aggregate_id=str(run.id), occurred_at=at, profile=profile, title=title)
        )
        return run

    # ------------------------------------------------------------------ queries

    @property
    def pending_approvals(self) -> list[Approval]:
        return [a for a in self.approvals if a.pending]

    def approval(self, approval_id: str) -> Approval:
        for approval in self.approvals:
            if approval.id == approval_id:
                return approval
        raise NotFound(f"approval {approval_id} not found in run {self.id}")

    # ------------------------------------------------------------------ lifecycle

    def start(self, at: datetime) -> None:
        if self.status not in (RunStatus.QUEUED, RunStatus.PAUSED):
            raise InvariantViolation(f"a {self.status} run cannot start")
        if self.started_at is None:
            self.started_at = at
        self._status(RunStatus.RUNNING, at)

    def prepared(self, workspace: Workspace) -> None:
        """The workspace exists now (its path is known)."""
        self.workspace = workspace

    def pause(self, reason: str, at: datetime) -> None:
        if self.status is not RunStatus.QUEUED and not self.status.is_active:
            raise InvariantViolation(f"a {self.status} run cannot be paused")
        self._status(RunStatus.PAUSED, at, reason)

    def progress(self, *, cost_usd: float, turns: int, session_id: str | None) -> None:
        """Running totals reported by the runtime (no event: the run log has the detail)."""
        self.cost_usd = max(self.cost_usd, cost_usd)
        self.turns = max(self.turns, turns)
        if session_id:
            self.session_id = session_id

    def request_approval(self, approval: Approval) -> None:
        if not self.status.is_active:
            raise InvariantViolation(f"a {self.status} run cannot ask for approval")
        self.approvals.append(approval)
        self._record(
            ApprovalRequested(
                aggregate_id=str(self.id),
                occurred_at=approval.requested_at,
                approval_id=approval.id,
                run_title=self.title,
                action=approval.action,
                detail=approval.detail[:300],
            )
        )
        if self.status is not RunStatus.WAITING_APPROVAL:
            self._status(RunStatus.WAITING_APPROVAL, approval.requested_at, approval.action)

    def resolve_approval(
        self, approval_id: str, *, approved: bool, note: str | None, at: datetime
    ) -> Approval:
        approval = self.approval(approval_id)
        if not approval.pending:
            raise InvariantViolation("this approval was already answered", code="APPROVAL_ANSWERED")
        approval.decision = ApprovalDecision.APPROVED if approved else ApprovalDecision.DENIED
        approval.note = (note or "").strip()[:2000] or None
        approval.decided_at = at
        self._record(
            ApprovalResolved(
                aggregate_id=str(self.id),
                occurred_at=at,
                approval_id=approval.id,
                decision=approval.decision,
            )
        )
        if self.status is RunStatus.WAITING_APPROVAL and not self.pending_approvals:
            self._status(RunStatus.RUNNING, at)
        return approval

    def succeed(
        self, summary: str | None, at: datetime, output: dict[str, object] | None = None
    ) -> None:
        self.summary = (summary or "").strip()[:20_000] or None
        self.output = output
        self._finish(RunStatus.SUCCEEDED, at, None)

    def fail(self, reason: str, at: datetime) -> None:
        self._finish(RunStatus.FAILED, at, reason)

    def cancel(self, at: datetime) -> None:
        if self.status.is_finished:
            return
        self._finish(RunStatus.CANCELLED, at, "cancelled")

    def discard_workspace(self) -> Workspace:
        """Forget the run's worktree or temp folder once it is finished. Returns the old one."""
        if not self.status.is_finished and self.status is not RunStatus.PAUSED:
            raise InvariantViolation("cancel the run before discarding its workspace")
        old = self.workspace
        self.workspace = Workspace(
            old.kind,
            repo_path=old.repo_path,
            base_branch=old.base_branch,
            branch=old.branch,
            extra_repos=old.extra_repos,
            start_point=old.start_point,
        )
        return old

    def hand_over_workspace(self) -> Workspace:
        """Give this finished run's worktree to the run that continues it (S3.5): this run
        no longer owns it, so discarding this run's workspace can't remove it."""
        if not self.status.is_finished:
            raise InvariantViolation(
                f"this run is {self.status}: only a finished run's worktree can be reused",
                code="RUN_NOT_FINISHED",
            )
        if self.workspace.kind is not WorkspaceKind.GIT_WORKTREE or not self.workspace.path:
            raise InvariantViolation(
                "this run's worktree is gone: start a new run", code="WORKSPACE_GONE"
            )
        return self.discard_workspace()

    def interrupt(self, at: datetime) -> None:
        """The app stopped while the run was active."""
        if not self.status.is_active:
            return
        self._finish(RunStatus.INTERRUPTED, at, "the app stopped while this run was working")

    # ------------------------------------------------------------------ internals

    def _finish(self, status: RunStatus, at: datetime, reason: str | None) -> None:
        if self.status.is_finished:
            raise InvariantViolation(f"this run already {self.status}")
        for approval in self.pending_approvals:  # nobody is waiting for them any more
            approval.decision, approval.decided_at = ApprovalDecision.DENIED, at
            approval.note = "the run ended"
        self.finished_at = at
        self._status(status, at, reason)
        self._record(
            RunFinished(
                aggregate_id=str(self.id),
                occurred_at=at,
                title=self.title,
                profile=self.profile,
                status=status,
                cost_usd=round(self.cost_usd, 4),
                owner=self.owner,
            )
        )

    def _status(self, status: RunStatus, at: datetime, reason: str | None = None) -> None:
        self.status, self.status_reason = status, reason
        self._record(
            RunStatusChanged(
                aggregate_id=str(self.id),
                occurred_at=at,
                status=status,
                reason=reason,
                owner=self.owner,
            )
        )


@dataclass(frozen=True)
class RunEventKind:
    """Kinds of entries in a run's log (specs/04 §4)."""

    MESSAGE: ClassVar[str] = "message"
    THINKING: ClassVar[str] = "thinking_summary"
    TOOL_CALL: ClassVar[str] = "tool_call"
    TOOL_RESULT: ClassVar[str] = "tool_result"
    #: The context documents the run was given (S3.4b).
    CONTEXT: ClassVar[str] = "context"
    APPROVAL_REQUESTED: ClassVar[str] = "approval_requested"
    APPROVAL_RESOLVED: ClassVar[str] = "approval_resolved"
    USER_MESSAGE: ClassVar[str] = "user_message"
    COST: ClassVar[str] = "cost_update"
    STATUS: ClassVar[str] = "status_changed"
    OUTCOME: ClassVar[str] = "outcome"
    ERROR: ClassVar[str] = "error"
    #: Something the run does without (e.g. an MCP server that isn't connected).
    WARNING: ClassVar[str] = "warning"
    ALL: ClassVar[frozenset[str]] = frozenset(
        {
            "message", "thinking_summary", "tool_call", "tool_result", "approval_requested",
            "approval_resolved", "user_message", "cost_update", "status_changed", "outcome",
            "context",
            "error", "warning",
        }
    )  # fmt: skip
