"""Use cases of the agents platform: start, follow and control runs (specs/04)."""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Any

from work_assistant.platform.agents.application.ports import (
    AgentsConfig,
    AgentsUnitOfWork,
    ClaudeCliLocator,
    ClaudeCredentials,
    ClaudeProbe,
    ProbeResult,
    ProfileCatalog,
    RunEvent,
    WorkspaceManager,
)
from work_assistant.platform.agents.application.supervisor import RunSupervisor
from work_assistant.platform.agents.domain.profile import AgentProfile, WorkspaceKind
from work_assistant.platform.agents.domain.run import (
    AgentRun,
    AgentRunId,
    Approval,
    RepoRef,
    RunDocument,
    RunEventKind,
    RunStatus,
    Workspace,
)
from work_assistant.shared_kernel.application.pagination import Page, PageRequest
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.values import WorkItemRef

type UowFactory = Callable[[], AgentsUnitOfWork]


@dataclass(frozen=True)
class RunView:
    id: str
    profile: str
    title: str
    instructions: str
    owner: WorkItemRef | None
    workspace: Workspace
    status: RunStatus
    status_reason: str | None
    approvals: tuple[Approval, ...]
    cost_usd: float
    max_cost_usd: float
    turns: int
    summary: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    version: int
    mcp_servers: tuple[str, ...] = ()
    #: Structured output (profiles with an output schema, M3-D6).
    output: dict[str, object] | None = None
    context_docs: tuple[RunDocument, ...] = ()
    #: The run whose worktree it took over (S3.5) and whether it continues its conversation.
    continues_id: str | None = None
    resumed: bool = False
    session_id: str | None = None

    @staticmethod
    def of(run: AgentRun) -> "RunView":
        return RunView(
            id=str(run.id),
            profile=run.profile,
            title=run.title,
            instructions=run.instructions,
            owner=run.owner,
            workspace=run.workspace,
            status=run.status,
            status_reason=run.status_reason,
            approvals=tuple(run.approvals),
            cost_usd=round(run.cost_usd, 4),
            max_cost_usd=run.limits.max_cost_usd,
            turns=run.turns,
            summary=run.summary,
            created_at=run.created_at,
            started_at=run.started_at,
            finished_at=run.finished_at,
            version=run.version,
            mcp_servers=run.mcp_servers,
            output=run.output,
            context_docs=run.context_docs,
            continues_id=str(run.continues_id) if run.continues_id else None,
            resumed=run.resume_session is not None,
            session_id=run.session_id,
        )


class _Handler:
    def __init__(
        self,
        *,
        uow: UowFactory,
        clock: Clock,
        profiles: ProfileCatalog,
        supervisor: RunSupervisor,
        config: AgentsConfig,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._profiles = profiles
        self._supervisor = supervisor
        self._config = config


# ------------------------------------------------------------------ commands


@dataclass(frozen=True)
class StartRun:
    profile: str
    instructions: str
    title: str | None = None
    repo_path: str | None = None
    base_branch: str | None = None
    owner: WorkItemRef | None = None
    #: MCP servers for this run; ``None`` means the profile's (M2-D13).
    mcp_servers: Sequence[str] | None = None
    #: Read-only profiles: more repositories after ``repo_path`` (M3-D16).
    extra_repos: Sequence[RepoRef] = ()
    #: Context documents (S3.4b): a folder the owner prepared under the app's folder and
    #: what is in it. The run takes the folder over and deletes it when it ends.
    context_folder: str | None = None
    context_docs: Sequence[RunDocument] = ()
    #: Git worktree profiles: the branch to work on (made from ``start_point``, or checked
    #: out as it is when it exists) instead of a new ``wa/<title>-<id>`` (S3.5, M3-D1/D2).
    branch: str | None = None
    start_point: str | None = None
    #: Take over this finished run's worktree (same branch, its commits) instead of making
    #: one; with ``resume`` the run also continues its conversation (M3-D25). The repo and
    #: branch above are then ignored.
    reuse_workspace_of: str | None = None
    resume: bool = False


class StartRunHandler(_Handler):
    def __init__(self, *, workspaces: WorkspaceManager, **deps: Any) -> None:
        super().__init__(**deps)
        self._workspaces = workspaces

    async def __call__(self, cmd: StartRun) -> RunView:
        if bool(cmd.context_docs) != bool(cmd.context_folder):
            raise InvalidValue("context documents come with their folder")
        if cmd.resume and not cmd.reuse_workspace_of:
            raise InvalidValue("only a run that takes over another's worktree can resume it")
        profile = self._profiles.get(cmd.profile)
        run: AgentRun | None = None
        try:
            async with self._uow() as uow:
                previous = (
                    await uow.runs.get(AgentRunId.parse(cmd.reuse_workspace_of))
                    if cmd.reuse_workspace_of
                    else None
                )
                if previous is not None:
                    workspace, session = _taken_over(previous, cmd)
                else:
                    workspace, session = _workspace(profile, cmd), None
                run = AgentRun.queue(
                    profile=profile.id,
                    title=cmd.title or _title_from(cmd.instructions),
                    instructions=cmd.instructions,
                    workspace=workspace,
                    limits=profile.limits,
                    at=self._clock.now(),
                    owner=cmd.owner,
                    mcp_servers=(
                        profile.mcp_servers if cmd.mcp_servers is None else cmd.mcp_servers
                    ),
                    context_docs=cmd.context_docs,
                    continues_id=previous.id if previous is not None else None,
                    resume_session=session,
                )
                if cmd.context_folder:
                    await self._workspaces.adopt_context(cmd.context_folder, str(run.id))
                if previous is not None:
                    await uow.runs.save(previous, expected_version=previous.version)
                await uow.runs.add(run)
                await uow.commit()
        except Exception:
            if run is not None:
                await self._workspaces.remove_context(str(run.id))
            raise
        self._supervisor.submit(str(run.id))
        return RunView.of(run)


def _title_from(instructions: str) -> str:
    first = " ".join(instructions.strip().splitlines()[0].split()) if instructions.strip() else ""
    return first if len(first) <= 80 else first[:79] + "…"


def _workspace(profile: AgentProfile, cmd: StartRun) -> Workspace:
    if profile.repo_optional and not cmd.repo_path:
        if cmd.branch or cmd.start_point or cmd.extra_repos:
            raise InvalidValue("a run without a repository takes no branch or start point")
        return Workspace(WorkspaceKind.NONE)
    if profile.workspace in (WorkspaceKind.GIT_WORKTREE, WorkspaceKind.GIT_WORKTREE_READONLY):
        if not cmd.repo_path:
            raise InvalidValue(f"the {profile.name} profile works in a repository: choose one")
        return Workspace(
            profile.workspace,
            repo_path=cmd.repo_path,
            base_branch=cmd.base_branch,
            extra_repos=tuple(cmd.extra_repos),
            branch=cmd.branch,
            start_point=cmd.start_point,
        )
    if cmd.branch or cmd.start_point:
        raise InvalidValue(f"the {profile.name} profile doesn't work on a branch")
    return Workspace(profile.workspace)


def _taken_over(previous: AgentRun, cmd: StartRun) -> tuple[Workspace, str | None]:
    """The worktree (and session) a run takes over from ``previous`` (S3.5, M3-D25)."""
    if previous.owner != cmd.owner or previous.profile != cmd.profile:
        raise InvalidValue("a run can only take over a run of the same profile and owner")
    if cmd.resume and not previous.session_id:
        raise InvariantViolation(
            "that run has no conversation to continue: start the step again",
            code="NO_SESSION",
        )
    workspace = previous.hand_over_workspace()
    return workspace, previous.session_id if cmd.resume else None


@dataclass(frozen=True)
class AnswerApproval:
    run_id: str
    approval_id: str
    approved: bool
    note: str | None = None


class AnswerApprovalHandler(_Handler):
    async def __call__(self, cmd: AnswerApproval) -> RunView:
        run_id = AgentRunId.parse(cmd.run_id)
        run = await self._supervisor.update_run(
            run_id,
            lambda r: r.resolve_approval(
                cmd.approval_id, approved=cmd.approved, note=cmd.note, at=self._clock.now()
            ),
        )
        self._supervisor.answer(cmd.run_id, cmd.approval_id, cmd.approved, cmd.note)
        return RunView.of(run)


class CancelRunHandler(_Handler):
    async def __call__(self, run_id: str) -> RunView:
        parsed = AgentRunId.parse(run_id)
        async with self._uow() as uow:
            current = await uow.runs.get(parsed)
        if not current.status.is_finished:
            await self._supervisor.append_log(run_id, RunEventKind.STATUS, {"status": "cancelled"})
        run = await self._supervisor.update_run(parsed, lambda r: r.cancel(self._clock.now()))
        self._supervisor.cancel(run_id)
        return RunView.of(run)


class DiscardWorkspaceHandler(_Handler):
    """Remove a finished run's worktree or temp folder (M2-D8). The branch stays."""

    def __init__(self, *, workspaces: WorkspaceManager, **deps: Any) -> None:
        super().__init__(**deps)
        self._workspaces = workspaces

    async def __call__(self, run_id: str) -> RunView:
        holder: list[Workspace] = []
        run = await self._supervisor.update_run(
            AgentRunId.parse(run_id), lambda r: holder.append(r.discard_workspace())
        )
        await self._workspaces.remove(holder[-1])
        return RunView.of(run)


class ResumeRunHandler(_Handler):
    """Try a paused run again (e.g. after the budget was raised)."""

    async def __call__(self, run_id: str) -> RunView:
        async with self._uow() as uow:
            run = await uow.runs.get(AgentRunId.parse(run_id))
        if run.status is not RunStatus.PAUSED:
            raise InvariantViolation(f"only paused runs resume; this one is {run.status}")
        self._supervisor.submit(run_id)
        return RunView.of(run)


@dataclass(frozen=True)
class SendMessage:
    run_id: str
    text: str


class SendMessageHandler(_Handler):
    """A follow-up while the run works ("also update the README")."""

    async def __call__(self, cmd: SendMessage) -> None:
        text = cmd.text.strip()
        if not text:
            raise InvalidValue("the message is empty")
        async with self._uow() as uow:
            run = await uow.runs.get(AgentRunId.parse(cmd.run_id))
        if not run.status.is_active:
            raise InvariantViolation(f"the run is {run.status}: it no longer takes messages")
        await self._supervisor.append_log(
            cmd.run_id, RunEventKind.USER_MESSAGE, {"text": text[:10_000]}
        )
        self._supervisor.deliver(cmd.run_id, text)


# ------------------------------------------------------------------ queries


class ListRunsHandler(_Handler):
    async def __call__(self, statuses: Sequence[RunStatus], page: PageRequest) -> Page[RunView]:
        async with self._uow() as uow:
            runs = await uow.runs.page(statuses, page)
        return Page([RunView.of(r) for r in runs.items], runs.next_cursor)


@dataclass(frozen=True)
class OwnerRuns:
    owner_id: str
    runs: int
    cost_usd: float


class RunCostsHandler(_Handler):
    """``AGENT_RUN_COSTS``: runs and cost per owner (Impact, S3.5.2). Read-only."""

    async def __call__(self, module: str, owner_ids: Sequence[str]) -> list[OwnerRuns]:
        async with self._uow() as uow:
            found = await uow.runs.costs_by_owner(module, owner_ids)
        return [OwnerRuns(owner, n, round(cost, 4)) for owner, (n, cost) in found.items()]


class GetRunHandler(_Handler):
    async def __call__(self, run_id: str) -> RunView:
        async with self._uow() as uow:
            return RunView.of(await uow.runs.get(AgentRunId.parse(run_id)))


class RunLogHandler(_Handler):
    async def __call__(self, run_id: str, after: int = 0, limit: int = 500) -> list[RunEvent]:
        async with self._uow() as uow:
            run = await uow.runs.get(AgentRunId.parse(run_id))
            return await uow.log.after(run.id, after, limit)


@dataclass(frozen=True)
class AgentsSummary:
    """For the status bar and the dashboard's "Waiting for you"."""

    waiting_approvals: int
    active_runs: int
    queued_runs: int
    cost_today_usd: float
    daily_budget_usd: float


class SummaryHandler(_Handler):
    async def __call__(self) -> AgentsSummary:
        start = datetime.combine(self._clock.today(), time.min, tzinfo=self._clock.user_timezone())
        async with self._uow() as uow:
            open_runs = await uow.runs.with_status(
                [RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.WAITING_APPROVAL]
            )
            cost = await uow.runs.cost_between(start, start + timedelta(days=1))
        return AgentsSummary(
            waiting_approvals=sum(len(r.pending_approvals) for r in open_runs),
            active_runs=sum(r.status.is_active for r in open_runs),
            queued_runs=sum(r.status is RunStatus.QUEUED for r in open_runs),
            cost_today_usd=round(cost, 2),
            daily_budget_usd=self._config.daily_budget_usd,
        )


@dataclass(frozen=True)
class ProfileView:
    id: str
    name: str
    description: str
    runtime: str
    workspace: WorkspaceKind
    max_cost_usd: float
    mcp_servers: tuple[str, ...] = field(default_factory=tuple)


class ListProfilesHandler(_Handler):
    async def __call__(self) -> list[ProfileView]:
        return [
            ProfileView(
                id=p.id,
                name=p.name,
                description=p.description,
                runtime=p.runtime.value,
                workspace=p.workspace,
                max_cost_usd=p.limits.max_cost_usd,
                mcp_servers=p.mcp_servers,
            )
            for p in self._profiles.all()
        ]


# ------------------------------------------------------------------ Claude access (M2-D1)


@dataclass(frozen=True)
class ClaudeStatus:
    connected: bool
    #: "keychain" | "environment" | None
    source: str | None
    #: "oauth_token" (Claude Code login) | "api_key" | None
    kind: str | None
    cli_path: str | None
    cli_version: str | None


class ClaudeAccess:
    """Settings → Claude: status, save or remove the token, test the connection."""

    def __init__(
        self, credentials: ClaudeCredentials, cli: ClaudeCliLocator, probe: ClaudeProbe
    ) -> None:
        self._credentials = credentials
        self._cli = cli
        self._probe = probe

    async def status(self) -> ClaudeStatus:
        credential = await asyncio.to_thread(self._credentials.get)
        cli = await asyncio.to_thread(self._cli.locate)
        return ClaudeStatus(
            connected=credential is not None,
            source=credential.source if credential else None,
            kind=credential.kind if credential else None,
            cli_path=cli.path if cli else None,
            cli_version=cli.version if cli else None,
        )

    async def save(self, token: str) -> ClaudeStatus:
        await asyncio.to_thread(self._credentials.save, token)
        return await self.status()

    async def remove(self) -> ClaudeStatus:
        await asyncio.to_thread(self._credentials.clear)
        return await self.status()

    async def test(self) -> ProbeResult:
        credential = await asyncio.to_thread(self._credentials.get)
        if credential is None:
            return ProbeResult(False, "Claude is not connected yet.")
        cli = await asyncio.to_thread(self._cli.locate)
        if cli is None:
            return ProbeResult(False, "Claude Code is not installed on this Mac.")
        return await self._probe.probe(credential, cli)
