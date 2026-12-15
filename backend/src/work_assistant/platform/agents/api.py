"""Public facade of the agents platform: the only file feature modules may import from it.

Modules start runs for their items (Tasks → implementer, Reviews → pr-reviewer…) through
``AGENT_RUNS`` and react to ``Agents.*`` events.
"""

from typing import Protocol

from work_assistant.platform.agents.application.use_cases import RunView, StartRun
from work_assistant.platform.agents.domain.run import (
    ApprovalRequested,
    RepoRef,
    RunDocument,
    RunFinished,
    RunStatus,
)
from work_assistant.shared_kernel.application.facades import FacadeKey

__all__ = [
    "AGENT_RUN",
    "AGENT_RUNS",
    "AgentRun",
    "AgentRuns",
    "ApprovalRequested",
    "RepoRef",
    "RunDocument",
    "RunFinished",
    "RunStatus",
    "RunView",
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
