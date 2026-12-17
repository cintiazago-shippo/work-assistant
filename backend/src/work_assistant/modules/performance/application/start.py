"""The start of the day (F1 DSH-FR-07, F7 TOD-FR-06; M4-D2, D7, D8, D11-D13; S4.4)."""

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from work_assistant.modules.performance.application import day_snapshot
from work_assistant.modules.performance.application.days import DayStats, _DayService
from work_assistant.modules.performance.application.ports import TodoRow
from work_assistant.modules.performance.application.reminder import SetReminder, save_reminder
from work_assistant.modules.performance.domain.coach import ActionKind, SuggestionState
from work_assistant.modules.performance.domain.day import DailyReview, DayStatus, PlannedTodo
from work_assistant.modules.performance.domain.goal import Goal, GoalId, GoalKind
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.values import Period, PeriodKind

#: How far back "yesterday" (the previous closed day) and an unclosed day are looked for.
LOOK_BACK = timedelta(days=14)
_PLAN_LIMIT = re.compile(r"\bplan at most (\d+)\b", re.I)


@dataclass(frozen=True)
class UnclosedDay:
    date: date
    stats: DayStats


@dataclass(frozen=True)
class TopItemNow:
    title: str
    todo_id: str | None
    done: bool


@dataclass(frozen=True)
class AddedSuggestion:
    title: str
    made: str


@dataclass(frozen=True)
class Yesterday:
    date: date
    closed_at: datetime | None
    energy: int | None
    top3: list[TopItemNow]
    added: list[AddedSuggestion]


@dataclass(frozen=True)
class OverdueTodo:
    id: str
    title: str
    priority: str
    due_date: date
    #: Ticked by default when due on the previous work day (M4-D13).
    ticked: bool


@dataclass(frozen=True)
class GoalToday:
    id: str
    title: str
    kind: GoalKind
    target: int | None


@dataclass(frozen=True)
class TodaySources:
    """Where today's todos (overdue excluded) come from; each todo counts once."""

    top3: int = 0
    #: Unfinished yesterday and moved here when I closed it.
    carried: int = 0
    #: Made by *Add* on a day-coach suggestion yesterday.
    suggestions: int = 0
    due_today: int = 0


@dataclass(frozen=True)
class StartPanel:
    date: date
    #: The panel shows until I start or skip the day (M4-D2).
    due: bool
    started_at: datetime | None
    #: When the next day starts: the app checks again then (M4-D11).
    next_boundary: datetime
    unclosed: UnclosedDay | None
    yesterday: Yesterday | None
    overdue: list[OverdueTodo]
    #: Today's todos, overdue excluded (they're listed above), and how many are in the top 3.
    today_count: int
    goals: list[GoalToday]
    #: N from a day goal that reads "Plan at most N todos", to warn when today has more.
    plan_limit: int | None = None
    top3_today: list[str] = field(default_factory=list)
    sources: TodaySources = field(default_factory=TodaySources)
    #: The reminder step was answered (M4-D16): the panel stops asking.
    reminder_asked: bool = False


@dataclass(frozen=True)
class NewGoal:
    title: str
    target: int | None = None


@dataclass(frozen=True)
class StartDay:
    move: list[str] = field(default_factory=list)
    remove_goals: list[str] = field(default_factory=list)
    add_goals: list[NewGoal] = field(default_factory=list)
    #: My answer to the reminder step (M4-D16); None: not shown or left unanswered.
    reminder: SetReminder | None = None


class _StartService(_DayService):
    async def _panel(self) -> StartPanel:
        today = self._today()
        review = await self._ensure(today.date)
        unclosed = await self._unclosed(today.date)
        yesterday, closed = await self._yesterday(today.date)
        todos = await self._todos.today_list(today.date)
        overdue = [t for t in todos if t.due_date < today.date]
        sources = self._sources([t for t in todos if t.due_date >= today.date], closed)
        previous = today.date - timedelta(days=1)
        async with self._uow() as uow:
            goals = await uow.goals.active_in([Period.containing(PeriodKind.DAY, today.date)])
            reminder = await uow.reminder.get()
        limits = [int(m.group(1)) for g in goals if (m := _PLAN_LIMIT.search(g.title))]
        return StartPanel(
            date=today.date,
            due=review.start_due,
            started_at=review.started_at,
            next_boundary=today.end,
            unclosed=unclosed,
            yesterday=yesterday,
            overdue=[
                OverdueTodo(t.id, t.title, t.priority, t.due_date, t.due_date == previous)
                for t in overdue
            ],
            today_count=len(todos) - len(overdue),
            goals=[GoalToday(str(g.id), g.title, g.kind, g.target) for g in goals],
            plan_limit=min(limits) if limits else None,
            top3_today=[t.title for t in (yesterday.top3 if yesterday else []) if not t.done],
            sources=sources,
            reminder_asked=reminder is not None and reminder.answered,
        )

    @staticmethod
    def _sources(todos: list[TodoRow], closed: DailyReview | None) -> TodaySources:
        if closed is None:
            return TodaySources(due_today=len(todos))
        top3 = {t.todo_id for t in closed.top3 if t.todo_id}
        carried: set[str] = set()
        if closed.closing is not None:
            snap, _ = day_snapshot.from_json(closed.closing)
            carried = {t.id for t in snap.todos.unfinished}
        made = {
            s.action.title
            for s in closed.suggestions
            if s.state is SuggestionState.ADDED and s.action.kind is ActionKind.TODO
        }
        counts = {"top3": 0, "carried": 0, "suggestions": 0, "due_today": 0}
        for t in todos:
            if t.id in top3:
                counts["top3"] += 1
            elif t.id in carried:
                counts["carried"] += 1
            elif t.title in made:
                counts["suggestions"] += 1
            else:
                counts["due_today"] += 1
        return TodaySources(**counts)

    async def _unclosed(self, today: date) -> UnclosedDay | None:
        """The latest earlier open day; older open ones are skipped (M4-D8)."""
        async with self._uow() as uow:
            past = await uow.days.in_range(today - LOOK_BACK, today - timedelta(days=1))
            open_days = [r for r in past if r.status is DayStatus.OPEN]
            for older in open_days[1:]:
                older.skip(self._clock.now())
                await uow.days.save(older)
            await uow.commit()
        if not open_days:
            return None
        latest = open_days[0]
        summary = await self._summary(self._work_day(latest.date), latest, with_github=False)
        return UnclosedDay(latest.date, summary.stats)

    async def _yesterday(self, today: date) -> tuple[Yesterday | None, DailyReview | None]:
        async with self._uow() as uow:
            past = await uow.days.in_range(today - LOOK_BACK, today - timedelta(days=1))
        closed = next((r for r in past if r.status is DayStatus.CLOSED), None)
        if closed is None:
            return None, None
        done = {
            t.id
            for t in await self._todos.completed_between(self._today().start, self._clock.now())
        }
        if closed.closing is not None:
            snap, _ = day_snapshot.from_json(closed.closing)
            done |= {t.id for t in snap.todos.added if t.done}
        yesterday = Yesterday(
            date=closed.date,
            closed_at=closed.closed_at,
            energy=closed.energy,
            top3=[TopItemNow(t.title, t.todo_id, t.todo_id in done) for t in closed.top3],
            added=[
                AddedSuggestion(s.title, s.made or "")
                for s in closed.suggestions
                if s.state is SuggestionState.ADDED
            ],
        )
        return yesterday, closed


class GetStartHandler(_StartService):
    async def __call__(self) -> StartPanel:
        return await self._panel()


class StartDayHandler(_StartService):
    """*Start the day*: move the ticked overdue todos, change today's goals, retake the
    planned snapshot (M4-D7)."""

    async def __call__(self, cmd: StartDay) -> StartPanel:
        today = self._today().date
        review = await self._ensure(today)
        if review.status is not DayStatus.OPEN:
            raise InvalidValue(f"the day {today} is {review.status}")
        if cmd.move:
            await self._todos.reschedule(cmd.move, today)
        now = self._clock.now()
        async with self._uow() as uow:
            if cmd.reminder is not None:
                await save_reminder(uow, cmd.reminder, now)
            for raw in cmd.remove_goals:
                goal = await uow.goals.get(GoalId.parse(raw))
                if not goal.is_archived:
                    goal.archive(now)
                    await uow.goals.save(goal)
            for new in cmd.add_goals:
                await uow.goals.add(
                    Goal.create(
                        title=new.title,
                        period=Period.containing(PeriodKind.DAY, today),
                        kind=GoalKind.COUNTER if new.target else GoalKind.CHECKBOX,
                        target=new.target,
                        at=now,
                    )
                )
            await uow.commit()
        planned = [
            PlannedTodo(t.id, t.title, t.priority) for t in await self._todos.today_list(today)
        ]
        async with self._uow() as uow:
            current: DailyReview | None = await uow.days.by_date(today)
            assert current is not None  # noqa: S101 - ensured above
            current.start(planned, now)
            await uow.days.save(current)
            await uow.commit()
        return await self._panel()


class SkipStartHandler(_StartService):
    """*Skip for today*: the panel stays closed; the snapshot from 04:00 stays."""

    async def __call__(self) -> StartPanel:
        today = self._today().date
        await self._ensure(today)
        async with self._uow() as uow:
            review = await uow.days.by_date(today)
            assert review is not None  # noqa: S101 - ensured above
            review.skip_start(self._clock.now())
            await uow.days.save(review)
            await uow.commit()
        return await self._panel()


class SkipDayHandler(_StartService):
    """*Skip it* for a day that wasn't closed (M4-D8)."""

    async def __call__(self, raw_date: str) -> None:
        today = self._today().date
        day = self._parse(raw_date, today)
        if day >= today:
            raise InvalidValue("only an earlier day can be skipped")
        async with self._uow() as uow:
            review = await uow.days.by_date(day)
            if review is None:
                raise InvalidValue(f"no review for {day}")
            review.skip(self._clock.now())
            await uow.days.save(review)
            await uow.commit()
