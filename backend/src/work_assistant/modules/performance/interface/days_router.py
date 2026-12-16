"""HTTP adapter of the daily review: the day and its summary (F6 PRF-FR-11, S4.1)."""

from datetime import date, datetime

from fastapi import APIRouter, Path
from pydantic import BaseModel, ConfigDict

from work_assistant.modules.performance.application.days import DayView, GetDayHandler
from work_assistant.shared_kernel.domain.values import PeriodKind


class _Model(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PlannedTodoResponse(_Model):
    todo_id: str
    title: str
    priority: str


class TodoItemResponse(_Model):
    id: str
    title: str
    priority: str
    done: bool


class TodosSectionResponse(_Model):
    planned: int
    done_of_planned: int
    added: list[TodoItemResponse]
    added_done: int
    done_total: int
    unfinished: list[TodoItemResponse]


class GoalItemResponse(_Model):
    id: str
    title: str
    period: PeriodKind
    progress: int
    target: int
    achieved: bool


class GoalsSectionResponse(_Model):
    day: list[GoalItemResponse]
    achieved_longer: list[str]


class TaskEntryResponse(_Model):
    kind: str
    summary: str
    url: str | None
    at: datetime


class TaskGroupResponse(_Model):
    task_id: str
    entries: list[TaskEntryResponse]


class FailedRunResponse(_Model):
    run_id: str
    summary: str
    reason: str | None


class AgentsSectionResponse(_Model):
    runs: int
    cost_usd: float
    failed: list[FailedRunResponse]


class PullRequestRowResponse(_Model):
    repo: str
    number: int
    title: str
    url: str
    at: datetime


class ReviewRowResponse(_Model):
    repo: str
    number: int
    title: str
    url: str
    author: str
    states: list[str]
    at: datetime


class GitHubSectionResponse(_Model):
    status: str
    reason: str | None
    checked_at: datetime | None
    merged: list[PullRequestRowResponse]
    opened: list[PullRequestRowResponse]
    reviews: list[ReviewRowResponse]


class DayStatsResponse(_Model):
    todos_done_of_planned: int
    todos_planned: int
    todos_added: int
    goals_hit: int
    goals_total: int
    prs_merged: int | None
    prs_opened: int | None
    reviews: int | None
    agent_runs: int
    agent_cost_usd: float
    agent_failed: int


class DaySummaryResponse(_Model):
    stats: DayStatsResponse
    todos: TodosSectionResponse
    goals: GoalsSectionResponse
    tasks: list[TaskGroupResponse]
    agents: AgentsSectionResponse
    github: GitHubSectionResponse


class DayResponse(_Model):
    date: date
    start: datetime
    end: datetime
    status: str
    planned_at: datetime | None
    planned: list[PlannedTodoResponse]
    summary: DaySummaryResponse

    @staticmethod
    def of(view: DayView) -> "DayResponse":
        return DayResponse.model_validate(view)


def build_days_router(*, get_day: GetDayHandler) -> APIRouter:
    router = APIRouter()

    @router.post(
        "/days/today:refresh-github", response_model=DayResponse, operation_id="refreshDayGitHub"
    )
    async def refresh_github() -> DayResponse:
        """Read today's GitHub activity again instead of the 10-minute cache."""
        return DayResponse.of(await get_day("today", fresh_github=True))

    @router.get("/days/{day}", response_model=DayResponse, operation_id="getDay")
    async def get_item(
        day: str = Path(description="`YYYY-MM-DD` or `today` (the work day running now)"),
    ) -> DayResponse:
        """A work day (04:00 to 04:00 by default) and its summary: todos planned, done and
        added, goals, tasks, agent runs and GitHub, each with links."""
        return DayResponse.of(await get_day(day))

    return router
