"""SQLAlchemy and facade adapters for the performance ports."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import RowMapping, Select, insert, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.modules.performance.application.ports import GoalRepository
from work_assistant.modules.performance.domain.goal import (
    Goal,
    GoalId,
    GoalKind,
    GoalStatus,
)
from work_assistant.modules.performance.domain.progress import TODO_KINDS, count_closed_todos
from work_assistant.modules.performance.infrastructure.tables import goals
from work_assistant.platform.activity.api import ACTIVITY_QUERIES
from work_assistant.shared_kernel.application.facades import FacadeRegistry
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, NotFound
from work_assistant.shared_kernel.domain.values import Period, PeriodKind
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork

_ACTIVE = goals.c.status == GoalStatus.ACTIVE.value


class SqlGoalRepository:
    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, goal: Goal) -> None:
        goal.version = 1
        await self._session.execute(insert(goals).values(id=goal.id.value, **_columns(goal)))
        self._uow.track(goal)

    async def get(self, goal_id: GoalId) -> Goal:
        row = (
            (await self._session.execute(select(goals).where(goals.c.id == goal_id.value)))
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise NotFound(f"goal {goal_id} not found")
        return self._track(_to_domain(row))

    async def save(self, goal: Goal, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != goal.version:
            raise ConcurrencyConflict(
                f"goal {goal.id} is at version {goal.version}, not {expected_version}"
            )
        if not goal.pending_events:
            return
        result = await self._session.execute(
            update(goals)
            .where(goals.c.id == goal.id.value, goals.c.version == goal.version)
            .values(**{**_columns(goal), "version": goal.version + 1})
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"goal {goal.id} was changed concurrently")
        goal.version += 1

    async def active_in(self, periods: list[Period]) -> list[Goal]:
        if not periods:
            return []
        keys = [(p.kind.value, p.start) for p in periods]
        query = select(goals).where(
            _ACTIVE, tuple_(goals.c.period_kind, goals.c.period_start).in_(keys)
        )
        return await self._all(query.order_by(goals.c.created_at, goals.c.id))

    async def active_containing(self, day: date, kind: GoalKind) -> list[Goal]:
        query = select(goals).where(
            _ACTIVE,
            goals.c.kind == kind.value,
            goals.c.period_start <= day,
            goals.c.period_end >= day,
        )
        return await self._all(query.order_by(goals.c.created_at, goals.c.id))

    async def _all(self, query: Select[Any]) -> list[Goal]:
        rows = (await self._session.execute(query)).mappings()
        return [self._track(_to_domain(row)) for row in rows]

    def _track(self, goal: Goal) -> Goal:
        self._uow.track(goal)
        return goal


def _columns(goal: Goal) -> dict[str, Any]:
    return {
        "title": goal.title,
        "period_kind": goal.period.kind.value,
        "period_start": goal.period.start,
        "period_end": goal.period.end,
        "kind": goal.kind.value,
        "target": goal.target,
        "progress": goal.progress,
        "parent_id": goal.parent_id.value if goal.parent_id else None,
        "status": goal.status.value,
        "created_at": goal.created_at,
        "version": goal.version,
    }


def _to_domain(row: RowMapping) -> Goal:
    return Goal(
        GoalId(row["id"]),
        title=row["title"],
        period=Period.containing(PeriodKind(row["period_kind"]), row["period_start"]),
        kind=GoalKind(row["kind"]),
        target=row["target"],
        progress=row["progress"],
        parent_id=GoalId(row["parent_id"]) if row["parent_id"] else None,
        status=GoalStatus(row["status"]),
        created_at=row["created_at"],
        version=row["version"],
    )


class SqlPerformanceUnitOfWork(SqlAlchemyUnitOfWork):
    """Implements ``PerformanceUnitOfWork``."""

    def __init__(self, db: Database, registry: EventRegistry, on_committed: Any = None) -> None:
        super().__init__(db, registry, on_committed)

    @property
    def goals(self) -> GoalRepository:
        return SqlGoalRepository(self.session, self)


class ActivityTodoCompletions:
    """Implements ``TodoCompletions`` with the activity log's facade (resolved when used)."""

    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades

    async def closed_todos(self, start: datetime, end: datetime) -> int:
        entries = await self._facades.get(ACTIVITY_QUERIES).entries(
            start=start, end=end, kinds=TODO_KINDS
        )
        return count_closed_todos((e.kind, e.item.id) for e in entries)
