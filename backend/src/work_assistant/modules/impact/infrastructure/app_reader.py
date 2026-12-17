"""``AppReader`` over the Tasks and Agents facades (S3.5.2). Read-only."""

from datetime import datetime

from work_assistant.modules.impact.application.ports import AppTask
from work_assistant.modules.tasks.api import TASKS_DONE
from work_assistant.platform.agents.api import AGENT_RUN_COSTS
from work_assistant.shared_kernel.application.facades import FacadeRegistry


class FacadeAppReader:
    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades

    async def tasks_done(self, start: datetime, end: datetime) -> list[AppTask]:
        done = await self._facades.get(TASKS_DONE)(start, end)
        costs = {
            c.owner_id: c
            for c in await self._facades.get(AGENT_RUN_COSTS)("tasks", [t.id for t in done])
        }
        return [
            AppTask(
                id=t.id,
                title=t.title,
                done_at=t.done_at,
                jira_key=t.jira_key,
                prs=t.prs,
                agent_runs=costs[t.id].runs if t.id in costs else 0,
                agent_cost_usd=costs[t.id].cost_usd if t.id in costs else 0.0,
            )
            for t in done
        ]
