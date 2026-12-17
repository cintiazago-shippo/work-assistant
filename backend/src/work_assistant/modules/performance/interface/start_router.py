"""HTTP adapter of the start of the day (F1 DSH-FR-07, S4.4)."""

from datetime import date, datetime, time

from fastapi import APIRouter, Path, status
from pydantic import BaseModel, ConfigDict, Field

from work_assistant.modules.performance.application.reminder import (
    GetReminderHandler,
    ReminderShownHandler,
    SetReminder,
    SetReminderHandler,
)
from work_assistant.modules.performance.application.start import (
    GetStartHandler,
    NewGoal,
    SkipDayHandler,
    SkipStartHandler,
    StartDay,
    StartDayHandler,
    StartPanel,
)
from work_assistant.modules.performance.domain.goal import GoalKind
from work_assistant.modules.performance.domain.reminder import DEFAULT_AT, WEEKDAYS
from work_assistant.modules.performance.interface.days_router import DayStatsResponse

Day = date  # for fields next to one named ``date``


class _Model(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UnclosedDayResponse(_Model):
    date: Day
    stats: DayStatsResponse


class TopItemNowResponse(_Model):
    title: str
    todo_id: str | None
    done: bool


class AddedSuggestionResponse(_Model):
    title: str
    made: str


class YesterdayResponse(_Model):
    date: Day
    closed_at: datetime | None
    energy: int | None
    top3: list[TopItemNowResponse]
    added: list[AddedSuggestionResponse]


class OverdueTodoResponse(_Model):
    id: str
    title: str
    priority: str
    due_date: Day
    ticked: bool


class GoalTodayResponse(_Model):
    id: str
    title: str
    kind: GoalKind
    target: int | None


class TodaySourcesResponse(_Model):
    top3: int
    carried: int
    suggestions: int
    due_today: int


class StartPanelResponse(_Model):
    date: Day
    due: bool
    started_at: datetime | None
    next_boundary: datetime
    unclosed: UnclosedDayResponse | None
    yesterday: YesterdayResponse | None
    overdue: list[OverdueTodoResponse]
    today_count: int
    goals: list[GoalTodayResponse]
    plan_limit: int | None
    top3_today: list[str]
    sources: TodaySourcesResponse
    reminder_asked: bool

    @staticmethod
    def of(panel: StartPanel) -> "StartPanelResponse":
        return StartPanelResponse.model_validate(panel)


class NewGoalRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    target: int | None = Field(default=None, ge=1, le=1000)


class ReminderRequest(BaseModel):
    enabled: bool
    at: time = Field(default=DEFAULT_AT, description="Local time, HH:MM")
    weekdays: list[int] = Field(
        default_factory=lambda: sorted(WEEKDAYS),
        max_length=7,
        description="0 = Monday … 6 = Sunday",
    )

    def command(self) -> SetReminder:
        return SetReminder(self.enabled, self.at, frozenset(self.weekdays))


class ReminderResponse(_Model):
    enabled: bool
    at: time
    weekdays: list[int]
    answered: bool
    day: Day
    today_closed: bool
    next_at: datetime | None
    message: str | None


class ReminderShownRequest(BaseModel):
    day: Day


class StartDayRequest(BaseModel):
    move: list[str] = Field(default_factory=list, max_length=200)
    remove_goals: list[str] = Field(default_factory=list, max_length=50)
    add_goals: list[NewGoalRequest] = Field(default_factory=list, max_length=20)
    reminder: ReminderRequest | None = None


def build_start_router(
    *,
    get_start: GetStartHandler,
    start_day: StartDayHandler,
    skip_start: SkipStartHandler,
    skip_day: SkipDayHandler,
    get_reminder: GetReminderHandler,
    set_reminder: SetReminderHandler,
    reminder_shown: ReminderShownHandler,
) -> APIRouter:
    router = APIRouter()

    @router.get("/start", response_model=StartPanelResponse, operation_id="getStart")
    async def get_panel() -> StartPanelResponse:
        """The start-of-day panel: whether it's due, yesterday's top 3 and added suggestions,
        overdue todos, today's goals, and an earlier day that wasn't closed (M4-D8)."""
        return StartPanelResponse.of(await get_start())

    @router.post("/start", response_model=StartPanelResponse, operation_id="startDay")
    async def start(body: StartDayRequest) -> StartPanelResponse:
        """*Start the day*: move the ticked overdue todos, change today's goals and retake the
        planned snapshot (M4-D7)."""
        return StartPanelResponse.of(
            await start_day(
                StartDay(
                    move=body.move,
                    remove_goals=body.remove_goals,
                    add_goals=[NewGoal(g.title, g.target) for g in body.add_goals],
                    reminder=body.reminder.command() if body.reminder else None,
                )
            )
        )

    @router.post("/start:skip", response_model=StartPanelResponse, operation_id="skipStart")
    async def skip() -> StartPanelResponse:
        """*Skip for today*: the panel stays closed until tomorrow."""
        return StartPanelResponse.of(await skip_start())

    @router.post("/days/{day}:skip", status_code=status.HTTP_204_NO_CONTENT, operation_id="skipDay")
    async def skip_earlier(
        day: str = Path(description="An earlier `YYYY-MM-DD` that wasn't closed"),
    ) -> None:
        """*Skip it*: an earlier day that wasn't closed (M4-D8)."""
        await skip_day(day)

    @router.get("/reminder", response_model=ReminderResponse, operation_id="getReminder")
    async def reminder() -> ReminderResponse:
        """The reminder to close the day and when it shows next (PRF-FR-10, M4-D5).
        ``message`` is set while it's due."""
        return ReminderResponse.model_validate(await get_reminder())

    @router.put("/reminder", response_model=ReminderResponse, operation_id="setReminder")
    async def change_reminder(body: ReminderRequest) -> ReminderResponse:
        """Settings → Performance (counts as my answer, M4-D16)."""
        return ReminderResponse.model_validate(await set_reminder(body.command()))

    @router.post("/reminder:shown", response_model=ReminderResponse, operation_id="reminderShown")
    async def shown(body: ReminderShownRequest) -> ReminderResponse:
        """The notification showed for that work day (once a day; 409 when it already did)."""
        return ReminderResponse.model_validate(await reminder_shown(body.day))

    return router
