"""Ports shared by every module. Implementations live in infrastructure (S0.4)."""

from collections.abc import Awaitable, Callable
from datetime import date, datetime
from types import TracebackType
from typing import Any, Protocol, Self
from zoneinfo import ZoneInfo

from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.events import DomainEvent


class Clock(Protocol):
    """Source of the current time. Use it instead of ``datetime.now()`` so tests control time."""

    def now(self) -> datetime:
        """Timezone-aware current instant (UTC)."""
        ...

    def user_timezone(self) -> ZoneInfo: ...

    def today(self) -> date:
        """Current date in the user's timezone (day boundaries follow the user)."""
        ...


class UnitOfWork(Protocol):
    """One transaction. Aggregates registered with ``track`` have their events written to
    the outbox in the same transaction on ``commit``.

    Usage::

        async with uow:
            todo = await todos.get(todo_id)
            todo.complete(clock.now())
            uow.track(todo)
            await uow.commit()
    """

    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...

    def track(self, aggregate: AggregateRoot[Any]) -> None: ...

    def publish(self, event: DomainEvent) -> None:
        """An event not raised by an aggregate (e.g. a log line), written on ``commit``."""
        ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...


type JsonValue = str | int | float | bool | list["JsonValue"] | dict[str, "JsonValue"] | None


class JobQueue(Protocol):
    """Runs work in the background, outside the request (specs/01 §7).

    Jobs are declared by modules (``Module.jobs``) and run by the in-process worker with
    retries. Arguments must be JSON-serializable. Jobs may run more than once: make them
    idempotent.
    """

    async def enqueue(self, job: str, **kwargs: JsonValue) -> None:
        """Queue ``job`` (e.g. ``"bookmarks.verify_link"``). Raises ``LookupError`` if unknown."""
        ...


type EventHandler[E: DomainEvent] = Callable[[E], Awaitable[None]]


class EventBus(Protocol):
    """In-process publish/subscribe for committed domain events.

    Delivery is at-least-once (from the outbox), so handlers must be idempotent.
    """

    def subscribe[E: DomainEvent](self, event_type: type[E], handler: EventHandler[E]) -> None: ...

    async def publish(self, event: DomainEvent) -> None: ...
