"""Agent runs through the agents platform's facades (``agents/api.py``)."""

from collections.abc import Sequence

from work_assistant.modules.tasks.application.ports import FinishedRun, RunContext
from work_assistant.modules.tasks.domain.repos import TaskRepo
from work_assistant.platform.agents.api import (
    AGENT_CANCEL,
    AGENT_DISCARD,
    AGENT_MESSAGE,
    AGENT_RUN,
    AGENT_RUNS,
    RepoRef,
    RunDocument,
    RunStatus,
    SendMessage,
    StartRun,
)
from work_assistant.shared_kernel.application.facades import FacadeNotAvailable, FacadeRegistry
from work_assistant.shared_kernel.domain.errors import InvariantViolation
from work_assistant.shared_kernel.domain.values import WorkItemRef

PLANNER = "planner"
IMPLEMENTER = "implementer"


def _documents(context: RunContext | None) -> tuple[RunDocument, ...]:
    return tuple(
        RunDocument(d.file_name, d.title, d.kind, d.source, d.size, d.unit)
        for d in (context.documents if context else ())
    )


class PlatformAgentRuns:
    """Implements ``AgentRuns``; the facades are resolved on each call."""

    def __init__(
        self,
        facades: FacadeRegistry,
        planner_profile: str = PLANNER,
        implementer_profile: str = IMPLEMENTER,
    ) -> None:
        self._facades = facades
        self._planner = planner_profile
        self._implementer = implementer_profile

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
                context_docs=_documents(context),
            )
        )
        return run.id

    async def start_implementer(
        self,
        *,
        task_id: str,
        title: str,
        instructions: str,
        repo: TaskRepo,
        branch: str,
        start_point: str | None,
        context: RunContext | None = None,
        reuse_of: str | None = None,
        resume: bool = False,
    ) -> str:
        try:
            start = self._facades.get(AGENT_RUNS)
        except FacadeNotAvailable:
            raise InvariantViolation("agents are off, so the implementer can't run") from None
        run = await start(
            StartRun(
                profile=self._implementer,
                title=title[:200],
                instructions=instructions,
                repo_path=repo.path,
                base_branch=repo.base_branch,
                branch=None if reuse_of else branch,
                start_point=None if reuse_of else start_point,
                reuse_workspace_of=reuse_of,
                resume=resume,
                owner=WorkItemRef("tasks", "task", task_id),
                context_folder=context.folder if context else None,
                context_docs=_documents(context),
            )
        )
        return run.id

    async def send_message(self, run_id: str, text: str) -> None:
        await self._facades.get(AGENT_MESSAGE)(SendMessage(run_id, text))

    async def cancel(self, run_id: str) -> None:
        await self._facades.get(AGENT_CANCEL)(run_id)

    async def discard(self, run_id: str) -> bool:
        run = await self._facades.get(AGENT_RUN)(run_id)
        if not run.workspace.path or not run.status.is_finished:
            return False
        await self._facades.get(AGENT_DISCARD)(run_id)
        return True

    async def finished(self, run_id: str) -> FinishedRun:
        run = await self._facades.get(AGENT_RUN)(run_id)
        if not run.status.is_finished:
            return FinishedRun(succeeded=False, finished=False, cost_usd=run.cost_usd)
        if run.status is RunStatus.SUCCEEDED:
            return FinishedRun(
                succeeded=True, output=run.output, cost_usd=run.cost_usd, summary=run.summary
            )
        return FinishedRun(
            succeeded=False,
            reason=run.status_reason or f"the run {run.status.value}",
            cancelled=run.status in (RunStatus.CANCELLED, RunStatus.INTERRUPTED),
            cost_usd=run.cost_usd,
            summary=run.summary,
        )
