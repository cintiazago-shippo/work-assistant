"""HTTP adapter of the performance module: goals (F6 PRF-FR-01..03)."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Header, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator

from work_assistant.modules.performance.application.use_cases import (
    ArchiveGoalHandler,
    CreateGoal,
    CreateGoalHandler,
    EditGoal,
    EditGoalHandler,
    GetGoalHandler,
    GoalsOverview,
    GoalView,
    ListGoalsHandler,
    RestoreGoalHandler,
    UpdateProgress,
    UpdateProgressHandler,
)
from work_assistant.modules.performance.domain.goal import (
    MAX_TARGET,
    MAX_TITLE,
    GoalKind,
    GoalStatus,
)
from work_assistant.shared_kernel.domain.values import Period, PeriodKind

IfMatch = Annotated[int | None, Header(description="Version the change is based on")]


class PeriodResponse(BaseModel):
    kind: PeriodKind
    start: date
    end: date

    @staticmethod
    def of(period: Period) -> "PeriodResponse":
        return PeriodResponse(kind=period.kind, start=period.start, end=period.end)


class GoalResponse(BaseModel):
    id: str
    title: str
    period: PeriodResponse
    kind: GoalKind
    target: int
    progress: int
    achieved: bool
    parent_id: str | None
    status: GoalStatus
    created_at: datetime
    version: int

    @staticmethod
    def of(view: GoalView) -> "GoalResponse":
        return GoalResponse(**{**view.__dict__, "period": PeriodResponse.of(view.period)})


class GoalsOverviewResponse(BaseModel):
    day: PeriodResponse
    week: PeriodResponse
    month: PeriodResponse
    goals: list[GoalResponse]

    @staticmethod
    def of(overview: GoalsOverview) -> "GoalsOverviewResponse":
        return GoalsOverviewResponse(
            day=PeriodResponse.of(overview.day),
            week=PeriodResponse.of(overview.week),
            month=PeriodResponse.of(overview.month),
            goals=[GoalResponse.of(g) for g in overview.goals],
        )


class CreateGoalRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    title: str = Field(min_length=1, max_length=MAX_TITLE)
    period: PeriodKind
    kind: GoalKind
    target: int | None = Field(default=None, ge=1, le=MAX_TARGET, description="Not for checkbox")
    day: date | None = Field(
        default=None, alias="date", description="Any day of the period; default today"
    )
    parent_id: str | None = None


class EditGoalRequest(BaseModel):
    """Only the fields present change. ``parent_id: null`` removes the roll-up."""

    title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE)
    target: int | None = Field(default=None, ge=1, le=MAX_TARGET)
    parent_id: str | None = None


class ProgressRequest(BaseModel):
    """``done`` for checkbox goals, ``progress`` for counter goals."""

    done: bool | None = None
    progress: int | None = Field(default=None, ge=0, le=MAX_TARGET)

    @model_validator(mode="after")
    def one_of(self) -> "ProgressRequest":
        if (self.done is None) == (self.progress is None):
            raise ValueError("send either done or progress")
        return self


def build_router(
    *,
    create: CreateGoalHandler,
    edit: EditGoalHandler,
    update_progress: UpdateProgressHandler,
    archive: ArchiveGoalHandler,
    restore: RestoreGoalHandler,
    list_goals: ListGoalsHandler,
    get: GetGoalHandler,
) -> APIRouter:
    router = APIRouter()

    @router.get("/goals", response_model=GoalsOverviewResponse, operation_id="listGoals")
    async def list_items(
        day: Annotated[date | None, Query(alias="date", description="Default today")] = None,
    ) -> GoalsOverviewResponse:
        """Active goals of the day, week (Monday start) and month containing `date`."""
        return GoalsOverviewResponse.of(await list_goals(day))

    @router.post(
        "/goals",
        status_code=status.HTTP_201_CREATED,
        response_model=GoalResponse,
        operation_id="createGoal",
    )
    async def create_item(body: CreateGoalRequest) -> GoalResponse:
        view = await create(
            CreateGoal(
                title=body.title,
                period=body.period,
                kind=body.kind,
                target=body.target,
                day=body.day,
                parent_id=body.parent_id,
            )
        )
        return GoalResponse.of(view)

    @router.get("/goals/{goal_id}", response_model=GoalResponse, operation_id="getGoal")
    async def get_item(goal_id: str) -> GoalResponse:
        return GoalResponse.of(await get(goal_id))

    @router.patch("/goals/{goal_id}", response_model=GoalResponse, operation_id="editGoal")
    async def edit_item(
        goal_id: str, body: EditGoalRequest, if_match: IfMatch = None
    ) -> GoalResponse:
        view = await edit(
            EditGoal(
                goal_id=goal_id,
                title=body.title,
                target=body.target,
                parent_id=body.parent_id,
                clear_parent="parent_id" in body.model_fields_set and body.parent_id is None,
                expected_version=if_match,
            )
        )
        return GoalResponse.of(view)

    @router.post(
        "/goals/{goal_id}:progress", response_model=GoalResponse, operation_id="updateGoalProgress"
    )
    async def progress_item(
        goal_id: str, body: ProgressRequest, if_match: IfMatch = None
    ) -> GoalResponse:
        """Tick a checkbox goal or type a counter goal's progress."""
        view = await update_progress(
            UpdateProgress(
                goal_id, done=body.done, progress=body.progress, expected_version=if_match
            )
        )
        return GoalResponse.of(view)

    @router.delete(
        "/goals/{goal_id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="archiveGoal"
    )
    async def archive_item(goal_id: str) -> Response:
        await archive(goal_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post(
        "/goals/{goal_id}:restore", response_model=GoalResponse, operation_id="restoreGoal"
    )
    async def restore_item(goal_id: str) -> GoalResponse:
        """Undo archiving (S2.9); an active goal is returned unchanged."""
        return GoalResponse.of(await restore(goal_id))

    return router
