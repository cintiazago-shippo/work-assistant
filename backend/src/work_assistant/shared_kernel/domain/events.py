"""Domain events. Named ``<Context>.<PastTense>`` (specs/03-domain-model.md §4)."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import ClassVar
from uuid import UUID

from work_assistant.shared_kernel.domain.ids import uuid7


@dataclass(frozen=True, kw_only=True)
class DomainEvent:
    """Subclasses set ``event_type`` and add their own payload fields.

    ``aggregate_id`` and ``occurred_at`` are filled by the aggregate that records the event.
    """

    event_type: ClassVar[str] = "Domain.Event"

    aggregate_id: str
    occurred_at: datetime
    event_id: UUID = field(default_factory=uuid7)

    def __post_init__(self) -> None:
        if self.occurred_at.tzinfo is None:
            raise ValueError("occurred_at must be timezone-aware")
        object.__setattr__(self, "occurred_at", self.occurred_at.astimezone(UTC))
