"""Agent runs through the agents platform's facades (``agents/api.py``)."""

from collections.abc import Sequence

from work_assistant.modules.tasks.application.ports import FinishedRun, RunContext
from work_assistant.modules.tasks.domain.repos import TaskRepo
from work_assistant.platform.agents.api import (
    AGENT_RUN,
    AGENT_RUNS,
    RepoRef,
    RunDocument,
    RunStatus,
    StartRun,
)
from work_assistant.shared_kernel.application.facades import FacadeNotAvailable, FacadeRegistry
from work_assistant.shared_kernel.domain.errors import InvariantViolation
from work_assistant.shared_kernel.domain.values import WorkItemRef

PLANNER = "planner"


class PlatformAgentRuns:
    """Implements ``AgentRuns``; the facades are resolved on each call."""

    def __init__(self, facades: FacadeRegistry, planner_profile: str = PLANNER) -> None:
        self._facades = facades
        self._planner = planner_profile

    async def start_planner(
        self,
        *,
        task_id: str,
        title: str,
        instructions: str,
        repos: Sequence[TaskRepo],
        context: RunContext | None = None,
    ) -> str:
        try:
            start = self._facades.get(AGENT_RUNS)
        except FacadeNotAvailable:
            raise InvariantViolation("agents are off, so the planner can't run") from None
        first, *rest = repos
        run = await start(
            StartRun(
                profile=self._planner,
                title=f"Plan: {title}"[:200],
                instructions=instructions,
                repo_path=first.path,
                base_branch=first.base_branch,
                extra_repos=tuple(RepoRef(r.path, r.base_branch) for r in rest),
                owner=WorkItemRef("tasks", "task", task_id),
                context_folder=context.folder if context else None,
                context_docs=tuple(
                    RunDocument(d.file_name, d.title, d.kind, d.source, d.size, d.unit)
                    for d in (context.documents if context else ())
                ),
            )
        )
        return run.id

    async def finished(self, run_id: str) -> FinishedRun:
        run = await self._facades.get(AGENT_RUN)(run_id)
        if run.status is RunStatus.SUCCEEDED:
            return FinishedRun(succeeded=True, output=run.output)
        return FinishedRun(
            succeeded=False, reason=run.status_reason or f"the run {run.status.value}"
        )
