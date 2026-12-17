"""SQLAlchemy adapters for the todos ports."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import RowMapping, Select, delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.modules.todos.application.ports import TodoRepository
from work_assistant.modules.todos.domain.todo import Todo, TodoId, TodoSource, TodoStatus
from work_assistant.modules.todos.infrastructure.tables import todos
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, NotFound
from work_assistant.shared_kernel.domain.values import ExternalRef, ExternalSystem, Priority, Tag
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork

_LIVE = todos.c.deleted_at.is_(None)
_OPEN = (todos.c.status == TodoStatus.OPEN.value) & _LIVE


class SqlTodoRepository:
    """Maps rows to aggregates by hand: the domain stays persistence-ignorant."""

    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, todo: Todo) -> None:
        todo.version = 1
        await self._session.execute(insert(todos).values(id=todo.id.value, **_columns(todo)))
        self._uow.track(todo)

    async def get(self, todo_id: TodoId) -> Todo:
        query = select(todos).where(todos.c.id == todo_id.value)
        row = (await self._session.execute(query)).mappings().one_or_none()
        if row is None:
            raise NotFound(f"todo {todo_id} not found")
        return self._track(_to_domain(row))

    async def save(self, todo: Todo, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != todo.version:
            raise ConcurrencyConflict(
                f"todo {todo.id} is at version {todo.version}, not {expected_version}"
            )
        if not todo.pending_events:
            return  # nothing changed
        result = await self._session.execute(
            update(todos)
            .where(todos.c.id == todo.id.value, todos.c.version == todo.version)
            .values(**{**_columns(todo), "version": todo.version + 1})
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"todo {todo.id} was changed concurrently")
        todo.version += 1

    async def open_due_on_or_before(self, day: date) -> list[Todo]:
        query = select(todos).where(_OPEN, todos.c.due_date <= day)
        return await self._all(query.order_by(todos.c.due_date, *_LIST_ORDER))

    async def pinned_on(self, day: date) -> list[Todo]:
        query = select(todos).where(_LIVE, todos.c.pinned_on == day)
        return await self._all(query.order_by(todos.c.pin_rank))

    async def open_due_after(self, day: date) -> list[Todo]:
        query = select(todos).where(_OPEN, todos.c.due_date > day)
        return await self._all(query.order_by(todos.c.due_date, *_LIST_ORDER))

    async def completed_between(self, start: datetime, end: datetime) -> list[Todo]:
        query = select(todos).where(
            _LIVE,
            todos.c.status == TodoStatus.DONE.value,
            todos.c.completed_at >= start,
            todos.c.completed_at < end,
        )
        return await self._all(query.order_by(todos.c.completed_at.desc(), todos.c.id.desc()))

    async def created_between(self, start: datetime, end: datetime) -> list[Todo]:
        query = select(todos).where(_LIVE, todos.c.created_at >= start, todos.c.created_at < end)
        return await self._all(query.order_by(todos.c.created_at, todos.c.id))

    async def last_order_key(self) -> str | None:
        key: str | None = await self._session.scalar(select(func.max(todos.c.order_key)))
        return key

    async def purge_deleted(self, before: datetime) -> int:
        result = await self._session.execute(
            delete(todos).where(todos.c.deleted_at.is_not(None), todos.c.deleted_at < before)
        )
        return int(result.rowcount)  # type: ignore[attr-defined]

    async def _all(self, query: Select[Any]) -> list[Todo]:
        rows = (await self._session.execute(query)).mappings()
        return [self._track(_to_domain(row)) for row in rows]

    def _track(self, todo: Todo) -> Todo:
        self._uow.track(todo)
        return todo


#: Same order everywhere: the user's order, then creation order for equal keys.
_LIST_ORDER = (todos.c.order_key, todos.c.id)


def _columns(todo: Todo) -> dict[str, Any]:
    return {
        "title": todo.title,
        "notes": todo.notes,
        "status": todo.status.value,
        "priority": todo.priority.value,
        "due_date": todo.due_date,
        "order_key": todo.order_key,
        "tags": [t.value for t in todo.tags],
        "links": [{"system": r.system.value, "key": r.key, "url": r.url} for r in todo.links],
        "created_at": todo.created_at,
        "completed_at": todo.completed_at,
        "deleted_at": todo.deleted_at,
        "source": None if todo.source is None else todo.source.value,
        "pinned_on": todo.pinned_on,
        "pin_rank": todo.pin_rank,
        "version": todo.version,
    }


def _to_domain(row: RowMapping) -> Todo:
    return Todo(
        TodoId(row["id"]),
        title=row["title"],
        notes=row["notes"],
        status=TodoStatus(row["status"]),
        priority=Priority(row["priority"]),
        due_date=row["due_date"],
        order_key=row["order_key"],
        tags=tuple(Tag(t) for t in row["tags"]),
        links=tuple(
            ExternalRef(ExternalSystem(link["system"]), link["key"], link["url"])
            for link in row["links"]
        ),
        created_at=row["created_at"],
        completed_at=row["completed_at"],
        deleted_at=row["deleted_at"],
        source=None if row["source"] is None else TodoSource(row["source"]),
        pinned_on=row["pinned_on"],
        pin_rank=row["pin_rank"],
        version=row["version"],
    )


class SqlTodosUnitOfWork(SqlAlchemyUnitOfWork):
    """Implements ``TodosUnitOfWork``: a transaction plus this module's repositories."""

    def __init__(self, db: Database, registry: EventRegistry, on_committed: Any = None) -> None:
        super().__init__(db, registry, on_committed)

    @property
    def todos(self) -> TodoRepository:
        return SqlTodoRepository(self.session, self)
