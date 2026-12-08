"""App-wide event stream for the UI, read from the outbox (specs/05 §SSE).

Every committed domain event is streamed, in ``position`` order, with the position as the
event id. A client that reconnects with ``Last-Event-ID`` gets everything it missed. If
what it missed was already pruned, it gets a ``reset`` and must reload its data.

Ordering: positions are assigned at insert, but transactions can commit out of order. A
row is only sent once every transaction that started before it has finished (its
``txid`` is below the oldest running transaction), so lower positions are never skipped.
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from work_assistant.shared_kernel.application.event_feed import (
    Heartbeat,
    Reset,
    StreamEvent,
    StreamItem,
)
from work_assistant.shared_kernel.infrastructure.commit_signal import CommitSignal
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.outbox import outbox, outbox_watermark

_SAFE_HORIZON = text("(pg_snapshot_xmin(pg_current_snapshot())::text)::bigint")


class EventStream:
    """``EventFeed`` implementation on the outbox table."""

    def __init__(
        self,
        db: Database,
        signal: CommitSignal,
        *,
        poll_interval: float = 2.0,
        heartbeat_interval: float = 15.0,
        batch_size: int = 500,
    ) -> None:
        self._db = db
        self._signal = signal
        self._poll_interval = poll_interval
        self._heartbeat_interval = heartbeat_interval
        self._batch_size = batch_size
        self._closed = False

    def close(self) -> None:
        """End every open subscription (called when the server is shutting down)."""
        self._closed = True
        self._signal.fire()  # wakes waiting subscribers so they see the flag

    # ------------------------------------------------------------------ queries

    async def latest_position(self) -> int:
        async with self._db.engine.connect() as conn:
            value = await conn.scalar(
                select(func.coalesce(func.max(outbox.c.position), 0)).where(
                    outbox.c.txid < _SAFE_HORIZON
                )
            )
        return int(value or 0)

    async def pruned_through(self) -> int:
        async with self._db.engine.connect() as conn:
            value = await conn.scalar(select(outbox_watermark.c.pruned_through))
        return int(value or 0)

    async def events_after(self, position: int) -> list[StreamEvent]:
        """Committed events after ``position``, oldest first, up to the safe horizon."""
        async with self._db.engine.connect() as conn:
            rows = await conn.execute(
                select(
                    outbox.c.position,
                    outbox.c.event_type,
                    outbox.c.occurred_at,
                    outbox.c.aggregate_id,
                    outbox.c.payload,
                )
                .where(outbox.c.position > position, outbox.c.txid < _SAFE_HORIZON)
                .order_by(outbox.c.position)
                .limit(self._batch_size)
            )
            return [
                StreamEvent(r.position, r.event_type, r.occurred_at, r.aggregate_id, r.payload)
                for r in rows
            ]

    # ------------------------------------------------------------------ subscription

    async def subscribe(self, last_event_id: int | None) -> AsyncIterator[StreamItem]:
        """Yields events after ``last_event_id`` (or only new ones if None) until ``close()``.

        Yields a ``Heartbeat`` when idle so callers can detect closed connections.
        """
        wakeup = asyncio.Event()
        unsubscribe = self._signal.subscribe(wakeup.set)
        try:
            if last_event_id is None:
                cursor = await self.latest_position()
            else:
                cursor = last_event_id
                pruned = await self.pruned_through()
                if cursor < pruned:
                    yield Reset(pruned)
                    cursor = max(cursor, pruned)

            idle = 0.0
            while not self._closed:
                events = await self.events_after(cursor)
                for event in events:
                    cursor = event.position
                    yield event
                if len(events) == self._batch_size:
                    continue  # catching up: read the next batch straight away
                if events:
                    idle = 0.0
                wakeup.clear()
                started = asyncio.get_running_loop().time()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(wakeup.wait(), timeout=self._poll_interval)
                idle += asyncio.get_running_loop().time() - started
                if idle >= self._heartbeat_interval:
                    idle = 0.0
                    yield Heartbeat()
        finally:
            unsubscribe()


async def prune_outbox(db: Database, *, older_than: timedelta, now: datetime | None = None) -> int:
    """Delete dispatched events older than ``older_than`` and move the watermark.

    Only a contiguous prefix is deleted (up to the first event that is still pending or too
    recent), so clients either get every event after their id or a reset.
    """
    cutoff = (now or datetime.now(UTC)) - older_than
    async with db.engine.begin() as conn:
        first_kept = await conn.scalar(
            select(func.min(outbox.c.position)).where(
                (outbox.c.dispatched_at.is_(None)) | (outbox.c.created_at >= cutoff)
            )
        )
        limit = (
            int(first_kept) - 1
            if first_kept is not None
            else int(await conn.scalar(select(func.coalesce(func.max(outbox.c.position), 0))) or 0)
        )
        if limit <= 0:
            return 0
        result = await conn.execute(delete(outbox).where(outbox.c.position <= limit))
        # Upsert: the single watermark row may be missing (e.g. a truncated table).
        upsert = pg_insert(outbox_watermark).values(id=1, pruned_through=limit)
        await conn.execute(
            upsert.on_conflict_do_update(
                index_elements=[outbox_watermark.c.id],
                set_={"pruned_through": func.greatest(outbox_watermark.c.pruned_through, limit)},
            )
        )
        deleted: int = result.rowcount
        return deleted
