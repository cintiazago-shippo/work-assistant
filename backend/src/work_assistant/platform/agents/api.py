"""Public facade of the agents platform: the only file feature modules may import from it.

Modules start runs for their items (Tasks → implementer, Reviews → pr-reviewer…) through
``AGENT_RUNS`` and react to ``Agents.*`` events.
"""

from collections.abc import Sequence
from typing import Protocol

from work_assistant.platform.agents.application.use_cases import (
    OwnerRuns,
    RunView,
    SendMessage,
    StartRun,
)
from work_assistant.platform.agents.domain.run import (
    ApprovalRequested,
    RepoRef,
    RunDocument,
    RunFinished,
    RunStatus,
    RunStatusChanged,
)
from work_assistant.shared_kernel.application.facades import FacadeKey

__all__ = [
    "AGENT_CANCEL",
    "AGENT_DISCARD",
    "AGENT_MESSAGE",
    "AGENT_RUN",
    "AGENT_RUNS",
    "AGENT_RUN_COSTS",
    "AgentCancel",
    "AgentDiscard",
    "AgentMessage",
    "AgentRun",
    "AgentRunCosts",
    "AgentRuns",
    "ApprovalRequested",
    "OwnerRuns",
    "RepoRef",
    "RunDocument",
    "RunFinished",
    "RunStatus",
    "RunStatusChanged",
    "RunView",
    "SendMessage",
    "StartRun",
]


class AgentRuns(Protocol):
    async def __call__(self, cmd: StartRun) -> RunView:
        """Queue a run of a profile (e.g. for a task); it starts when a slot is free."""
        ...


AGENT_RUNS = FacadeKey[AgentRuns]("agents.start_run")


class AgentRun(Protocol):
    async def __call__(self, run_id: str) -> RunView:
        """A run as it is now: status, reason, cost, summary and structured ``output``."""
        ...


AGENT_RUN = FacadeKey[AgentRun]("agents.get_run")


class AgentMessage(Protocol):
    async def __call__(self, cmd: SendMessage) -> None:
        """A follow-up for a working run (it must be running or waiting for approval)."""
        ...


AGENT_MESSAGE = FacadeKey[AgentMessage]("agents.send_message")


class AgentCancel(Protocol):
    async def __call__(self, run_id: str) -> RunView:
        """Cancel a run (nothing happens if it already finished)."""
        ...


AGENT_CANCEL = FacadeKey[AgentCancel]("agents.cancel_run")


class AgentDiscard(Protocol):
    async def __call__(self, run_id: str) -> RunView:
        """Remove a finished run's worktree or temp folder; its branch stays (M2-D8)."""
        ...


AGENT_DISCARD = FacadeKey[AgentDiscard]("agents.discard_workspace")


class AgentRunCosts(Protocol):
    async def __call__(self, module: str, owner_ids: Sequence[str]) -> list[OwnerRuns]:
        """Runs and their cost per owner id of ``module`` (S3.5.2). Read-only."""
        ...


AGENT_RUN_COSTS = FacadeKey[AgentRunCosts]("agents.run_costs")
