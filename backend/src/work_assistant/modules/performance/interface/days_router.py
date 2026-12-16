"""HTTP adapter of the daily review: the day and its summary (F6 PRF-FR-11, S4.1)."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Header, Path, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator

from work_assistant.modules.performance.application.coach import (
    AcceptSuggestionHandler,
    DismissSuggestionHandler,
    RunCoachHandler,
)
from work_assistant.modules.performance.application.day_review import (
    ChooseTodoHandler,
    CloseDayHandler,
    EditDay,
    EditDayHandler,
    GetDayHandler,
    ListDaysHandler,
    ReopenDayHandler,
)
from work_assistant.modules.performance.application.days import DayView, HistoryMonth
from work_assistant.modules.performance.domain.day import (
    MAX_REFLECTION,
    MAX_TOP,
    MAX_TOP_TITLE,
    ChoiceKind,
    TodoChoice,
    TopItem,
)
from work_assistant.shared_kernel.domain.values import PeriodKind

Day = date  # for fields next to one named ``date``
IfMatch = Annotated[int | None, Header(description="Version the change is based on")]
DayPath = Annotated[str, Path(description="`YYYY-MM-DD` or `today` (the work day running now)")]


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


class TopItemModel(_Model):
    title: str = Field(min_length=1, max_length=MAX_TOP_TITLE)
    todo_id: str | None = None


class ChoiceModel(_Model):
    kind: ChoiceKind
    due: date | None = Field(default=None, description="Only for reschedule")


class AppliedResponse(_Model):
    moved_tomorrow: int
    rescheduled: int
    dropped: int
    skipped: int
    top3_created: int


class AfterCloseResponse(_Model):
    todos_done: list[TodoItemResponse]
    merged: list[PullRequestRowResponse]
    reviews: list[ReviewRowResponse]
    runs: int
    count: int


class FactResponse(_Model):
    id: str
    kind: str
    text: str
    chips: list[str]


class SuggestionActionResponse(_Model):
    kind: str  # todo | goal
    title: str
    priority: str
    period: PeriodKind
    target: int | None


class SuggestionResponse(_Model):
    id: str
    title: str
    why: str
    fact_ids: list[str]
    action: SuggestionActionResponse
    state: str  # open | added | dismissed
    made: str | None


class CoachResponse(_Model):
    status: str  # idle | running | done
    source: str | None  # ai | rules
    runs: int
    cost_usd: float
    note: str | None


class DayResponse(_Model):
    date: date
    start: datetime
    end: datetime
    status: str
    planned_at: datetime | None
    planned: list[PlannedTodoResponse]
    summary: DaySummaryResponse
    version: int
    went_well: str
    blockers: str
    energy: int | None
    top3: list[TopItemModel]
    choices: dict[str, ChoiceModel]
    tomorrow: Day | None
    closed_at: datetime | None
    reopened_at: datetime | None
    can_reopen: bool
    applied: AppliedResponse | None
    after_close: AfterCloseResponse | None
    facts: list[FactResponse]
    suggestions: list[SuggestionResponse]
    coach: CoachResponse
    coach_runs_left: int

    @staticmethod
    def of(view: DayView) -> "DayResponse":
        return DayResponse.model_validate(view)


class EditDayRequest(BaseModel):
    """Only the fields present change; ``energy: null`` clears it."""

    went_well: str | None = Field(default=None, max_length=MAX_REFLECTION)
    blockers: str | None = Field(default=None, max_length=MAX_REFLECTION)
    energy: int | None = Field(default=None, ge=1, le=5)
    top3: list[TopItemModel] | None = Field(default=None, max_length=MAX_TOP)


class ChoiceRequest(BaseModel):
    kind: ChoiceKind
    due: date | None = None

    @model_validator(mode="after")
    def due_with_reschedule(self) -> "ChoiceRequest":
        if (self.kind is ChoiceKind.RESCHEDULE) != (self.due is not None):
            raise ValueError("send due with reschedule, and only with reschedule")
        return self


class HistoryRowResponse(_Model):
    date: date
    status: str
    todos_done_of_planned: int
    todos_planned: int
    todos_added: int
    prs_merged: int | None
    reviews: int | None
    energy: int | None
    went_well: str
    after_close: int
    suggestions_added: int
    suggestions_shown: int


class HistoryResponse(_Model):
    month: date
    rows: list[HistoryRowResponse]
    days_closed: int
    days_skipped: int
    planned_done_pct: int | None
    energy_avg: float | None

    @staticmethod
    def of(month: HistoryMonth) -> "HistoryResponse":
        return HistoryResponse.model_validate(month)


def build_days_router(
    *,
    get_day: GetDayHandler,
    edit_day: EditDayHandler,
    choose_todo: ChooseTodoHandler,
    close_day: CloseDayHandler,
    reopen_day: ReopenDayHandler,
    list_days: ListDaysHandler,
    run_coach: RunCoachHandler,
    accept_suggestion: AcceptSuggestionHandler,
    dismiss_suggestion: DismissSuggestionHandler,
) -> APIRouter:
    router = APIRouter()

    @router.get("/days", response_model=HistoryResponse, operation_id="listDays")
    async def list_items(
        month: str = Query(pattern=r"^\d{4}-\d{2}$", description="`YYYY-MM`"),
    ) -> HistoryResponse:
        """History (PRF-FR-15): one row per recorded day of the month, latest first, and
        the month's totals."""
        return HistoryResponse.of(await list_days(month))

    @router.post(
        "/days/today:refresh-github", response_model=DayResponse, operation_id="refreshDayGitHub"
    )
    async def refresh_github() -> DayResponse:
        """Read today's GitHub activity again instead of the 10-minute cache."""
        return DayResponse.of(await get_day("today", fresh_github=True))

    @router.get("/days/{day}", response_model=DayResponse, operation_id="getDay")
    async def get_item(day: DayPath) -> DayResponse:
        """A work day (04:00 to 04:00 by default) and its summary: live while open, the
        closing snapshot once closed, plus what happened after closing (M4-D10)."""
        return DayResponse.of(await get_day(day))

    @router.patch("/days/{day}", response_model=DayResponse, operation_id="editDay")
    async def edit_item(
        day: DayPath, body: EditDayRequest, if_match: IfMatch = None
    ) -> DayResponse:
        """Reflections, energy and tomorrow's top 3, saved as I type (M4-D9). Open days only."""
        fields = body.model_fields_set
        return DayResponse.of(
            await edit_day(
                EditDay(
                    date=day,
                    went_well=body.went_well,
                    blockers=body.blockers,
                    energy=body.energy,
                    clear_energy="energy" in fields and body.energy is None,
                    top3=(
                        [TopItem(t.title, t.todo_id) for t in body.top3]
                        if body.top3 is not None
                        else None
                    ),
                    expected_version=if_match,
                )
            )
        )

    @router.put(
        "/days/{day}/todos/{todo_id}/choice", response_model=DayResponse, operation_id="chooseTodo"
    )
    async def choose(day: DayPath, todo_id: str, body: ChoiceRequest) -> DayResponse:
        """What happens to an unfinished todo when the day closes (M4-D3)."""
        return DayResponse.of(await choose_todo(day, todo_id, TodoChoice(body.kind, body.due)))

    @router.post("/days/{day}:close", response_model=DayResponse, operation_id="closeDay")
    async def close(day: DayPath) -> DayResponse:
        """Apply the todo choices, create typed top-3 todos, keep the summary (P5)."""
        return DayResponse.of(await close_day(day))

    @router.post("/days/{day}:reopen", response_model=DayResponse, operation_id="reopenDay")
    async def reopen(day: DayPath) -> DayResponse:
        """Closed → open, until the next day is closed (P5)."""
        return DayResponse.of(await reopen_day(day))

    @router.post("/days/{day}/coach:run", response_model=DayResponse, operation_id="runDayCoach")
    async def coach(day: DayPath) -> DayResponse:
        """*Regenerate*: new suggestions from the day coach (3 runs and $0.20 a day, then rules)."""
        await run_coach(day)
        return DayResponse.of(await get_day(day))

    @router.post(
        "/days/{day}/suggestions/{suggestion_id}:add",
        response_model=DayResponse,
        operation_id="addSuggestion",
    )
    async def add(day: DayPath, suggestion_id: str) -> DayResponse:
        """Turn a suggestion into tomorrow's todo or a goal (PRF-FR-14)."""
        await accept_suggestion(day, suggestion_id)
        return DayResponse.of(await get_day(day))

    @router.post(
        "/days/{day}/suggestions/{suggestion_id}:dismiss",
        response_model=DayResponse,
        operation_id="dismissSuggestion",
    )
    async def dismiss(day: DayPath, suggestion_id: str) -> DayResponse:
        await dismiss_suggestion(day, suggestion_id)
        return DayResponse.of(await get_day(day))

    return router
