"""Public facade of the todos module: the only file other modules may import from it.

Other modules react to todos through its events (``Todos.*``) and read lists through
``TODOS`` (resolve it with ``core.facades().get(TODOS)``), e.g. the daily review (S4.1).
"""

from datetime import date, datetime
from typing import Protocol

from work_assistant.modules.todos.application.use_cases import TodoView
from work_assistant.modules.todos.domain.todo import TodoCompleted, TodoReopened
from work_assistant.shared_kernel.application.facades import FacadeKey

__all__ = ["TODOS", "TodoCompleted", "TodoQueries", "TodoReopened", "TodoView"]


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
