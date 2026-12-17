"""Todo aggregate rules (F7, specs/03-domain-model.md §3)."""

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

import pytest

from work_assistant.modules.todos.domain.quick_add import parse_quick_add
from work_assistant.modules.todos.domain.todo import (
    Todo,
    TodoAdded,
    TodoCompleted,
    TodoDeleted,
    TodoDropped,
    TodoEdited,
    TodoPinned,
    TodoReopened,
    TodoRescheduled,
    TodoRestored,
    TodoStatus,
)
from work_assistant.shared_kernel.domain.activity import ActivityEvent
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.values import ExternalSystem, Priority, Tag, WorkItemRef

TODAY = date(2026, 12, 8)
NOW = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)
LATER = NOW + timedelta(minutes=5)


def new_todo(text: str = "Write the plan") -> Todo:
    todo = Todo.add(parse_quick_add(text, today=TODAY), order_key="a0", at=NOW)
    todo.pull_events()
    return todo


def test_adding_records_an_activity_event() -> None:
    todo = Todo.add(parse_quick_add("Ship it !high", today=TODAY), order_key="a0", at=NOW)

    [event] = todo.pull_events()
    assert isinstance(event, TodoAdded)
    assert isinstance(event, ActivityEvent)
    record = event.activity()
    assert record.kind == "todos.todo_added"
    assert record.item == WorkItemRef("todos", "todo", str(todo.id))
    assert record.summary == "Added Ship it"


def test_tod_fr_03_complete_and_reopen() -> None:
    todo = new_todo()

    todo.complete(LATER)
    todo.complete(LATER)  # already done: nothing new

    assert (todo.status, todo.completed_at) == (TodoStatus.DONE, LATER)
    [done] = todo.pull_events()
    assert isinstance(done, TodoCompleted)
    assert done.activity().kind == "todos.todo_completed"
    assert done.activity().metadata == {"priority": "medium", "due_date": "2026-12-08"}

    todo.reopen(LATER)
    assert (todo.status, todo.completed_at) == (TodoStatus.OPEN, None)
    [reopened] = todo.pull_events()
    assert isinstance(reopened, TodoReopened)


def test_completed_at_is_set_exactly_when_done() -> None:
    todo = new_todo()
    with pytest.raises(InvariantViolation, match="completed_at"):
        Todo(
            todo.id,
            title="x",
            notes=None,
            status=TodoStatus.DONE,
            priority=Priority.LOW,
            due_date=TODAY,
            order_key="a0",
            tags=(),
            links=(),
            created_at=NOW,
            completed_at=None,
        )


def test_tod_fr_06_drop_an_open_todo_but_not_a_done_one() -> None:
    todo = new_todo()
    todo.drop(LATER)
    assert todo.status is TodoStatus.DROPPED
    assert [type(e) for e in todo.pull_events()] == [TodoDropped]

    done = new_todo()
    done.complete(LATER)
    with pytest.raises(InvariantViolation, match="reopen"):
        done.drop(LATER)


def test_tod_fr_06_reschedule_and_overdue() -> None:
    todo = new_todo()
    assert not todo.is_overdue(TODAY)
    assert todo.is_overdue(TODAY + timedelta(days=1))

    todo.reschedule(TODAY + timedelta(days=2), today=TODAY, at=LATER)

    [event] = todo.pull_events()
    assert isinstance(event, TodoRescheduled)
    assert (event.from_date, event.to_date) == (TODAY, TODAY + timedelta(days=2))
    with pytest.raises(InvalidValue, match="past"):
        todo.reschedule(TODAY - timedelta(days=1), today=TODAY, at=LATER)


def test_tod_fr_03_delete_and_restore() -> None:
    todo = new_todo()
    todo.delete(LATER)

    assert todo.is_deleted
    with pytest.raises(InvariantViolation, match="restore it first"):
        todo.complete(LATER)

    todo.restore(LATER)
    assert not todo.is_deleted
    assert [type(e) for e in todo.pull_events()] == [TodoDeleted, TodoRestored]


def test_editing_the_title_finds_links_again() -> None:
    todo = new_todo("Review CET-1")

    todo.edit(at=LATER, title="Review CET-2 and https://github.com/o/r/pull/3")

    assert todo.title == "Review CET-2 and o/r#3"
    assert [(r.system, r.key) for r in todo.links] == [
        (ExternalSystem.JIRA, "CET-2"),
        (ExternalSystem.GITHUB, "o/r#3"),
    ]
    assert [type(e) for e in todo.pull_events()] == [TodoEdited]


def test_edit_notes_priority_and_tags_only_when_they_change() -> None:
    todo = new_todo()

    todo.edit(at=LATER, title="Write the plan", priority=Priority.MEDIUM, tags=())
    assert todo.pull_events() == []

    todo.edit(at=LATER, notes="  details  ", priority=Priority.URGENT, tags=(Tag("A"), Tag("a")))
    assert (todo.notes, todo.priority, todo.tags) == ("details", Priority.URGENT, (Tag("a"),))

    todo.edit(at=LATER, clear_notes=True)
    assert todo.notes is None
    assert len(todo.pull_events()) == 2


@pytest.mark.parametrize("title", ["", "  ", "x" * 501])
def test_invalid_titles_are_rejected(title: str) -> None:
    with pytest.raises(InvalidValue):
        new_todo().edit(at=LATER, title=title)


def test_at_most_ten_tags() -> None:
    with pytest.raises(InvalidValue, match="10 tags"):
        new_todo().edit(at=LATER, tags=tuple(Tag(f"t{i}") for i in range(11)))


# ---------------------------------------------------------------- top 3 pins (M4-D12, S4.4)


def test_m4_d12_pin_and_clear_on_done_drop_and_reschedule() -> None:
    tomorrow = TODAY + timedelta(days=1)
    clears: list[Callable[[Todo], None]] = [
        lambda t: t.complete(LATER),
        lambda t: t.drop(LATER),
        lambda t: t.reschedule(TODAY + timedelta(days=3), today=TODAY, at=LATER),
    ]
    for clear in clears:
        todo = new_todo()
        todo.pin(tomorrow, 2, NOW)
        assert (todo.pinned_on, todo.pin_rank) == (tomorrow, 2)
        assert [type(e) for e in todo.pull_events()] == [TodoPinned]
        clear(todo)
        assert (todo.pinned_on, todo.pin_rank) == (None, None)


def test_a_pin_needs_a_rank_from_1_to_3() -> None:
    todo = new_todo()
    with pytest.raises(InvalidValue):
        todo.pin(TODAY, 4, NOW)
    todo.pin(TODAY, 1, NOW)
    todo.pin(TODAY, 1, NOW)  # unchanged: no event
    todo.pin(None, 3, NOW)
    assert (todo.pinned_on, todo.pin_rank) == (None, None)
    assert len(todo.pull_events()) == 2
