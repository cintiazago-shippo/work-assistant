from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import ClassVar

import pytest

from tests.support.events import NoteArchived, NoteWritten
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.values import Priority, Tag
from work_assistant.shared_kernel.infrastructure.event_bus import (
    EventHandlingFailed,
    InProcessEventBus,
)
from work_assistant.shared_kernel.infrastructure.event_registry import (
    EventRegistry,
    UnknownEventType,
)
from work_assistant.shared_kernel.infrastructure.outbox import retry_delay

NOW = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)


# ------------------------------------------------------------------ registry


def test_payload_round_trip_keeps_value_objects_and_ids() -> None:
    registry = EventRegistry()
    registry.register(NoteWritten)
    event = NoteWritten(
        aggregate_id="n1", occurred_at=NOW, text="hi", tag=Tag("Work"), priority=Priority.HIGH
    )

    payload = registry.to_payload(event)
    restored = registry.from_payload("Tests.NoteWritten", payload)

    assert payload["tag"] == {"value": "work"}
    assert payload["occurred_at"].endswith("Z")
    assert restored == event


def test_unknown_event_type_raises() -> None:
    with pytest.raises(UnknownEventType):
        EventRegistry().from_payload("Nope.Nothing", {})


def test_two_classes_cannot_share_an_event_type() -> None:
    @dataclass(frozen=True, kw_only=True)
    class Impostor(DomainEvent):
        event_type: ClassVar[str] = "Tests.NoteWritten"

    registry = EventRegistry()
    registry.register(NoteWritten)

    with pytest.raises(ValueError, match="already registered"):
        registry.register(Impostor)


def test_event_classes_must_define_event_type() -> None:
    @dataclass(frozen=True, kw_only=True)
    class Unnamed(DomainEvent):
        pass

    with pytest.raises(ValueError, match="event_type"):
        EventRegistry().register(Unnamed)


# ------------------------------------------------------------------ bus


async def test_handlers_receive_their_event_type_and_catch_all_receives_everything() -> None:
    bus = InProcessEventBus()
    written: list[DomainEvent] = []
    everything: list[DomainEvent] = []

    async def on_written(e: NoteWritten) -> None:
        written.append(e)

    async def on_any(e: DomainEvent) -> None:
        everything.append(e)

    bus.subscribe(NoteWritten, on_written)
    bus.subscribe_all(on_any)

    first = NoteWritten(aggregate_id="n1", occurred_at=NOW, text="a")
    second = NoteArchived(aggregate_id="n1", occurred_at=NOW)
    await bus.publish(first)
    await bus.publish(second)

    assert written == [first]
    assert everything == [first, second]


async def test_base_class_subscribers_receive_subclass_events() -> None:
    bus = InProcessEventBus()
    seen: list[DomainEvent] = []

    async def on_domain_event(e: DomainEvent) -> None:
        seen.append(e)

    bus.subscribe(DomainEvent, on_domain_event)
    await bus.publish(NoteArchived(aggregate_id="n1", occurred_at=NOW))

    assert len(seen) == 1


async def test_a_failing_handler_does_not_stop_the_others_and_failure_is_reported() -> None:
    bus = InProcessEventBus()
    ran: list[str] = []

    async def broken(_e: NoteArchived) -> None:
        raise RuntimeError("boom")

    async def healthy(_e: NoteArchived) -> None:
        ran.append("healthy")

    bus.subscribe(NoteArchived, broken)
    bus.subscribe(NoteArchived, healthy)

    with pytest.raises(EventHandlingFailed):
        await bus.publish(NoteArchived(aggregate_id="n1", occurred_at=NOW))
    assert ran == ["healthy"]


# ------------------------------------------------------------------ retry policy


@pytest.mark.parametrize(
    ("attempts", "seconds"), [(1, 1), (2, 2), (3, 4), (5, 16), (9, 256), (10, 300), (20, 300)]
)
def test_retry_delay_is_exponential_and_capped(attempts: int, seconds: int) -> None:
    assert retry_delay(attempts) == timedelta(seconds=seconds)
