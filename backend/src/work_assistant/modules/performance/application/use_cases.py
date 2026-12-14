"""Use cases of the performance module: goals (F6 PRF-FR-01..03)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from work_assistant.modules.performance.application.ports import (
    PerformanceUnitOfWork,
    TodoCompletions,
)
from work_assistant.modules.performance.domain.goal import Goal, GoalId, GoalKind, GoalStatus
from work_assistant.modules.performance.domain.progress import TODO_KINDS
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import NotFound
from work_assistant.shared_kernel.domain.values import Period, PeriodKind

type UowFactory = Callable[[], PerformanceUnitOfWork]


@dataclass(frozen=True)
class GoalView:
    id: str
    title: str
    period: Period
    kind: GoalKind
    target: int
    progress: int
    achieved: bool
    parent_id: str | None
    status: GoalStatus
    created_at: datetime
    version: int

    @staticmethod
    def of(goal: Goal) -> "GoalView":
        return GoalView(
            id=str(goal.id),
            title=goal.title,
            period=goal.period,
            kind=goal.kind,
            target=goal.target,
            progress=goal.progress,
            achieved=goal.achieved,
            parent_id=str(goal.parent_id) if goal.parent_id else None,
            status=goal.status,
            created_at=goal.created_at,
            version=goal.version,
        )


class _Handler:
    def __init__(self, uow: UowFactory, clock: Clock, completions: TodoCompletions) -> None:
        self._uow = uow
        self._clock = clock
        self._completions = completions

    async def _closed_todos(self, period: Period) -> int:
        return await self._completions.closed_todos(*period.utc_bounds(self._clock.user_timezone()))

    @staticmethod
    async def _parent(uow: PerformanceUnitOfWork, parent_id: str | None) -> Goal | None:
        if parent_id is None:
            return None
        try:
            return await uow.goals.get(GoalId.parse(parent_id))
        except NotFound:
            raise NotFound(f"parent goal {parent_id} not found") from None


# ------------------------------------------------------------------ commands


@dataclass(frozen=True)
class CreateGoal:
    title: str
    period: PeriodKind
    kind: GoalKind
    target: int | None = None
    #: Any day of the period; default today.
    day: date | None = None
    parent_id: str | None = None


class CreateGoalHandler(_Handler):
    async def __call__(self, cmd: CreateGoal) -> GoalView:
        now = self._clock.now()
        period = Period.containing(cmd.period, cmd.day or self._clock.today())
        async with self._uow() as uow:
            goal = Goal.create(
                title=cmd.title,
                period=period,
                kind=cmd.kind,
                target=cmd.target,
                at=now,
                parent=await self._parent(uow, cmd.parent_id),
            )
            if goal.kind.is_automatic:  # todos already closed in the period count
                goal.count(await self._closed_todos(period), now)
            await uow.goals.add(goal)
            await uow.commit()
        return GoalView.of(goal)


@dataclass(frozen=True)
class EditGoal:
    goal_id: str
    title: str | None = None
    target: int | None = None
    parent_id: str | None = None
    clear_parent: bool = False
    expected_version: int | None = None


class EditGoalHandler(_Handler):
    async def __call__(self, cmd: EditGoal) -> GoalView:
        async with self._uow() as uow:
            goal = await uow.goals.get(GoalId.parse(cmd.goal_id))
            goal.edit(
                at=self._clock.now(),
                title=cmd.title,
                target=cmd.target,
                parent=await self._parent(uow, cmd.parent_id),
                clear_parent=cmd.clear_parent,
            )
            await uow.goals.save(goal, expected_version=cmd.expected_version)
            await uow.commit()
        return GoalView.of(goal)


@dataclass(frozen=True)
class UpdateProgress:
    """Tick a checkbox goal (``done``) or type a counter goal's ``progress``."""

    goal_id: str
    done: bool | None = None
    progress: int | None = None
    expected_version: int | None = None


class UpdateProgressHandler(_Handler):
    async def __call__(self, cmd: UpdateProgress) -> GoalView:
        now = self._clock.now()
        async with self._uow() as uow:
            goal = await uow.goals.get(GoalId.parse(cmd.goal_id))
            if cmd.done is not None:
                goal.check(cmd.done, now)
            if cmd.progress is not None:
                goal.set_progress(cmd.progress, now)
            await uow.goals.save(goal, expected_version=cmd.expected_version)
            await uow.commit()
        return GoalView.of(goal)


class ArchiveGoalHandler(_Handler):
    async def __call__(self, goal_id: str) -> None:
        async with self._uow() as uow:
            goal = await uow.goals.get(GoalId.parse(goal_id))
            goal.archive(self._clock.now())
            await uow.goals.save(goal)
            await uow.commit()


class RestoreGoalHandler(_Handler):
    """Undo archiving (S2.9). A "close N todos" goal is recounted from the activity log,
    since todos closed while it was archived weren't counted."""

    async def __call__(self, goal_id: str) -> GoalView:
        now = self._clock.now()
        async with self._uow() as uow:
            goal = await uow.goals.get(GoalId.parse(goal_id))
            if goal.is_archived:
                goal.restore(now)
                if goal.kind.is_automatic:
                    goal.count(await self._closed_todos(goal.period), now)
                await uow.goals.save(goal)
                await uow.commit()
        return GoalView.of(goal)


# ------------------------------------------------------------------ queries


@dataclass(frozen=True)
class GoalsOverview:
    """The day, week and month containing ``day``, with their active goals."""

    day: Period
    week: Period
    month: Period
    goals: list[GoalView]


class ListGoalsHandler(_Handler):
    async def __call__(self, day: date | None = None) -> GoalsOverview:
        day = day or self._clock.today()
        periods = [Period.containing(kind, day) for kind in PeriodKind]
        async with self._uow() as uow:
            goals = await uow.goals.active_in(periods)
        by_kind = {p.kind: p for p in periods}
        return GoalsOverview(
            day=by_kind[PeriodKind.DAY],
            week=by_kind[PeriodKind.WEEK],
            month=by_kind[PeriodKind.MONTH],
            goals=[GoalView.of(g) for g in goals],
        )


class GetGoalHandler(_Handler):
    async def __call__(self, goal_id: str) -> GoalView:
        async with self._uow() as uow:
            return GoalView.of(await uow.goals.get(GoalId.parse(goal_id)))


# ------------------------------------------------------------------ event handlers


class CountTodosForGoals(_Handler):
    """On each todo completed or reopened (``Activity.ActivityRecorded``), recount the
    automatic goals whose period contains that moment (PRF-FR-02). Idempotent: it always
    recounts from the activity log, so a redelivered event changes nothing."""

    async def __call__(self, kind: str, happened_at: datetime) -> None:
        if kind not in TODO_KINDS:
            return
        day = happened_at.astimezone(self._clock.user_timezone()).date()
        now = self._clock.now()
        async with self._uow() as uow:
            for goal in await uow.goals.active_containing(day, GoalKind.TODOS_CLOSED):
                goal.count(await self._closed_todos(goal.period), now)
                await uow.goals.save(goal)
            await uow.commit()
