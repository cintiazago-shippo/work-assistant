"""``RaterRuns`` over the agents platform's facades (``AGENT_RUNS``, ``AGENT_RUN``,
``AGENT_CANCEL``): the ``complexity-rater`` profile, owned by the delivery (S3.5.3)."""

from work_assistant.modules.impact.application.ports import RaterResult, RaterUnavailable
from work_assistant.platform.agents.api import AGENT_CANCEL, AGENT_RUN, AGENT_RUNS, StartRun
from work_assistant.shared_kernel.application.facades import FacadeNotAvailable, FacadeRegistry
from work_assistant.shared_kernel.domain.errors import DomainError
from work_assistant.shared_kernel.domain.values import WorkItemRef

PROFILE = "complexity-rater"


class FacadeRaterRuns:
    def __init__(self, facades: FacadeRegistry, profile: str = PROFILE) -> None:
        self._facades = facades
        self._profile = profile

    async def start(self, *, delivery_id: str, title: str, instructions: str) -> str:
        try:
            run = await self._facades.get(AGENT_RUNS)(
                StartRun(
                    profile=self._profile,
                    title=title,
                    instructions=instructions,
                    owner=WorkItemRef("impact", "delivery", delivery_id),
                )
            )
        except (FacadeNotAvailable, DomainError) as error:
            raise RaterUnavailable(str(error)) from None
        return run.id

    async def result(self, run_id: str) -> RaterResult:
        run = await self._facades.get(AGENT_RUN)(run_id)
        return RaterResult(
            status=run.status.value,
            output=run.output,
            cost_usd=run.cost_usd,
            reason=run.status_reason,
        )

    async def cancel(self, run_id: str) -> None:
        await self._facades.get(AGENT_CANCEL)(run_id)
