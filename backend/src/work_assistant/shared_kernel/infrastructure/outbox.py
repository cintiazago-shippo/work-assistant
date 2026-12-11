"""Transactional outbox (specs/06-data-and-persistence.md §Persistence rules).

Events are inserted in the same transaction as the aggregate change, then the dispatcher
publishes them to the in-process bus after commit. Delivery is at-least-once.
"""

import asyncio
import contextlib
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    Identity,
    Index,
    Integer,
    String,
    Table,
    Text,
    func,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.db import Database, schema_metadata
from work_assistant.shared_kernel.infrastructure.event_bus import InProcessEventBus
from work_assistant.shared_kernel.infrastructure.event_registry import (
    EventRegistry,
    UnknownEventType,
)

log = structlog.get_logger()

core_metadata = schema_metadata("core")

outbox = Table(
    "outbox",
    core_metadata,
    # Monotonic position: used for ordering and as the SSE event id (S0.7).
    Column("position", BigInteger, Identity(always=True), primary_key=True),
    Column("event_id", UUID(as_uuid=True), nullable=False, unique=True),
    Column("event_type", String(200), nullable=False),
    Column("aggregate_id", String(100), nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("dispatched_at", DateTime(timezone=True)),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("next_attempt_at", DateTime(timezone=True)),
    Column("last_error", Text),
    # Writing transaction. The event stream only sends rows whose transaction is older than
    # every transaction still running, so a row with a lower position that commits later
    # is never skipped.
    Column(
        "txid",
        BigInteger,
        nullable=False,
        server_default=text("(pg_current_xact_id()::text)::bigint"),
    ),
)

#: Single row: everything up to ``pruned_through`` was deleted by the retention job.
outbox_watermark = Table(
    "outbox_watermark",
    core_metadata,
    Column("id", Integer, primary_key=True),
    Column("pruned_through", BigInteger, nullable=False, server_default="0"),
    CheckConstraint("id = 1", name="single_row"),
)
# Pending events are read in position order by the dispatcher.
Index(
    "ix_outbox_pending",
    outbox.c.position,
    postgresql_where=outbox.c.dispatched_at.is_(None),
)

MAX_ATTEMPTS = 10


async def append_to_outbox(
    session: AsyncSession, registry: EventRegistry, events: list[DomainEvent]
) -> None:
    if not events:
        return
    rows: list[dict[str, Any]] = [
        {
            "event_id": e.event_id,
            "event_type": e.event_type,
            "aggregate_id": e.aggregate_id,
            "occurred_at": e.occurred_at,
            "payload": registry.to_payload(e),
        }
        for e in events
    ]
    await session.execute(insert(outbox), rows)


def retry_delay(attempts: int) -> timedelta:
    """Exponential backoff: 1s, 2s, 4s ... capped at 5 minutes."""
    return timedelta(seconds=min(2 ** max(attempts - 1, 0), 300))


class OutboxDispatcher:
    """Publishes pending outbox rows in ``position`` order.

    ``FOR UPDATE SKIP LOCKED`` makes concurrent dispatchers safe. Call ``notify()`` after
    a commit to dispatch immediately instead of waiting for the next poll.
    """

    def __init__(
        self,
        db: Database,
        registry: EventRegistry,
        bus: InProcessEventBus,
        *,
        batch_size: int = 100,
        poll_interval: float = 1.0,
    ) -> None:
        self._db = db
        self._registry = registry
        self._bus = bus
        self._batch_size = batch_size
        self._poll_interval = poll_interval
        self._wakeup = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def notify(self) -> None:
        self._wakeup.set()

    async def dispatch_pending(self, now: datetime | None = None) -> int:
        """Dispatch one batch. Returns how many events were published successfully."""
        now = now or datetime.now(UTC)
        published = 0
        async with self._db.session() as session, session.begin():
            rows = (
                await session.execute(
                    select(outbox)
                    .where(
                        outbox.c.dispatched_at.is_(None),
                        outbox.c.attempts < MAX_ATTEMPTS,
                        (outbox.c.next_attempt_at.is_(None)) | (outbox.c.next_attempt_at <= now),
                    )
                    .order_by(outbox.c.position)
                    .limit(self._batch_size)
                    .with_for_update(skip_locked=True)
                )
            ).mappings()
            for row in rows:
                if await self._publish(session, row, now):
                    published += 1
        return published

    async def _publish(self, session: AsyncSession, row: Any, now: datetime) -> bool:
        try:
            event = self._registry.from_payload(row["event_type"], row["payload"])
            await self._bus.publish(event)
        except Exception as exc:  # recorded on the row and retried later
            attempts = row["attempts"] + 1
            reason = "unknown event type" if isinstance(exc, UnknownEventType) else str(exc)
            await session.execute(
                update(outbox)
                .where(outbox.c.position == row["position"])
                .values(
                    attempts=attempts,
                    last_error=reason[:2000],
                    next_attempt_at=now + retry_delay(attempts),
                )
            )
            log_fn = log.error if attempts >= MAX_ATTEMPTS else log.warning
            log_fn(
                "outbox.dispatch_failed",
                event_type=row["event_type"],
                position=row["position"],
                attempts=attempts,
                error=reason,
            )
            return False
        await session.execute(
            update(outbox).where(outbox.c.position == row["position"]).values(dispatched_at=now)
        )
        return True

    # ------------------------------------------------------------------ background loop

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="outbox-dispatcher")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run(self) -> None:
        while True:
            # Clear before dispatching, not after: a notify() that lands while a batch is
            # being dispatched must wake the next wait instead of being erased by it.
            self._wakeup.clear()
            try:
                while await self.dispatch_pending() == self._batch_size:
                    pass  # full batch: keep draining
            except Exception as exc:  # never let the loop die
                log.exception("outbox.loop_error", error=repr(exc))
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wakeup.wait(), timeout=self._poll_interval)
