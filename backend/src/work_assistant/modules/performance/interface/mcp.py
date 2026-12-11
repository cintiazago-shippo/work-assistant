"""Goals over the app's MCP server (M2-D18): ``goals_list``."""

from collections.abc import Sequence
from datetime import date

from pydantic import BaseModel, Field

from work_assistant.modules.performance.application.use_cases import GoalView, ListGoalsHandler
from work_assistant.shared_kernel.application.mcp_tools import McpTool


class GoalOut(BaseModel):
    id: str
    title: str
    period: str
    period_start: date
    period_end: date
    kind: str
    progress: int
    target: int
    achieved: bool

    @staticmethod
    def of(view: GoalView) -> "GoalOut":
        return GoalOut(
            id=view.id,
            title=view.title,
            period=view.period.kind.value,
            period_start=view.period.start,
            period_end=view.period.end,
            kind=view.kind.value,
            progress=view.progress,
            target=view.target,
            achieved=view.achieved,
        )


class ListInput(BaseModel):
    day: date | None = Field(
        default=None, description="Goals of the day, week and month containing it (default today)."
    )


class GoalsOut(BaseModel):
    goals: list[GoalOut]


def goal_tools(*, list_goals: ListGoalsHandler) -> Sequence[McpTool]:
    async def list_active(params: ListInput) -> GoalsOut:
        overview = await list_goals(params.day)
        return GoalsOut(goals=[GoalOut.of(g) for g in overview.goals])

    return [
        McpTool(
            name="goals_list",
            title="List goals",
            description=(
                "The user's active goals for the current day, week and month, with progress."
            ),
            input_model=ListInput,
            handler=list_active,
            read_only=True,
        )
    ]
