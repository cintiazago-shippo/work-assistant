"""The day and its summary (F6 PRF-FR-11, 15; M4-D4, D6, D7; S4.1)."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time

from work_assistant.modules.performance.application.ports import (
    ActivityRow,
    CoachRuns,
    DayActivity,
    GitHubDay,
    GitHubUnavailable,
    PerformanceUnitOfWork,
    PullRequestRow,
    ReviewRow,
    RunReasons,
    TodoLists,
    TodoRow,
)
from work_assistant.modules.performance.domain.coach import CoachState, Fact, Suggestion
from work_assistant.modules.performance.domain.day import (
    DailyReview,
    DayStatus,
    PlannedTodo,
    TodoChoice,
    TopItem,
    WorkDay,
)
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, InvalidValue
from work_assistant.shared_kernel.domain.values import Period, PeriodKind

Day = date  # for fields next to one named ``date``
type UowFactory = Callable[[], PerformanceUnitOfWork]

TASK_KINDS = (
    "tasks.task_created",
    "tasks.plan_approved",
    "tasks.step_finished",
    "tasks.pull_request_opened",
    "tasks.pull_request_merged",
    "tasks.ci_failing",
    "tasks.outcome_added",
    "tasks.status_changed",
)
RUN_KIND = "agents.run_finished"
COACH_PROFILE = "day-coach"
GOAL_KIND = "performance.goal_achieved"


@dataclass(frozen=True, slots=True)
class DayConfig:
    starts_at: time


# ----------------------------------------------------------------------------- views


@dataclass(frozen=True)
class TodoItem:
    id: str
    title: str
    priority: str
    done: bool = False

    @staticmethod
    def of(row: TodoRow, *, done: bool = False) -> "TodoItem":
        return TodoItem(row.id, row.title, row.priority, done)


@dataclass(frozen=True)
class TodosSection:
    planned: int
    done_of_planned: int
    added: list[TodoItem]
    added_done: int
    done_total: int
    #: Open todos due on or before the day (overdue included): what "Not finished" lists.
    unfinished: list[TodoItem]


@dataclass(frozen=True)
class GoalItem:
    id: str
    title: str
    period: PeriodKind
    progress: int
    target: int
    achieved: bool


@dataclass(frozen=True)
class GoalsSection:
    day: list[GoalItem]
    #: Week or month goals achieved during the day (from the activity log).
    achieved_longer: list[str]


@dataclass(frozen=True)
class TaskEntry:
    kind: str
    summary: str
    url: str | None
    at: datetime


@dataclass(frozen=True)
class TaskGroup:
    task_id: str
    entries: list[TaskEntry]


@dataclass(frozen=True)
class FailedRun:
    run_id: str
    summary: str
    reason: str | None


@dataclass(frozen=True)
class AgentsSection:
    runs: int
    cost_usd: float
    failed: list[FailedRun]


@dataclass(frozen=True)
class GitHubSection:
    #: ``ok`` or ``unavailable`` (then ``reason`` says why and the lists are empty).
    status: str
    reason: str | None = None
    checked_at: datetime | None = None
    merged: list[PullRequestRow] = field(default_factory=list)
    opened: list[PullRequestRow] = field(default_factory=list)
    reviews: list[ReviewRow] = field(default_factory=list)


@dataclass(frozen=True)
class DayStats:
    """The design's five tiles."""

    todos_done_of_planned: int
    todos_planned: int
    todos_added: int
    goals_hit: int
    goals_total: int
    prs_merged: int | None  # None: GitHub unavailable
    prs_opened: int | None
    reviews: int | None
    agent_runs: int
    agent_cost_usd: float
    agent_failed: int


@dataclass(frozen=True)
class DaySummary:
    stats: DayStats
    todos: TodosSection
    goals: GoalsSection
    tasks: list[TaskGroup]
    agents: AgentsSection
    github: GitHubSection


@dataclass(frozen=True)
class AfterClose:
    """Work in the same work day after it was closed (M4-D10)."""

    todos_done: list[TodoItem]
    merged: list[PullRequestRow]
    reviews: list[ReviewRow]
    runs: int

    @property
    def count(self) -> int:
        return len(self.todos_done) + len(self.merged) + len(self.reviews) + self.runs


@dataclass(frozen=True)
class Applied:
    """What closing the day did to my todos (M4-D3) and the top 3 (P4)."""

    moved_tomorrow: int = 0
    rescheduled: int = 0
    dropped: int = 0
    skipped: int = 0
    top3_created: int = 0


@dataclass(frozen=True)
class DayView:
    date: date
    start: datetime
    end: datetime
    #: open | closed | skipped, or ``none`` for a past day the app has no record of.
    status: str
    planned_at: datetime | None
    planned: list[PlannedTodo]
    #: Live while the day is open; the closing snapshot once closed (M4-D10).
    summary: DaySummary
    version: int = 0
    went_well: str = ""
    blockers: str = ""
    energy: int | None = None
    top3: list[TopItem] = field(default_factory=list)
    #: Explicit choices for unfinished todos; any other moves to tomorrow (M4-D3).
    choices: dict[str, TodoChoice] = field(default_factory=dict)
    #: The next work day's date: where "Move to tomorrow" and typed top-3 items go.
    tomorrow: Day | None = None
    closed_at: datetime | None = None
    reopened_at: datetime | None = None
    can_reopen: bool = False
    applied: Applied | None = None
    after_close: AfterClose | None = None
    #: The day coach (S4.3).
    facts: list[Fact] = field(default_factory=list)
    suggestions: list[Suggestion] = field(default_factory=list)
    coach: CoachState = field(default_factory=CoachState)
    #: Regenerate runs left today (3 runs and $0.20 a day, C3).
    coach_runs_left: int = 0


@dataclass(frozen=True)
class HistoryRow:
    date: date
    status: str
    todos_done_of_planned: int
    todos_planned: int
    todos_added: int
    prs_merged: int | None
    reviews: int | None
    energy: int | None
    went_well: str
    #: Todos done and agent runs after closing (GitHub shows on the day's review).
    after_close: int
    suggestions_added: int = 0
    suggestions_shown: int = 0


@dataclass(frozen=True)
class HistoryMonth:
    month: date  # first day of the month
    rows: list[HistoryRow]
    days_closed: int
    days_skipped: int
    #: Planned todos done, over the days with a plan (None without any).
    planned_done_pct: int | None
    energy_avg: float | None


# ----------------------------------------------------------------------------- handlers


class _DayHandler:
    def __init__(self, uow: UowFactory, clock: Clock, config: DayConfig, todos: TodoLists) -> None:
        self._uow = uow
        self._clock = clock
        self._config = config
        self._todos = todos

    def _work_day(self, day: date) -> WorkDay:
        return WorkDay(day, self._config.starts_at, self._clock.user_timezone())

    def _today(self) -> WorkDay:
        return WorkDay.containing(
            self._clock.now(), self._config.starts_at, self._clock.user_timezone()
        )

    async def _ensure(self, day: date) -> DailyReview:
        """The day's record, created with the Today list as its planned snapshot."""
        async with self._uow() as uow:
            existing = await uow.days.by_date(day)
        if existing is not None:
            return existing
        planned = [
            PlannedTodo(t.id, t.title, t.priority) for t in await self._todos.today_list(day)
        ]
        review = DailyReview.open(day, planned, self._clock.now())
        try:
            async with self._uow() as uow:
                await uow.days.add(review)
                await uow.commit()
        except ConcurrencyConflict:  # opened at the same time by the job or a request
            async with self._uow() as uow:
                found = await uow.days.by_date(day)
            if found is None:  # pragma: no cover - the conflict means it exists
                raise
            return found
        return review


class OpenDayHandler(_DayHandler):
    """Job ``performance.open_day`` (at the day boundary) and backend startup: today's record
    exists, with its planned snapshot (M4-D7)."""

    async def __call__(self, timestamp: int | None = None) -> None:
        await self._ensure(self._today().date)


class _DayService(_DayHandler):
    """The day's sources and how they make a summary and a view; the handlers below share it."""

    def __init__(
        self,
        *,
        uow: UowFactory,
        clock: Clock,
        config: DayConfig,
        todos: TodoLists,
        activity: DayActivity,
        github: GitHubDay,
        runs: RunReasons,
        coach: CoachRuns | None = None,
    ) -> None:
        super().__init__(uow, clock, config, todos)
        self._activity = activity
        self._github = github
        self._runs = runs
        self._coach_runs = coach

    @staticmethod
    def _parse(raw: str, today: date) -> date:
        if raw == "today":
            return today
        try:
            day = date.fromisoformat(raw)
        except ValueError:
            raise InvalidValue(f"{raw!r} is not a date like 2026-12-16 or 'today'") from None
        if day > today:
            raise InvalidValue(f"{day} hasn't started yet")
        return day

    async def _summary(
        self,
        day: WorkDay,
        review: DailyReview | None,
        *,
        fresh_github: bool = False,
        with_github: bool = True,
    ) -> DaySummary:
        todos = await self._todos_section(day, review)
        goals = await self._goals_section(day)
        entries = await self._activity.entries(
            day.start, day.end, (*TASK_KINDS, RUN_KIND, GOAL_KIND)
        )
        goals = GoalsSection(
            day=goals.day,
            achieved_longer=[
                e.summary
                for e in entries
                if e.kind == GOAL_KIND and e.metadata.get("period") != PeriodKind.DAY.value
            ],
        )
        tasks = _task_groups([e for e in entries if e.kind in TASK_KINDS])
        # Day-coach runs are about the review itself, not the day's work (C2).
        agents = await self._agents_section(
            [
                e
                for e in entries
                if e.kind == RUN_KIND and e.metadata.get("profile") != COACH_PROFILE
            ]
        )
        github = (
            await self._github_section(day, fresh=fresh_github)
            if with_github
            else GitHubSection(status="unavailable", reason="not read for this view")
        )
        ok = github.status == "ok"
        stats = DayStats(
            todos_done_of_planned=todos.done_of_planned,
            todos_planned=todos.planned,
            todos_added=len(todos.added),
            goals_hit=sum(g.achieved for g in goals.day),
            goals_total=len(goals.day),
            prs_merged=len(github.merged) if ok else None,
            prs_opened=len(github.opened) if ok else None,
            reviews=len(github.reviews) if ok else None,
            agent_runs=agents.runs,
            agent_cost_usd=agents.cost_usd,
            agent_failed=len(agents.failed),
        )
        return DaySummary(stats, todos, goals, tasks, agents, github)

    async def _todos_section(self, day: WorkDay, review: DailyReview | None) -> TodosSection:
        completed = await self._todos.completed_between(day.start, day.end)
        created = await self._todos.created_between(day.start, day.end)
        unfinished = await self._todos.today_list(day.date)
        planned_ids = review.planned_ids if review else frozenset()
        done_ids = {t.id for t in completed}
        added = [TodoItem.of(t, done=t.id in done_ids) for t in created if t.id not in planned_ids]
        return TodosSection(
            planned=len(planned_ids),
            done_of_planned=len(planned_ids & done_ids),
            added=added,
            added_done=sum(t.done for t in added),
            done_total=len(done_ids),
            unfinished=[TodoItem.of(t) for t in unfinished],
        )

    async def _goals_section(self, day: WorkDay) -> GoalsSection:
        async with self._uow() as uow:
            goals = await uow.goals.active_in([Period.containing(PeriodKind.DAY, day.date)])
        return GoalsSection(
            day=[
                GoalItem(str(g.id), g.title, g.period.kind, g.progress, g.target, g.achieved)
                for g in goals
            ],
            achieved_longer=[],
        )

    async def _agents_section(self, runs: list[ActivityRow]) -> AgentsSection:
        failed = []
        for run in runs:
            if run.metadata.get("status") == "failed":
                try:
                    reason = await self._runs.reason(run.item_id)
                except Exception:
                    reason = None
                failed.append(FailedRun(run.item_id, run.summary, reason))
        cost = sum(_number(r.metadata.get("cost_usd")) for r in runs)
        return AgentsSection(runs=len(runs), cost_usd=round(cost, 2), failed=failed)

    async def _github_section(self, day: WorkDay, *, fresh: bool) -> GitHubSection:
        try:
            rows = await self._github.read(day.start, day.end, fresh=fresh)
        except GitHubUnavailable as error:
            return GitHubSection(status="unavailable", reason=str(error))
        return GitHubSection(
            status="ok",
            checked_at=rows.checked_at,
            merged=rows.merged,
            opened=rows.opened,
            reviews=rows.reviews,
        )


def _task_groups(entries: list[ActivityRow]) -> list[TaskGroup]:
    groups: dict[str, list[TaskEntry]] = {}
    for e in entries:
        url = e.metadata.get("url")
        groups.setdefault(e.item_id, []).append(
            TaskEntry(e.kind, e.summary, url if isinstance(url, str) else None, e.occurred_at)
        )
    return [TaskGroup(task_id, items) for task_id, items in groups.items()]


def _number(value: object) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


__all__ = [
    "DayConfig",
    "DayStatus",
    "DayView",
    "OpenDayHandler",
]
