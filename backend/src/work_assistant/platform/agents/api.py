"""Public facade of the agents platform: the only file feature modules may import from it.

Modules start runs for their items (Tasks → implementer, Reviews → pr-reviewer…) through
``AGENT_RUNS`` and react to ``Agents.*`` events.
"""

from typing import Protocol

from work_assistant.platform.agents.application.use_cases import RunView, StartRun
from work_assistant.platform.agents.domain.run import (
    ApprovalRequested,
    RunFinished,
    RunStatus,
)
from work_assistant.shared_kernel.application.facades import FacadeKey

__all__ = [
    "AGENT_RUNS",
    "AgentRuns",
    "ApprovalRequested",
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
