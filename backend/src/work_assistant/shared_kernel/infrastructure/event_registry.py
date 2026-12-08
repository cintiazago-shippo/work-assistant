"""Serializes domain events to JSON for the outbox and back.

Every event class that can be stored must be registered (modules do it at startup).
"""

from typing import Any

from pydantic import TypeAdapter

from work_assistant.shared_kernel.domain.events import DomainEvent


class UnknownEventType(LookupError):
    pass


class EventRegistry:
    def __init__(self) -> None:
        self._types: dict[str, type[DomainEvent]] = {}
        self._adapters: dict[str, TypeAdapter[Any]] = {}

    def register(self, *event_classes: type[DomainEvent]) -> None:
        for cls in event_classes:
            name = cls.event_type
            if name == DomainEvent.event_type:
                raise ValueError(f"{cls.__name__} must define its own event_type")
            existing = self._types.get(name)
            if existing is not None and existing is not cls:
                raise ValueError(f"event_type {name!r} already registered by {existing!r}")
            self._types[name] = cls
            self._adapters[name] = TypeAdapter(cls)

    def is_registered(self, event_type: str) -> bool:
        return event_type in self._types

    def to_payload(self, event: DomainEvent) -> dict[str, Any]:
        adapter = self._adapter(event.event_type)
        payload: dict[str, Any] = adapter.dump_python(event, mode="json")
        return payload

    def from_payload(self, event_type: str, payload: dict[str, Any]) -> DomainEvent:
        event: DomainEvent = self._adapter(event_type).validate_python(payload)
        return event

    def _adapter(self, event_type: str) -> TypeAdapter[Any]:
        try:
            return self._adapters[event_type]
        except KeyError:
            raise UnknownEventType(event_type) from None
