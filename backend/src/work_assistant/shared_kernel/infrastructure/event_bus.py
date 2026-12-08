"""In-process event bus. Events reach it only after commit, via the outbox dispatcher."""

from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any, cast

import structlog

from work_assistant.shared_kernel.domain.events import DomainEvent

type AnyEventHandler = Callable[[DomainEvent], Awaitable[None]]

log = structlog.get_logger()


class EventHandlingFailed(Exception):
    def __init__(self, event: DomainEvent, errors: list[BaseException]) -> None:
        details = "; ".join(repr(e) for e in errors)
        super().__init__(f"{len(errors)} handler(s) failed for {event.event_type}: {details}")
        self.errors = errors


class InProcessEventBus:
    """Calls every handler subscribed to the event's class (or a base class) and every
    ``subscribe_all`` handler. All handlers run even if one fails; failures are raised
    together so the dispatcher retries the event (handlers must be idempotent)."""

    def __init__(self) -> None:
        self._handlers: dict[type[DomainEvent], list[AnyEventHandler]] = defaultdict(list)
        self._all: list[AnyEventHandler] = []

    def subscribe[E: DomainEvent](
        self, event_type: type[E], handler: Callable[[E], Awaitable[None]]
    ) -> None:
        self._handlers[event_type].append(cast(AnyEventHandler, handler))

    def subscribe_all(self, handler: AnyEventHandler) -> None:
        """For cross-cutting consumers such as the UI event stream (S0.7)."""
        self._all.append(handler)

    async def publish(self, event: DomainEvent) -> None:
        errors: list[BaseException] = []
        for handler in self._handlers_for(event):
            try:
                await handler(event)
            except Exception as exc:  # collected and re-raised below
                log.warning(
                    "event_handler.failed",
                    event_type=event.event_type,
                    event_id=str(event.event_id),
                    handler=getattr(handler, "__qualname__", repr(handler)),
                    error=repr(exc),
                )
                errors.append(exc)
        if errors:
            raise EventHandlingFailed(event, errors)

    def _handlers_for(self, event: DomainEvent) -> list[AnyEventHandler]:
        handlers: list[AnyEventHandler] = []
        for cls in type(event).__mro__:
            handlers.extend(self._handlers.get(cast(Any, cls), []))
        return handlers + self._all
