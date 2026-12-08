"""Ports of the performance module (implemented in infrastructure)."""

from datetime import date, datetime
from typing import Protocol

from work_assistant.modules.performance.domain.goal import Goal, GoalId, GoalKind
from work_assistant.shared_kernel.application.ports import UnitOfWork
from work_assistant.shared_kernel.domain.values import Period


class GoalRepository(Protocol):
    async def add(self, goal: Goal) -> None: ...

    async def get(self, goal_id: GoalId) -> Goal:
        """Raises ``NotFound`` (archived goals included)."""
        ...

    async def save(self, goal: Goal, *, expected_version: int | None = None) -> None:
        """Raises ``ConcurrencyConflict`` if the version moved on."""
        ...

    async def active_in(self, periods: list[Period]) -> list[Goal]:
        """Active goals of exactly these periods, oldest first."""
        ...

    async def active_containing(self, day: date, kind: GoalKind) -> list[Goal]:
        """Active goals of ``kind`` whose period contains ``day``."""
        ...


class PerformanceUnitOfWork(UnitOfWork, Protocol):
    @property
    def goals(self) -> GoalRepository: ...


class TodoCompletions(Protocol):
    """What the activity log says about todos (adapter over the activity facade)."""

    async def closed_todos(self, start: datetime, end: datetime) -> int:
        """Todos completed in ``[start, end)`` and not reopened after, in that range."""
        ...
