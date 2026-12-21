"""Agent profiles (specs/04 §3): declarative descriptions of what an agent is for and what
it may use. Loaded from YAML; the prompt is a template rendered by the application."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from work_assistant.shared_kernel.domain.errors import InvalidValue

_PROFILE_ID = re.compile(r"^[a-z][a-z0-9-]{1,40}$")


class Runtime(StrEnum):
    #: Claude Agent SDK (S2.2).
    CLAUDE = "claude"
    #: Replays a script: no AI. For demos, the UI and end-to-end tests.
    SCRIPTED = "scripted"


class WorkspaceKind(StrEnum):
    GIT_WORKTREE = "git_worktree"
    #: A detached worktree of each repo at its base branch, to read only (M3-D16): no
    #: branch, nothing to push; removed when the run ends.
    GIT_WORKTREE_READONLY = "git_worktree_readonly"
    TEMP_DIR = "temp_dir"
    NONE = "none"


@dataclass(frozen=True, slots=True)
class RunLimits:
    max_turns: int = 80
    #: Estimated cost (USD) after which the run is stopped (M2-D4).
    max_cost_usd: float = 5.0
    timeout_min: int = 60

    def __post_init__(self) -> None:
        if not (1 <= self.max_turns <= 500 and 0 < self.max_cost_usd <= 100):
            raise InvalidValue("limits: max_turns 1-500, max_cost_usd up to 100")
        if not 1 <= self.timeout_min <= 24 * 60:
            raise InvalidValue("limits: timeout_min 1-1440")


@dataclass(frozen=True)
class AgentProfile:
    id: str
    name: str
    description: str
    runtime: Runtime
    #: Jinja2 template; receives ``instructions``, ``title`` and ``workspace``.
    prompt: str
    workspace: WorkspaceKind = WorkspaceKind.NONE
    allowed_tools: tuple[str, ...] = ()
    #: Extra shell commands (prefixes) allowed without asking, e.g. "pytest", "make check".
    shell_allowlist: tuple[str, ...] = ()
    mcp_servers: tuple[str, ...] = ()
    limits: RunLimits = field(default_factory=RunLimits)
    model: str | None = None
    #: Scripted runtime only: the steps to replay.
    script: tuple[Mapping[str, object], ...] = ()
    #: JSON Schema of what the run must return (structured output, M3-D6); ``None``: text.
    output_schema: Mapping[str, object] | None = None
    #: Only reads: anything the policy wouldn't allow alone is denied, never asked
    #: (planner, M3-D7). Edits, writes and non-read shell commands are refused.
    read_only: bool = False
    #: Read-only profiles: a run without a repository gets no workspace instead of being
    #: refused (pr-reviewer reviews the diff alone when the repo isn't cloned, S5.3).
    repo_optional: bool = False

    def __post_init__(self) -> None:
        if not _PROFILE_ID.match(self.id):
            raise InvalidValue(f"profile id {self.id!r}: lowercase letters, digits and '-'")
        if not self.name.strip() or not self.prompt.strip():
            raise InvalidValue(f"profile {self.id!r} needs a name and a prompt")
        if self.runtime is Runtime.SCRIPTED and not self.script:
            raise InvalidValue(f"scripted profile {self.id!r} needs a script")
        if self.repo_optional and self.workspace is not WorkspaceKind.GIT_WORKTREE_READONLY:
            raise InvalidValue(f"profile {self.id!r}: repo_optional is for read-only worktrees")
        if self.output_schema is not None and self.output_schema.get("type") != "object":
            raise InvalidValue(f"profile {self.id!r}: output_schema must be an object schema")


def tuple_of_str(value: object, what: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, Sequence) or isinstance(value, str):
        raise InvalidValue(f"{what} must be a list")
    return tuple(str(v) for v in value)
