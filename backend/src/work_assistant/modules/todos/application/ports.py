"""Ports: what the use cases need from the outside world (implemented in infrastructure)."""

from datetime import date, datetime
from typing import Protocol

from work_assistant.modules.todos.domain.todo import Todo, TodoId
from work_assistant.shared_kernel.application.ports import UnitOfWork


class TodoRepository(Protocol):
    """Lists never include deleted todos. ``get`` does (for restore)."""

    async def add(self, todo: Todo) -> None: ...

    async def get(self, todo_id: TodoId) -> Todo:
        """Raises ``NotFound``."""
        ...

    async def save(self, todo: Todo, *, expected_version: int | None = None) -> None:
        """Raises ``ConcurrencyConflict`` if the version moved on."""
        ...

    async def open_due_on_or_before(self, day: date) -> list[Todo]:
        """Open todos due on ``day`` or earlier: oldest due date first, then list order."""
        ...

    async def open_due_after(self, day: date) -> list[Todo]:
        """By due date, then list order."""
        ...

    async def completed_between(self, start: datetime, end: datetime) -> list[Todo]:
        """Done todos with ``start <= completed_at < end``, latest first."""
        ...

    async def pinned_on(self, day: date) -> list[Todo]:
        """Todos pinned as ``day``'s top 3 (any status, not deleted), by rank (S4.4)."""
        ...

    async def created_between(self, start: datetime, end: datetime) -> list[Todo]:
        """Todos (open or done, not deleted) with ``start <= created_at < end``, oldest
        first (S4.1)."""
        ...

    async def last_order_key(self) -> str | None:
        """The largest order key of any todo, deleted ones included."""
        ...

    async def purge_deleted(self, before: datetime) -> int:
        """Remove todos deleted before ``before`` for good. Returns how many."""
        ...


class TodosUnitOfWork(UnitOfWork, Protocol):
    @property
    def todos(self) -> TodoRepository: ...
