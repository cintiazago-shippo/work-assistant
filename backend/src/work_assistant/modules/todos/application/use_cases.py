"""Use cases of the todos module (F7). Depend only on ports and the domain."""

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum

from work_assistant.modules.todos.application.ports import TodosUnitOfWork
from work_assistant.modules.todos.domain.order import key_between
from work_assistant.modules.todos.domain.quick_add import QuickAdd, parse_quick_add
from work_assistant.modules.todos.domain.todo import Todo, TodoId, TodoSource, TodoStatus
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation, NotFound
from work_assistant.shared_kernel.domain.values import ExternalRef, Priority, Tag

type UowFactory = Callable[[], TodosUnitOfWork]


@dataclass(frozen=True, slots=True)
class TodosConfig:
    #: e.g. ``https://shippo.atlassian.net`` (M1-D1); None: Jira keys get no URL.
    jira_base_url: str | None = None


@dataclass(frozen=True)
class TodoView:
    """Read DTO (also what the facade will expose)."""

    id: str
    title: str
    notes: str | None
    status: TodoStatus
    priority: Priority
    due_date: date
    overdue: bool
    tags: tuple[str, ...]
    links: tuple[ExternalRef, ...]
    created_at: datetime
    completed_at: datetime | None
    deleted: bool
    version: int
    #: None: typed in the app; ``mcp``: added through the app's MCP server (M2-D18).
    source: TodoSource | None = None
    #: 1-3 when it is one of today's top 3 (S4.4, M4-D12); None otherwise.
    top3_rank: int | None = None

    @staticmethod
    def of(todo: Todo, today: date) -> "TodoView":
        return TodoView(
            id=str(todo.id),
            title=todo.title,
            notes=todo.notes,
            status=todo.status,
            priority=todo.priority,
            due_date=todo.due_date,
            overdue=todo.is_overdue(today),
            tags=tuple(t.value for t in todo.tags),
            links=todo.links,
            created_at=todo.created_at,
            completed_at=todo.completed_at,
            deleted=todo.is_deleted,
            version=todo.version,
            source=todo.source,
            top3_rank=todo.pin_rank if todo.pinned_on == today else None,
        )


class _Handler:
    def __init__(self, uow: UowFactory, clock: Clock, config: TodosConfig | None = None) -> None:
        self._uow = uow
        self._clock = clock
        self._config = config or TodosConfig()

    def _parse(self, text: str) -> QuickAdd:
        return parse_quick_add(
            text, today=self._clock.today(), jira_base_url=self._config.jira_base_url
        )

    def _day_bounds(self, day: date) -> tuple[datetime, datetime]:
        """``[start, end)`` of a day in the user's timezone."""
        start = datetime.combine(day, time.min, tzinfo=self._clock.user_timezone())
        return start, datetime.combine(day + timedelta(days=1), time.min, tzinfo=start.tzinfo)


# ------------------------------------------------------------------ quick add (TOD-FR-01)


@dataclass(frozen=True)
class ParsedTodo:
    """What a quick-add line would create (live preview in the UI)."""

    title: str
    priority: Priority
    tags: tuple[str, ...]
    due_date: date
    links: tuple[ExternalRef, ...]

    @staticmethod
    def of(parsed: QuickAdd) -> "ParsedTodo":
        return ParsedTodo(
            title=parsed.title,
            priority=parsed.priority,
            tags=tuple(t.value for t in parsed.tags),
            due_date=parsed.due_date,
            links=parsed.links,
        )


class ParseQuickAddHandler(_Handler):
    async def __call__(self, text: str) -> ParsedTodo:
        return ParsedTodo.of(self._parse(text))


class AddTodoHandler(_Handler):
    async def __call__(self, text: str, *, source: TodoSource | None = None) -> TodoView:
        parsed = self._parse(text)
        async with self._uow() as uow:
            order_key = key_between(await uow.todos.last_order_key(), None)  # end of list
            todo = Todo.add(parsed, order_key=order_key, at=self._clock.now(), source=source)
            await uow.todos.add(todo)
            await uow.commit()
        return TodoView.of(todo, self._clock.today())


# ------------------------------------------------------------------ changes (TOD-FR-03, 06)


@dataclass(frozen=True)
class EditTodo:
    todo_id: str
    title: str | None = None
    notes: str | None = None
    clear_notes: bool = False
    priority: Priority | None = None
    tags: tuple[str, ...] | None = None
    due_date: date | None = None
    expected_version: int | None = None


class EditTodoHandler(_Handler):
    async def __call__(self, cmd: EditTodo) -> TodoView:
        now, today = self._clock.now(), self._clock.today()
        async with self._uow() as uow:
            todo = await uow.todos.get(TodoId.parse(cmd.todo_id))
            todo.edit(
                at=now,
                title=cmd.title,
                notes=cmd.notes,
                clear_notes=cmd.clear_notes,
                priority=cmd.priority,
                tags=None if cmd.tags is None else tuple(Tag(t) for t in cmd.tags),
                jira_base_url=self._config.jira_base_url,
            )
            if cmd.due_date is not None:
                todo.reschedule(cmd.due_date, today=today, at=now)
            await uow.todos.save(todo, expected_version=cmd.expected_version)
            await uow.commit()
        return TodoView.of(todo, today)


class TodoAction(StrEnum):
    COMPLETE = "complete"
    REOPEN = "reopen"
    DROP = "drop"
    DELETE = "delete"
    RESTORE = "restore"


@dataclass(frozen=True)
class ChangeTodo:
    todo_id: str
    action: TodoAction
    expected_version: int | None = None


class ChangeTodoHandler(_Handler):
    """Complete, reopen, drop, delete (soft) or restore one todo."""

    async def __call__(self, cmd: ChangeTodo) -> TodoView:
        now = self._clock.now()
        async with self._uow() as uow:
            todo = await uow.todos.get(TodoId.parse(cmd.todo_id))
            match cmd.action:
                case TodoAction.COMPLETE:
                    todo.complete(now)
                case TodoAction.REOPEN:
                    todo.reopen(now)
                case TodoAction.DROP:
                    todo.drop(now)
                case TodoAction.DELETE:
                    todo.delete(now)
                case TodoAction.RESTORE:
                    todo.restore(now)
            await uow.todos.save(todo, expected_version=cmd.expected_version)
            await uow.commit()
        return TodoView.of(todo, self._clock.today())


@dataclass(frozen=True)
class MoveTodo:
    """Place a todo between two neighbours of the list as shown (either may be None)."""

    todo_id: str
    after_id: str | None = None
    before_id: str | None = None
    expected_version: int | None = None


class MoveTodoHandler(_Handler):
    async def __call__(self, cmd: MoveTodo) -> TodoView:
        async with self._uow() as uow:
            todo = await uow.todos.get(TodoId.parse(cmd.todo_id))
            after = await self._key_of(uow, cmd.after_id)
            before = await self._key_of(uow, cmd.before_id)
            if after is not None and before is not None and after >= before:
                raise InvariantViolation(
                    "the list changed since it was loaded: refresh and try again",
                    code="TODO_LIST_CHANGED",
                )
            todo.move(key_between(after, before), self._clock.now())
            await uow.todos.save(todo, expected_version=cmd.expected_version)
            await uow.commit()
        return TodoView.of(todo, self._clock.today())

    @staticmethod
    async def _key_of(uow: TodosUnitOfWork, todo_id: str | None) -> str | None:
        return None if todo_id is None else (await uow.todos.get(TodoId.parse(todo_id))).order_key


class MoveOverdueToTodayHandler(_Handler):
    """Carry every overdue todo over to today (TOD-FR-06). Returns how many moved."""

    async def __call__(self) -> int:
        now, today = self._clock.now(), self._clock.today()
        async with self._uow() as uow:
            overdue = [
                t for t in await uow.todos.open_due_on_or_before(today) if t.is_overdue(today)
            ]
            for todo in overdue:
                todo.reschedule(today, today=today, at=now)
                await uow.todos.save(todo)
            await uow.commit()
        return len(overdue)


# ------------------------------------------------------------------ queries (TOD-FR-02)


class TodoListView(StrEnum):
    TODAY = "today"
    UPCOMING = "upcoming"
    OVERDUE = "overdue"
    DONE = "done"


class ListTodosHandler(_Handler):
    async def __call__(self, view: TodoListView) -> list[TodoView]:
        today = self._clock.today()
        async with self._uow() as uow:
            match view:
                case TodoListView.TODAY:  # top 3 first (M4-D12), overdue (TOD-FR-06), today's
                    todos = await uow.todos.open_due_on_or_before(today)
                    todos.sort(key=lambda t: (t.pin_rank or 9) if t.pinned_on == today else 9)
                case TodoListView.OVERDUE:
                    todos = [
                        t
                        for t in await uow.todos.open_due_on_or_before(today)
                        if t.is_overdue(today)
                    ]
                case TodoListView.UPCOMING:
                    todos = await uow.todos.open_due_after(today)
                case TodoListView.DONE:  # done today
                    todos = await uow.todos.completed_between(*self._day_bounds(today))
        return [TodoView.of(t, today) for t in todos]


MAX_CANDIDATES = 5


class FindOpenTodoHandler(_Handler):
    """The one open todo whose id is ``reference``, or whose title contains it (case
    insensitive; an exact title wins). Used by the MCP server's ``todos_complete``."""

    async def __call__(self, reference: str) -> TodoView:
        text = " ".join(reference.split())
        if not text:
            raise NotFound("say which todo: its id or part of its title")
        today = self._clock.today()
        if _is_uuid(text):
            async with self._uow() as uow:
                todo = await uow.todos.get(TodoId.parse(text))
            return TodoView.of(todo, today)
        async with self._uow() as uow:
            open_todos = [
                *await uow.todos.open_due_on_or_before(today),
                *await uow.todos.open_due_after(today),
            ]
        needle = text.casefold()
        exact = [t for t in open_todos if t.title.casefold() == needle]
        found = exact or [t for t in open_todos if needle in t.title.casefold()]
        if not found:
            raise NotFound(f"no open todo matches {text!r}")
        if len(found) > 1:
            titles = "; ".join(f"{t.title} ({t.id})" for t in found[:MAX_CANDIDATES])
            raise InvariantViolation(
                f"{len(found)} open todos match {text!r}: {titles}. Use the id.",
                code="TODO_AMBIGUOUS",
            )
        return TodoView.of(found[0], today)


def _is_uuid(text: str) -> bool:
    try:
        uuid.UUID(text)
    except ValueError:
        return False
    return True


class GetTodoHandler(_Handler):
    async def __call__(self, todo_id: str) -> TodoView:
        async with self._uow() as uow:
            todo = await uow.todos.get(TodoId.parse(todo_id))
        return TodoView.of(todo, self._clock.today())


@dataclass(frozen=True)
class TodoSummary:
    """Counts for the tray, status bar and dashboard."""

    open_today: int
    overdue: int
    done_today: int


class SummarizeTodosHandler(_Handler):
    async def __call__(self) -> TodoSummary:
        today = self._clock.today()
        async with self._uow() as uow:
            open_todos = await uow.todos.open_due_on_or_before(today)
            done = await uow.todos.completed_between(*self._day_bounds(today))
        overdue = sum(t.is_overdue(today) for t in open_todos)
        return TodoSummary(
            open_today=len(open_todos) - overdue, overdue=overdue, done_today=len(done)
        )


class TodoQueriesHandler(_Handler):
    """Implements the ``TODOS`` facade (``api.py``): read-only lists for other modules,
    e.g. the daily review (S4.1)."""

    async def today_list(self, day: date) -> list[TodoView]:
        async with self._uow() as uow:
            todos = await uow.todos.open_due_on_or_before(day)
        return [TodoView.of(t, day) for t in todos]

    async def completed_between(self, start: datetime, end: datetime) -> list[TodoView]:
        today = self._clock.today()
        async with self._uow() as uow:
            todos = await uow.todos.completed_between(start, end)
        return [TodoView.of(t, today) for t in todos]

    async def created_between(self, start: datetime, end: datetime) -> list[TodoView]:
        today = self._clock.today()
        async with self._uow() as uow:
            todos = await uow.todos.created_between(start, end)
        return [TodoView.of(t, today) for t in todos]


@dataclass(frozen=True)
class AppliedChanges:
    """What a facade command changed; todos already done, dropped or deleted are skipped."""

    changed: list[str]
    skipped: list[str]


class TodoCommandsHandler(_Handler):
    """The ``TODOS`` facade's commands, for the daily review closing the day (S4.2, M4-D3)."""

    async def reschedule(self, ids: Sequence[str], due: date) -> AppliedChanges:
        now, today = self._clock.now(), self._clock.today()
        changed, skipped = [], []
        async with self._uow() as uow:
            for raw in ids:
                todo = await self._open_todo(uow, raw)
                if todo is None:
                    skipped.append(raw)
                    continue
                todo.reschedule(max(due, today), today=today, at=now)
                await uow.todos.save(todo)
                changed.append(raw)
            await uow.commit()
        return AppliedChanges(changed, skipped)

    async def drop(self, ids: Sequence[str]) -> AppliedChanges:
        now = self._clock.now()
        changed, skipped = [], []
        async with self._uow() as uow:
            for raw in ids:
                todo = await self._open_todo(uow, raw)
                if todo is None:
                    skipped.append(raw)
                    continue
                todo.drop(now)
                await uow.todos.save(todo)
                changed.append(raw)
            await uow.commit()
        return AppliedChanges(changed, skipped)

    async def pin(self, ids: Sequence[str], day: date) -> AppliedChanges:
        """Pin these todos as ``day``'s top 3, in this order; unpins that day's others."""
        now = self._clock.now()
        changed, skipped = [], []
        async with self._uow() as uow:
            keep = set(ids)
            for old in await uow.todos.pinned_on(day):
                if str(old.id) not in keep:
                    old.pin(None, None, now)
                    await uow.todos.save(old)
            for rank, raw in enumerate(ids[:3], start=1):
                todo = await self._open_todo(uow, raw)
                if todo is None:
                    skipped.append(raw)
                    continue
                todo.pin(day, rank, now)
                await uow.todos.save(todo)
                changed.append(raw)
            await uow.commit()
        return AppliedChanges(changed, skipped)

    async def add(self, title: str, due: date, priority: str = "medium") -> TodoView:
        """A plain todo (no quick-add parsing: the title is kept as typed)."""
        quick_add = QuickAdd(
            title=title, priority=Priority(priority), tags=(), due_date=due, links=()
        )
        async with self._uow() as uow:
            order_key = key_between(await uow.todos.last_order_key(), None)
            todo = Todo.add(quick_add, order_key=order_key, at=self._clock.now())
            await uow.todos.add(todo)
            await uow.commit()
        return TodoView.of(todo, self._clock.today())

    @staticmethod
    async def _open_todo(uow: TodosUnitOfWork, raw: str) -> Todo | None:
        try:
            todo = await uow.todos.get(TodoId.parse(raw))
        except (NotFound, InvalidValue):
            return None
        if todo.is_deleted or todo.status is not TodoStatus.OPEN:
            return None
        return todo


# ------------------------------------------------------------------ jobs

DELETED_RETENTION = timedelta(days=7)


class PurgeDeletedTodos(_Handler):
    """Job ``todos.purge_deleted`` (daily): deleted todos are kept a week, then removed."""

    async def __call__(self, timestamp: int) -> None:
        async with self._uow() as uow:
            await uow.todos.purge_deleted(self._clock.now() - DELETED_RETENTION)
            await uow.commit()
