"""Unit of work + transactional outbox + dispatcher against real Postgres."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from tests.support.events import Note, NoteArchived, NoteId, NoteWritten
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_bus import InProcessEventBus
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.outbox import (
    MAX_ATTEMPTS,
    OutboxDispatcher,
    outbox,
)
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork

NOW = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)


@pytest.fixture
def registry() -> EventRegistry:
    r = EventRegistry()
    r.register(NoteWritten, NoteArchived)
    return r


async def outbox_rows(db: Database) -> list[dict[str, object]]:
    async with db.session() as s:
        result = await s.execute(select(outbox).order_by(outbox.c.position))
        return [dict(r) for r in result.mappings()]


async def save(db: Database, registry: EventRegistry, *notes: Note) -> None:
    async with SqlAlchemyUnitOfWork(db, registry) as uow:
        for note in notes:
            uow.track(note)
        await uow.commit()


# ------------------------------------------------------------------ unit of work


async def test_commit_writes_events_to_outbox_in_order(
    db: Database, registry: EventRegistry
) -> None:
    note = Note(NoteId.new())
    note.write("first", NOW)
    note.archive(NOW)

    await save(db, registry, note)

    rows = await outbox_rows(db)
    assert [r["event_type"] for r in rows] == ["Tests.NoteWritten", "Tests.NoteArchived"]
    assert rows[0]["payload"]["text"] == "first"  # type: ignore[index]
    assert rows[0]["dispatched_at"] is None
    assert note.pending_events == ()


async def test_leaving_without_commit_writes_nothing(db: Database, registry: EventRegistry) -> None:
    note = Note(NoteId.new())
    note.write("x", NOW)

    async with SqlAlchemyUnitOfWork(db, registry) as uow:
        uow.track(note)

    assert await outbox_rows(db) == []
    assert len(note.pending_events) == 1  # still pending: nothing was persisted


async def test_exception_inside_block_rolls_back(db: Database, registry: EventRegistry) -> None:
    note = Note(NoteId.new())
    note.write("x", NOW)

    async def failing_use_case() -> None:
        async with SqlAlchemyUnitOfWork(db, registry) as uow:
            uow.track(note)
            raise RuntimeError("use case failed")

    with pytest.raises(RuntimeError):
        await failing_use_case()

    assert await outbox_rows(db) == []


async def test_on_committed_is_called_only_when_events_were_written(
    db: Database, registry: EventRegistry
) -> None:
    calls: list[str] = []
    note = Note(NoteId.new())

    async with SqlAlchemyUnitOfWork(db, registry, on_committed=lambda: calls.append("x")) as uow:
        uow.track(note)
        await uow.commit()
    assert calls == []

    note.write("y", NOW)
    async with SqlAlchemyUnitOfWork(db, registry, on_committed=lambda: calls.append("x")) as uow:
        uow.track(note)
        await uow.commit()
    assert calls == ["x"]


# ------------------------------------------------------------------ dispatcher


async def test_dispatcher_publishes_pending_events_once_and_in_order(
    db: Database, registry: EventRegistry
) -> None:
    bus = InProcessEventBus()
    received: list[DomainEvent] = []

    async def collect(e: DomainEvent) -> None:
        received.append(e)

    bus.subscribe_all(collect)
    a, b = Note(NoteId.new()), Note(NoteId.new())
    a.write("a1", NOW)
    b.write("b1", NOW)
    a.archive(NOW)
    await save(db, registry, a, b)
    dispatcher = OutboxDispatcher(db, registry, bus)

    assert await dispatcher.dispatch_pending(NOW) == 3
    assert await dispatcher.dispatch_pending(NOW) == 0

    assert [type(e).__name__ for e in received] == ["NoteWritten", "NoteArchived", "NoteWritten"]
    assert all(r["dispatched_at"] == NOW for r in await outbox_rows(db))


async def test_failed_events_are_retried_after_backoff(
    db: Database, registry: EventRegistry
) -> None:
    bus = InProcessEventBus()
    healthy = False
    delivered: list[NoteWritten] = []

    async def flaky(e: NoteWritten) -> None:
        if not healthy:
            raise RuntimeError("downstream not ready")
        delivered.append(e)

    bus.subscribe(NoteWritten, flaky)
    note = Note(NoteId.new())
    note.write("x", NOW)
    await save(db, registry, note)
    dispatcher = OutboxDispatcher(db, registry, bus)

    assert await dispatcher.dispatch_pending(NOW) == 0
    [row] = await outbox_rows(db)
    assert row["attempts"] == 1
    assert "downstream not ready" in str(row["last_error"])
    assert row["next_attempt_at"] == NOW + timedelta(seconds=1)

    healthy = True
    assert await dispatcher.dispatch_pending(NOW) == 0  # still in backoff
    assert await dispatcher.dispatch_pending(NOW + timedelta(seconds=1)) == 1
    assert len(delivered) == 1


async def test_events_stop_retrying_after_max_attempts(
    db: Database, registry: EventRegistry
) -> None:
    bus = InProcessEventBus()

    async def always_fails(_e: NoteWritten) -> None:
        raise RuntimeError("permanent")

    bus.subscribe(NoteWritten, always_fails)
    note = Note(NoteId.new())
    note.write("x", NOW)
    await save(db, registry, note)
    dispatcher = OutboxDispatcher(db, registry, bus)

    later = NOW
    for _ in range(MAX_ATTEMPTS + 3):
        await dispatcher.dispatch_pending(later)
        later += timedelta(minutes=10)

    [row] = await outbox_rows(db)
    assert row["attempts"] == MAX_ATTEMPTS
    assert row["dispatched_at"] is None


async def test_unknown_event_types_are_recorded_not_lost(
    db: Database, registry: EventRegistry
) -> None:
    note = Note(NoteId.new())
    note.write("x", NOW)
    await save(db, registry, note)
    dispatcher = OutboxDispatcher(db, EventRegistry(), InProcessEventBus())  # module disabled

    assert await dispatcher.dispatch_pending(NOW) == 0

    [row] = await outbox_rows(db)
    assert row["last_error"] == "unknown event type"
    assert row["dispatched_at"] is None


async def test_concurrent_dispatchers_publish_each_event_once(
    db: Database, registry: EventRegistry
) -> None:
    bus = InProcessEventBus()
    seen: list[str] = []

    async def collect(e: DomainEvent) -> None:
        await asyncio.sleep(0.01)
        seen.append(str(e.event_id))

    bus.subscribe_all(collect)
    notes = []
    for i in range(20):
        n = Note(NoteId.new())
        n.write(f"n{i}", NOW)
        notes.append(n)
    await save(db, registry, *notes)
    first = OutboxDispatcher(db, registry, bus, batch_size=5)
    second = OutboxDispatcher(db, registry, bus, batch_size=5)

    for _ in range(5):
        await asyncio.gather(first.dispatch_pending(NOW), second.dispatch_pending(NOW))

    assert len(seen) == 20
    assert len(set(seen)) == 20


async def test_background_loop_dispatches_soon_after_notify(
    db: Database, registry: EventRegistry
) -> None:
    bus = InProcessEventBus()
    got = asyncio.Event()

    async def on_written(_e: NoteWritten) -> None:
        got.set()

    bus.subscribe(NoteWritten, on_written)
    dispatcher = OutboxDispatcher(db, registry, bus, poll_interval=30)
    dispatcher.start()
    try:
        note = Note(NoteId.new())
        note.write("x", datetime.now(UTC))
        async with SqlAlchemyUnitOfWork(db, registry, on_committed=dispatcher.notify) as uow:
            uow.track(note)
            await uow.commit()
        await asyncio.wait_for(got.wait(), timeout=5)  # far less than the 30 s poll
    finally:
        await dispatcher.stop()
