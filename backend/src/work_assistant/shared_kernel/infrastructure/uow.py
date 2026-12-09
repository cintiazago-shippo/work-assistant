"""SQLAlchemy implementation of the ``UnitOfWork`` port."""

from collections.abc import Callable
from types import TracebackType
from typing import Any, Self

from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.outbox import append_to_outbox


class SqlAlchemyUnitOfWork:
    """One transaction per ``async with`` block.

    On ``commit`` the events of every tracked aggregate go to the outbox in the same
    transaction. Leaving the block without committing rolls back. Repositories use
    ``uow.session``.
    """

    def __init__(
        self,
        db: Database,
        registry: EventRegistry,
        on_committed: Callable[[], None] | None = None,
    ) -> None:
        self._db = db
        self._registry = registry
        self._on_committed = on_committed
        self._session: AsyncSession | None = None
        self._tracked: list[AggregateRoot[Any]] = []
        self._published: list[DomainEvent] = []

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("UnitOfWork used outside 'async with'")
        return self._session

    async def __aenter__(self) -> Self:
        if self._session is not None:
            raise RuntimeError("UnitOfWork is not re-entrant")
        self._session = self._db.session()
        await self._session.begin()
        self._tracked = []
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        session = self.session
        try:
            if session.in_transaction():
                await session.rollback()
        finally:
            await session.close()
            self._session = None
            self._tracked = []
            self._published = []

    def track(self, aggregate: AggregateRoot[Any]) -> None:
        if aggregate not in self._tracked:
            self._tracked.append(aggregate)

    def publish(self, event: DomainEvent) -> None:
        self._published.append(event)

    async def commit(self) -> None:
        session = self.session
        events: list[DomainEvent] = []
        for aggregate in self._tracked:
            events.extend(aggregate.pending_events)
        events.extend(self._published)
        await append_to_outbox(session, self._registry, events)
        await session.commit()
        # Only clear after a successful commit, so a failed commit keeps the events.
        for aggregate in self._tracked:
            aggregate.pull_events()
        self._published = []
        if self._on_committed is not None and events:
            self._on_committed()

    async def rollback(self) -> None:
        await self.session.rollback()
