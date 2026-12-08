import json
from datetime import UTC, datetime

import pytest

from work_assistant.shared_kernel.application.event_feed import (
    Heartbeat,
    Reset,
    StreamEvent,
    module_of,
)
from work_assistant.shared_kernel.infrastructure.commit_signal import CommitSignal
from work_assistant.shared_kernel.interface.events import format_sse


@pytest.mark.parametrize(
    ("event_type", "module"),
    [
        ("Bookmarks.BookmarkSaved", "bookmarks"),
        ("Todos.TodoCompleted", "todos"),
        ("StudyNotes.NoteAdded", "study_notes"),
        ("Agents.AgentRunStarted", "agents"),
    ],
)
def test_module_is_derived_from_the_event_context(event_type: str, module: str) -> None:
    assert module_of(event_type) == module


def test_domain_events_are_unnamed_messages_with_the_position_as_id() -> None:
    event = StreamEvent(
        position=42,
        event_type="Todos.TodoCompleted",
        occurred_at=datetime(2026, 12, 8, 15, 0, tzinfo=UTC),
        aggregate_id="t1",
        payload={"title": "Write specs"},
    )

    message = format_sse(event)

    lines = message.rstrip("\n").split("\n")
    assert lines[0] == "id: 42"
    assert not any(line.startswith("event:") for line in lines)
    assert message.endswith("\n\n")
    assert json.loads(lines[1].removeprefix("data: ")) == {
        "id": "42",
        "type": "Todos.TodoCompleted",
        "occurred_at": "2026-12-08T15:00:00Z",
        "module": "todos",
        "aggregate_id": "t1",
        "data": {"title": "Write specs"},
    }


def test_reset_and_heartbeat() -> None:
    assert format_sse(Reset(7)) == "id: 7\nevent: reset\ndata: {}\n\n"
    assert format_sse(Heartbeat()) == ": ping\n\n"


def test_commit_signal_notifies_until_unsubscribed_and_survives_bad_listeners() -> None:
    signal = CommitSignal()
    calls: list[str] = []

    def broken() -> None:
        raise RuntimeError("boom")

    signal.subscribe(broken)
    unsubscribe = signal.subscribe(lambda: calls.append("x"))

    signal.fire()
    unsubscribe()
    signal.fire()

    assert calls == ["x"]
