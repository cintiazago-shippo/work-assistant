"""Entity and aggregate root base classes."""

from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId


class Entity[IdT: EntityId]:
    """Has identity: two entities are equal when their type and id are equal."""

    def __init__(self, id: IdT) -> None:  # noqa: A002
        self._id = id

    @property
    def id(self) -> IdT:
        return self._id

    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and other.id == self.id

    def __hash__(self) -> int:
        return hash((type(self), self._id))


class AggregateRoot[IdT: EntityId](Entity[IdT]):
    """Consistency boundary. Records domain events; repositories persist them via the outbox.

    ``version`` supports optimistic locking (specs/05 §Concurrency); repositories bump it.
    """

    def __init__(self, id: IdT, *, version: int = 0) -> None:  # noqa: A002
        super().__init__(id)
        self.version = version
        self._pending_events: list[DomainEvent] = []

    def _record(self, event: DomainEvent) -> None:
        self._pending_events.append(event)

    def pull_events(self) -> list[DomainEvent]:
        """Return and clear recorded events (called by the unit of work on commit)."""
        events, self._pending_events = self._pending_events, []
        return events

    @property
    def pending_events(self) -> tuple[DomainEvent, ...]:
        return tuple(self._pending_events)
