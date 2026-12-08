from dataclasses import dataclass
from datetime import UTC, datetime
from typing import ClassVar, Protocol

import pytest

from work_assistant.shared_kernel.application.facades import (
    FacadeKey,
    FacadeNotAvailable,
    FacadeRegistry,
)
from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityRecord
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.values import WorkItemRef

ITEM = WorkItemRef("todos", "todo", "todo_1")


@pytest.mark.parametrize("kind", ["todos.todo_completed", "a.b", "study_notes.note_added"])
def test_activity_kinds_are_module_dot_what_happened(kind: str) -> None:
    assert ActivityRecord(kind=kind, item=ITEM, summary="Did it").kind == kind


@pytest.mark.parametrize("kind", ["todo_completed", "Todos.TodoCompleted", "todos.", "a.b.c"])
def test_invalid_activity_kinds_are_rejected(kind: str) -> None:
    with pytest.raises(InvalidValue, match=r"module\.what_happened"):
        ActivityRecord(kind=kind, item=ITEM, summary="Did it")


def test_activity_needs_a_summary() -> None:
    with pytest.raises(InvalidValue, match="summary"):
        ActivityRecord(kind="todos.todo_completed", item=ITEM, summary="  ")


def test_an_activity_event_must_describe_itself() -> None:
    @dataclass(frozen=True, kw_only=True)
    class Forgetful(ActivityEvent):
        event_type: ClassVar[str] = "Test.Forgetful"

    with pytest.raises(TypeError, match="abstract"):
        Forgetful(aggregate_id="x", occurred_at=datetime.now(UTC))  # type: ignore[abstract]


class Greeter(Protocol):
    def greet(self) -> str: ...


class English:
    def greet(self) -> str:
        return "hello"


GREETER = FacadeKey[Greeter]("test.greeter")


def test_facades_are_found_by_their_protocol() -> None:
    registry = FacadeRegistry()
    registry.register(GREETER, English())

    assert registry.get(GREETER).greet() == "hello"


def test_a_facade_is_registered_once() -> None:
    registry = FacadeRegistry()
    registry.register(GREETER, English())

    with pytest.raises(ValueError, match="already registered"):
        registry.register(GREETER, English())


def test_missing_facades_say_which_one() -> None:
    with pytest.raises(FacadeNotAvailable, match=r"'test\.greeter' is not available"):
        FacadeRegistry().get(GREETER)
