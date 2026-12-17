"""Ports of the agents platform (specs/04 §1, ADR-0002)."""

from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from work_assistant.platform.agents.domain.policy import PolicyDecision
from work_assistant.platform.agents.domain.profile import AgentProfile, Runtime
from work_assistant.platform.agents.domain.run import AgentRun, AgentRunId, RunStatus, Workspace
from work_assistant.shared_kernel.application.pagination import Page, PageRequest
from work_assistant.shared_kernel.application.ports import JsonValue, UnitOfWork

# ----------------------------------------------------------------------------- persistence


@dataclass(frozen=True, slots=True)
class RunEvent:
    """One line of a run's log (append-only, numbered per run from 1)."""

    run_id: str
    seq: int
    kind: str
    payload: Mapping[str, JsonValue]
    at: datetime


class RunRepository(Protocol):
    async def add(self, run: AgentRun) -> None: ...

    async def costs_by_owner(
        self, module: str, owner_ids: Sequence[str]
    ) -> dict[str, tuple[int, float]]:
        """Per owner id of ``module``: (number of runs, total cost in USD) (S3.5.2)."""
        ...

    async def get(self, run_id: AgentRunId) -> AgentRun:
        """Raises ``NotFound``."""
        ...

    async def save(self, run: AgentRun, *, expected_version: int | None = None) -> None: ...

    async def page(self, statuses: Sequence[RunStatus], page: PageRequest) -> Page[AgentRun]:
        """Newest first; all statuses when ``statuses`` is empty."""
        ...

    async def with_status(self, statuses: Sequence[RunStatus]) -> list[AgentRun]:
        """Oldest first."""
        ...

    async def cost_between(self, start: datetime, end: datetime) -> float:
        """Estimated cost of runs started in ``[start, end)``."""
        ...


class RunLog(Protocol):
    async def append(
        self, run_id: AgentRunId, kind: str, payload: Mapping[str, JsonValue], at: datetime
    ) -> RunEvent: ...

    async def after(self, run_id: AgentRunId, seq: int, limit: int) -> list[RunEvent]: ...


class AgentsUnitOfWork(UnitOfWork, Protocol):
    @property
    def runs(self) -> RunRepository: ...

    @property
    def log(self) -> RunLog: ...


class ProfileCatalog(Protocol):
    def all(self) -> list[AgentProfile]: ...

    def get(self, profile_id: str) -> AgentProfile:
        """Raises ``NotFound``."""
        ...

    def render(self, profile: AgentProfile, variables: Mapping[str, object]) -> str:
        """The profile's prompt template with ``variables``."""
        ...


class WorkspaceManager(Protocol):
    async def prepare(self, run: AgentRun) -> Workspace:
        """Create the run's workspace (worktree, temp dir) and return it with its path."""
        ...

    async def remove(self, workspace: Workspace) -> None:
        """Delete the worktree (the branch stays) or temp folder. Missing ones are fine."""
        ...

    async def adopt_context(self, folder: str, run_id: str) -> str:
        """Move a context folder an owner prepared (under the app's folder) to the run's
        ``runs/<run-id>/context``. Returns the new path (S3.4b)."""
        ...

    def context_path(self, run_id: str) -> str | None:
        """The run's context folder, if it exists."""
        ...

    async def remove_context(self, run_id: str) -> None: ...


# ----------------------------------------------------------------------------- MCP servers


@dataclass(frozen=True, slots=True)
class McpServerSpec:
    """A connected MCP server for one run, with its secret values (never logged)."""

    name: str
    transport: str  # stdio | http | sse
    command: str | None = None
    args: tuple[str, ...] = ()
    cwd: str | None = None
    url: str | None = None
    env: Mapping[str, str] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RunMcpServers:
    servers: tuple[McpServerSpec, ...] = ()
    #: ``mcp__<server>__<tool>`` that the server marks read-only: allowed without asking.
    read_only_tools: frozenset[str] = frozenset()
    #: ``(name, why)`` for requested servers that can't be used now.
    skipped: tuple[tuple[str, str], ...] = ()
    #: Tools of read-only servers that don't read: denied (M2-D17).
    blocked_tools: frozenset[str] = frozenset()


class McpServerResolver(Protocol):
    async def resolve(self, names: Sequence[str], run_id: str) -> RunMcpServers:
        """Servers that sign in are given as proxy URLs valid until ``release``."""
        ...

    async def release(self, run_id: str) -> None: ...


# ----------------------------------------------------------------------------- runtime


class RunFailure(Exception):
    """The runtime could not finish the run; the message says why."""


class RunSession(Protocol):
    """What a runtime gets from the platform while it executes one run."""

    @property
    def run_id(self) -> str: ...

    @property
    def profile(self) -> AgentProfile: ...

    @property
    def prompt(self) -> str: ...

    @property
    def workspace(self) -> Workspace: ...

    @property
    def mcp_servers(self) -> Sequence[McpServerSpec]:
        """The run's connected MCP servers (M2-D13)."""
        ...

    @property
    def context_dir(self) -> str | None:
        """The run's context documents folder (S3.4b), readable besides the workspace."""
        ...

    @property
    def resume_session(self) -> str | None:
        """The runtime session this run continues (M3-D25); its prompt is then only the
        follow-up message."""
        ...

    async def log(self, kind: str, payload: Mapping[str, JsonValue]) -> None:
        """Add a line to the run's log (shown live)."""
        ...

    async def authorize(
        self, tool: str, tool_input: Mapping[str, object]
    ) -> tuple[bool, str | None]:
        """Apply the approval policy; asks me and waits when needed. ``(allowed, note)``."""
        ...

    async def progress(self, *, cost_usd: float, turns: int, session_id: str | None) -> None:
        """Running totals. Raises ``RunFailure`` when the run's budget is used up."""
        ...

    def messages(self) -> AsyncIterator[str]:
        """Follow-up messages I send while the run works."""
        ...

    def decide(self, tool: str, tool_input: Mapping[str, object]) -> PolicyDecision:
        """The policy verdict without asking (for runtimes that pre-filter)."""
        ...


@dataclass(frozen=True, slots=True)
class RunResult:
    summary: str | None = None
    #: The structured output, when the profile has an ``output_schema`` (M3-D6).
    output: dict[str, object] | None = None


class AgentRunner(Protocol):
    """A runtime adapter (Claude Agent SDK, scripted…). Raises ``RunFailure``."""

    @property
    def runtime(self) -> Runtime: ...

    async def run(self, session: RunSession) -> RunResult: ...


@dataclass(frozen=True, slots=True)
class AgentsConfig:
    max_parallel: int = 3
    #: Estimated USD per day across runs (M2-D4).
    daily_budget_usd: float = 80.0


# ----------------------------------------------------------------------------- Claude access


@dataclass(frozen=True, slots=True)
class ClaudeCredential:
    """How agents reach Claude (M2-D1): a Claude Code login token or an API key."""

    kind: str  # "oauth_token" (claude setup-token) | "api_key"
    value: str
    #: "keychain" (saved in Settings) | "environment" (CLAUDE_CODE_OAUTH_TOKEN, ANTHROPIC_API_KEY)
    source: str


class ClaudeCredentials(Protocol):
    def get(self) -> ClaudeCredential | None: ...

    def save(self, token: str) -> ClaudeCredential:
        """Store a token in the Keychain. Raises ``InvalidValue`` for something that is not one."""
        ...

    def clear(self) -> None: ...


@dataclass(frozen=True, slots=True)
class ClaudeCli:
    path: str
    version: str | None


class ClaudeCliLocator(Protocol):
    def locate(self) -> ClaudeCli | None:
        """The Claude Code CLI the agents run (installed on this Mac), if any."""
        ...


@dataclass(frozen=True, slots=True)
class ProbeResult:
    ok: bool
    message: str
    model: str | None = None


class ClaudeProbe(Protocol):
    async def probe(self, credential: ClaudeCredential, cli: ClaudeCli) -> ProbeResult:
        """A tiny request to check that the credential works."""
        ...
