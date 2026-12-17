"""Public facade of the todos module: the only file other modules may import from it.

Other modules react to todos through its events (``Todos.*``) and read lists through
``TODOS`` (resolve it with ``core.facades().get(TODOS)``), e.g. the daily review (S4.1).
"""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Protocol

from work_assistant.modules.todos.application.use_cases import AppliedChanges, TodoView
from work_assistant.modules.todos.domain.todo import TodoCompleted, TodoReopened
from work_assistant.shared_kernel.application.facades import FacadeKey

__all__ = [
    "TODOS",
    "TODO_COMMANDS",
    "AppliedChanges",
    "TodoCommands",
    "TodoCompleted",
    "TodoQueries",
    "TodoReopened",
    "TodoView",
]


class TodoQueries(Protocol):
    async def today_list(self, day: date) -> list[TodoView]:
        """Open todos due on or before ``day`` (overdue first), in list order."""
        ...

    async def completed_between(self, start: datetime, end: datetime) -> list[TodoView]:
        """Done todos completed in ``[start, end)``, latest first."""
        ...

    async def created_between(self, start: datetime, end: datetime) -> list[TodoView]:
        """Todos (open or done, not deleted) created in ``[start, end)``, oldest first."""
        ...


TODOS = FacadeKey[TodoQueries]("todos.queries")


class TodoCommands(Protocol):
    """Changes the daily review makes when I close the day (S4.2, M4-D3)."""

    async def reschedule(self, ids: Sequence[str], due: date) -> AppliedChanges:
        """Move open todos to ``due`` (not before today); others are skipped."""
        ...

    async def drop(self, ids: Sequence[str]) -> AppliedChanges:
        """Drop open todos (they can be reopened from Todos); others are skipped."""
        ...

    async def pin(self, ids: Sequence[str], day: date) -> AppliedChanges:
        """Pin open todos as ``day``'s top 3 in this order (S4.4); unpins that day's others."""
        ...

    async def add(self, title: str, due: date, priority: str = "medium") -> TodoView:
        """A todo with this exact title (no quick-add parsing), due on ``due``."""
        ...


TODO_COMMANDS = FacadeKey[TodoCommands]("todos.commands")
