"""Todos use cases with an in-memory unit of work (TOD-FR-01..03, 06)."""

from datetime import UTC, date, datetime, timedelta
from types import TracebackType
from typing import Any, Self

import pytest

from work_assistant.modules.todos.application.ports import TodoRepository
from work_assistant.modules.todos.application.use_cases import (
    AddTodoHandler,
    ChangeTodo,
    ChangeTodoHandler,
    EditTodo,
    EditTodoHandler,
    FindOpenTodoHandler,
    GetTodoHandler,
    ListTodosHandler,
    MoveOverdueToTodayHandler,
    MoveTodo,
    MoveTodoHandler,
    ParseQuickAddHandler,
    PurgeDeletedTodos,
    SummarizeTodosHandler,
    TodoAction,
    TodoCommandsHandler,
    TodoListView,
    TodosConfig,
)
from work_assistant.modules.todos.domain.todo import Todo, TodoAdded, TodoId, TodoSource, TodoStatus
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import (
    ConcurrencyConflict,
    InvariantViolation,
    NotFound,
)
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.testing import FixedClock

# Tuesday 2026-12-08, 12:00 in São Paulo.
NOW = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)
TODAY = date(2026, 12, 8)
CONFIG = TodosConfig(jira_base_url="https://shippo.atlassian.net")


class FakeRepository:
    def __init__(self, uow: "FakeUow") -> None:
        self._uow = uow

    @property
    def _live(self) -> list[Todo]:
        """Like the real repository, loaded todos are tracked by the unit of work."""
        live = [t for t in self._uow.store.values() if not t.is_deleted]
        for todo in live:
            self._uow.track(todo)
        return live

    async def add(self, todo: Todo) -> None:
        todo.version = 1
        self._uow.store[todo.id] = todo
        self._uow.track(todo)

    async def get(self, todo_id: TodoId) -> Todo:
        try:
            todo = self._uow.store[todo_id]
        except KeyError:
            raise NotFound(str(todo_id)) from None
        self._uow.track(todo)
        return todo

    async def save(self, todo: Todo, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != todo.version:
            raise ConcurrencyConflict("stale")
        if todo.pending_events:
            todo.version += 1

    async def open_due_on_or_before(self, day: date) -> list[Todo]:
        found = [t for t in self._live if t.status is TodoStatus.OPEN and t.due_date <= day]
        return sorted(found, key=lambda t: (t.due_date, t.order_key))

    async def pinned_on(self, day: date) -> list[Todo]:
        found = [t for t in self._live if t.pinned_on == day]
        return sorted(found, key=lambda t: t.pin_rank or 0)

    async def open_due_after(self, day: date) -> list[Todo]:
        found = [t for t in self._live if t.status is TodoStatus.OPEN and t.due_date > day]
        return sorted(found, key=lambda t: (t.due_date, t.order_key))

    async def completed_between(self, start: datetime, end: datetime) -> list[Todo]:
        found = [
            t for t in self._live if t.completed_at is not None and start <= t.completed_at < end
        ]
        return sorted(found, key=lambda t: t.completed_at or start, reverse=True)

    async def created_between(self, start: datetime, end: datetime) -> list[Todo]:
        return sorted(
            (t for t in self._live if start <= t.created_at < end), key=lambda t: t.created_at
        )

    async def last_order_key(self) -> str | None:
        return max((t.order_key for t in self._uow.store.values()), default=None)

    async def purge_deleted(self, before: datetime) -> int:
        old = [i for i, t in self._uow.store.items() if t.deleted_at and t.deleted_at < before]
        for todo_id in old:
            del self._uow.store[todo_id]
        return len(old)


class FakeUow:
    def __init__(self) -> None:
        self.store: dict[TodoId, Todo] = {}
        self.committed_events: list[DomainEvent] = []
        self._tracked: list[AggregateRoot[Any]] = []

    async def __aenter__(self) -> Self:
        self._tracked = []
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._tracked = []

    @property
    def todos(self) -> TodoRepository:
        return FakeRepository(self)

    def track(self, aggregate: AggregateRoot[Any]) -> None:
        if aggregate not in self._tracked:
            self._tracked.append(aggregate)

    def publish(self, event: DomainEvent) -> None:
        self.committed_events.append(event)

    async def commit(self) -> None:
        for aggregate in self._tracked:
            self.committed_events.extend(aggregate.pull_events())

    async def rollback(self) -> None:
        pass


class Todos:
    """The use cases wired to one fake store and a clock that can move."""

    def __init__(self) -> None:
        self.uow = FakeUow()
        self.clock = FixedClock(NOW)

        def deps() -> tuple[Any, FixedClock, TodosConfig]:
            return (lambda: self.uow), self.clock, CONFIG

        self.parse = ParseQuickAddHandler(*deps())
        self.add = AddTodoHandler(*deps())
        self.edit = EditTodoHandler(*deps())
        self.change = ChangeTodoHandler(*deps())
        self.move = MoveTodoHandler(*deps())
        self.move_overdue = MoveOverdueToTodayHandler(*deps())
        self.list = ListTodosHandler(*deps())
        self.get = GetTodoHandler(*deps())
        self.find = FindOpenTodoHandler(*deps())
        self.summary = SummarizeTodosHandler(*deps())
        self.purge = PurgeDeletedTodos(*deps())
        self.commands = TodoCommandsHandler(*deps())

    async def titles(self, view: TodoListView = TodoListView.TODAY) -> list[str]:
        return [t.title for t in await self.list(view)]


@pytest.fixture
def todos() -> Todos:
    return Todos()


async def test_tod_fr_01_add_parses_and_links_jira(todos: Todos) -> None:
    added = await todos.add("Review CET-88 !high @tomorrow")

    assert (added.title, added.priority, added.due_date) == (
        "Review CET-88",
        "high",
        date(2026, 12, 9),
    )
    assert added.links[0].url == "https://shippo.atlassian.net/browse/CET-88"
    assert await todos.get(added.id) == added
    assert [e.event_type for e in todos.uow.committed_events] == ["Todos.TodoAdded"]


async def test_tod_fr_01_parse_previews_without_creating(todos: Todos) -> None:
    preview = await todos.parse("Read #study @fri")

    assert (preview.title, preview.tags, preview.due_date) == (
        "Read",
        ("study",),
        date(2026, 12, 11),
    )
    assert todos.uow.store == {}


async def test_new_todos_go_to_the_end_of_the_list(todos: Todos) -> None:
    for title in ("one", "two", "three"):
        await todos.add(title)

    assert await todos.titles() == ["one", "two", "three"]


async def test_tod_fr_02_views(todos: Todos) -> None:
    await todos.add("today")
    await todos.add("later @fri")
    done = await todos.add("done")
    await todos.change(ChangeTodo(done.id, TodoAction.COMPLETE))
    todos.clock.advance(timedelta(days=1))  # Wednesday: yesterday's open todo is overdue
    await todos.add("wednesday")

    assert await todos.titles(TodoListView.TODAY) == ["today", "wednesday"]
    assert [t.overdue for t in await todos.list(TodoListView.TODAY)] == [True, False]
    assert await todos.titles(TodoListView.OVERDUE) == ["today"]
    assert await todos.titles(TodoListView.UPCOMING) == ["later"]
    assert await todos.titles(TodoListView.DONE) == []  # it was done yesterday

    summary = await todos.summary()
    assert (summary.open_today, summary.overdue, summary.done_today) == (1, 1, 0)


async def test_tod_fr_02_done_today_uses_the_users_timezone(todos: Todos) -> None:
    todo = await todos.add("late night")
    todos.clock.set(datetime(2026, 12, 9, 2, 30, tzinfo=UTC))  # 23:30 Tuesday in São Paulo
    await todos.change(ChangeTodo(todo.id, TodoAction.COMPLETE))

    assert await todos.titles(TodoListView.DONE) == ["late night"]


async def test_tod_fr_03_check_uncheck_and_undo_delete(todos: Todos) -> None:
    first = await todos.add("first")
    await todos.add("second")

    checked = await todos.change(ChangeTodo(first.id, TodoAction.COMPLETE))
    assert checked.status is TodoStatus.DONE
    assert await todos.titles() == ["second"]
    await todos.change(ChangeTodo(first.id, TodoAction.REOPEN))

    await todos.change(ChangeTodo(first.id, TodoAction.DELETE))
    assert await todos.titles() == ["second"]
    restored = await todos.change(ChangeTodo(first.id, TodoAction.RESTORE))
    assert not restored.deleted
    assert await todos.titles() == ["first", "second"]  # back at its position


async def test_tod_fr_03_edit_with_if_match(todos: Todos) -> None:
    todo = await todos.add("Write")

    edited = await todos.edit(
        EditTodo(
            todo.id, title="Write CET-1", notes="n", due_date=date(2026, 12, 10), expected_version=1
        )
    )
    assert (edited.title, edited.notes, edited.due_date, edited.version) == (
        "Write CET-1",
        "n",
        date(2026, 12, 10),
        2,
    )
    assert edited.links[0].key == "CET-1"
    with pytest.raises(ConcurrencyConflict):
        await todos.edit(EditTodo(todo.id, title="Again", expected_version=1))


async def test_tod_fr_03_move_between_neighbours(todos: Todos) -> None:
    a, b, c = [await todos.add(t) for t in ("a", "b", "c")]

    await todos.move(MoveTodo(c.id, after_id=a.id, before_id=b.id))
    assert await todos.titles() == ["a", "c", "b"]
    await todos.move(MoveTodo(a.id, after_id=b.id))
    assert await todos.titles() == ["c", "b", "a"]
    await todos.move(MoveTodo(a.id, before_id=c.id))
    assert await todos.titles() == ["a", "c", "b"]


async def test_moving_with_stale_neighbours_asks_to_refresh(todos: Todos) -> None:
    a, b, c = [await todos.add(t) for t in ("a", "b", "c")]

    with pytest.raises(InvariantViolation) as error:
        await todos.move(MoveTodo(a.id, after_id=c.id, before_id=b.id))
    assert error.value.code == "TODO_LIST_CHANGED"


async def test_tod_fr_06_move_overdue_to_today(todos: Todos) -> None:
    await todos.add("old one")
    await todos.add("old two")
    todos.clock.advance(timedelta(days=2))
    await todos.add("new")

    assert await todos.move_overdue() == 2
    today = await todos.list(TodoListView.TODAY)
    assert {t.title for t in today} == {"old one", "old two", "new"}
    assert not any(t.overdue for t in today)
    rescheduled = [e for e in todos.uow.committed_events if e.event_type == "Todos.TodoRescheduled"]
    assert len(rescheduled) == 2


async def test_tod_fr_06_drop_an_overdue_todo(todos: Todos) -> None:
    todo = await todos.add("maybe")
    todos.clock.advance(timedelta(days=1))

    await todos.change(ChangeTodo(todo.id, TodoAction.DROP))

    assert await todos.titles(TodoListView.OVERDUE) == []


async def test_deleted_todos_are_purged_after_a_week(todos: Todos) -> None:
    old = await todos.add("old")
    await todos.change(ChangeTodo(old.id, TodoAction.DELETE))
    todos.clock.advance(timedelta(days=8))
    recent = await todos.add("recent")
    await todos.change(ChangeTodo(recent.id, TodoAction.DELETE))

    await todos.purge(timestamp=0)

    assert set(todos.uow.store) == {TodoId.parse(recent.id)}


# ------------------------------------------------------------------ MCP (TOD-FR-09, M2-D18)


async def test_tod_fr_09_a_todo_added_over_mcp_keeps_its_source(todos: Todos) -> None:
    added = await todos.add("Review CET-88 @tomorrow", source=TodoSource.MCP)

    assert added.source is TodoSource.MCP
    [event] = todos.uow.committed_events
    assert isinstance(event, TodoAdded)
    assert event.source is TodoSource.MCP
    assert event.activity().metadata == {"source": "mcp"}
    assert (await todos.add("Typed in the app")).source is None


async def test_tod_fr_09_find_open_todo_by_id_exact_or_partial_title(todos: Todos) -> None:
    review = await todos.add("Review CET-88")
    await todos.add("Review CET-88 follow-up @tomorrow")
    deploy = await todos.add("Deploy the api")

    assert (await todos.find(review.id)).id == review.id
    assert (await todos.find("review cet-88")).id == review.id  # exact title wins
    assert (await todos.find("  deploy  ")).id == deploy.id
    with pytest.raises(InvariantViolation, match="2 open todos match 'Review'") as ambiguous:
        await todos.find("Review")
    assert ambiguous.value.code == "TODO_AMBIGUOUS"
    with pytest.raises(NotFound):
        await todos.find("nothing like this")

    await todos.change(ChangeTodo(deploy.id, TodoAction.COMPLETE))
    with pytest.raises(NotFound):  # only open todos
        await todos.find("deploy")


async def test_m4_d12_top3_pins_show_first_on_their_day(todos: Todos) -> None:
    a = await todos.add("A")
    b = await todos.add("B")
    c = await todos.add("C")
    old = await todos.add("Old")
    await todos.commands.pin([old.id], TODAY)

    changes = await todos.commands.pin([c.id, a.id, "missing"], TODAY)

    assert changes.skipped == ["missing"]
    view = await todos.list(TodoListView.TODAY)
    assert [(t.title, t.top3_rank) for t in view] == [
        ("C", 1),
        ("A", 2),
        ("B", None),
        ("Old", None),
    ]
    assert b.top3_rank is None
    await todos.commands.pin([a.id], TODAY + timedelta(days=1))  # another day: no mark today
    assert [t.top3_rank for t in await todos.list(TodoListView.TODAY)][:2] == [1, None]
