"""Small aggregate and events used by shared-kernel infrastructure tests."""

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar

from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId
from work_assistant.shared_kernel.domain.values import Priority, Tag


class NoteId(EntityId):
    prefix = "note"


@dataclass(frozen=True, kw_only=True)
class NoteWritten(DomainEvent):
    event_type: ClassVar[str] = "Tests.NoteWritten"
    text: str
    tag: Tag | None = None
    priority: Priority = Priority.MEDIUM


@dataclass(frozen=True, kw_only=True)
class NoteArchived(DomainEvent):
    event_type: ClassVar[str] = "Tests.NoteArchived"


class Note(AggregateRoot[NoteId]):
    def __init__(self, id: NoteId) -> None:  # noqa: A002
        super().__init__(id)
        self.texts: list[str] = []

    def write(self, text: str, at: datetime, tag: Tag | None = None) -> None:
        self.texts.append(text)
        self._record(NoteWritten(aggregate_id=str(self.id), occurred_at=at, text=text, tag=tag))

    def archive(self, at: datetime) -> None:
        self._record(NoteArchived(aggregate_id=str(self.id), occurred_at=at))
