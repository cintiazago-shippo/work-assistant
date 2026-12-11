"""ActivityEntry: one thing the user did, appended to the log once per source event."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar
from uuid import UUID

from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityValue
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId, uuid7
from work_assistant.shared_kernel.domain.values import WorkItemRef

MAX_SUMMARY = 500
MAX_LINK = 2000
#: What the user logged by hand (``activity_log`` over MCP, M2-D18).
MANUAL_KIND = "activity.manual"
MANUAL_SOURCE_TYPE = "Activity.ManualEntry"


class ActivityEntryId(EntityId):
    prefix = "activity"


@dataclass(frozen=True, kw_only=True)
class ActivityRecorded(DomainEvent):
    """Emitted once per entry. Not an ``ActivityEvent`` itself, so the log never loops."""

    event_type: ClassVar[str] = "Activity.ActivityRecorded"
    kind: str
    item: WorkItemRef
    summary: str
    #: When the user did it (the source event's time); ``occurred_at`` is when it was logged.
    happened_at: datetime
    source_event_id: UUID


def _summary(text: str) -> str:
    cleaned = " ".join(text.split())
    return cleaned if len(cleaned) <= MAX_SUMMARY else cleaned[: MAX_SUMMARY - 1] + "…"


class ActivityEntry(AggregateRoot[ActivityEntryId]):
    """Append-only: entries are never changed after they are recorded."""

    def __init__(
        self,
        id: ActivityEntryId,  # noqa: A002
        *,
        source_event_id: UUID,
        source_event_type: str,
        kind: str,
        item: WorkItemRef,
        summary: str,
        metadata: Mapping[str, ActivityValue],
        occurred_at: datetime,
        recorded_at: datetime,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.source_event_id = source_event_id
        self.source_event_type = source_event_type
        self.kind = kind
        self.item = item
        self.summary = summary
        self.metadata = dict(metadata)
        self.occurred_at = occurred_at
        self.recorded_at = recorded_at

    @classmethod
    def record(cls, event: ActivityEvent, *, at: datetime) -> "ActivityEntry":
        activity = event.activity()
        entry = cls(
            ActivityEntryId.new(),
            source_event_id=event.event_id,
            source_event_type=event.event_type,
            kind=activity.kind,
            item=activity.item,
            summary=_summary(activity.summary),
            metadata=activity.metadata,
            occurred_at=event.occurred_at,
            recorded_at=at,
        )
        entry._record(
            ActivityRecorded(
                aggregate_id=str(entry.id),
                occurred_at=at,
                kind=entry.kind,
                item=entry.item,
                summary=entry.summary,
                happened_at=entry.occurred_at,
                source_event_id=entry.source_event_id,
            )
        )
        return entry

    @classmethod
    def manual(
        cls,
        summary: str,
        *,
        happened_at: datetime,
        at: datetime,
        link: str | None = None,
        source: str | None = None,
    ) -> "ActivityEntry":
        """Something the user did that no module recorded ("pair session with Ana")."""
        if not summary.strip():
            raise InvalidValue("say what you did")
        if happened_at.tzinfo is None:
            raise InvalidValue("happened_at must be timezone-aware")
        if happened_at > at:
            raise InvalidValue("activity can't be logged in the future")
        metadata: dict[str, ActivityValue] = {}
        if link is not None and link.strip():
            link = link.strip()
            if len(link) > MAX_LINK or not link.startswith(("https://", "http://")):
                raise InvalidValue("link must be an http(s) URL")
            metadata["link"] = link
        if source is not None:
            metadata["source"] = source
        entry_id = ActivityEntryId.new()
        entry = cls(
            entry_id,
            source_event_id=uuid7(),
            source_event_type=MANUAL_SOURCE_TYPE,
            kind=MANUAL_KIND,
            item=WorkItemRef("activity", "entry", str(entry_id)),
            summary=_summary(summary),
            metadata=metadata,
            occurred_at=happened_at,
            recorded_at=at,
        )
        entry._record(
            ActivityRecorded(
                aggregate_id=str(entry.id),
                occurred_at=at,
                kind=entry.kind,
                item=entry.item,
                summary=entry.summary,
                happened_at=entry.occurred_at,
                source_event_id=entry.source_event_id,
            )
        )
        return entry
