"""Port for the app-wide event feed the UI subscribes to (see interface/events.py)."""

import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

_CAMEL_BOUNDARY = re.compile(r"(?<!^)(?=[A-Z])")


def module_of(event_type: str) -> str:
    """``"Bookmarks.BookmarkSaved"`` -> ``"bookmarks"``; ``"StudyNotes.X"`` -> ``"study_notes"``."""
    context = event_type.split(".", 1)[0]
    return _CAMEL_BOUNDARY.sub("_", context).lower()


@dataclass(frozen=True)
class StreamEvent:
    position: int
    event_type: str
    occurred_at: datetime
    aggregate_id: str
    payload: dict[str, Any]

    def envelope(self) -> dict[str, Any]:
        """The JSON body clients receive (``data:`` of the SSE message)."""
        return {
            "id": str(self.position),
            "type": self.event_type,
            "occurred_at": self.occurred_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "module": module_of(self.event_type),
            "aggregate_id": self.aggregate_id,
            "data": self.payload,
        }


@dataclass(frozen=True)
class Reset:
    """The client missed events that no longer exist: it must reload its data."""

    position: int


@dataclass(frozen=True)
class Heartbeat:
    pass


type StreamItem = StreamEvent | Reset | Heartbeat


class EventFeed(Protocol):
    async def latest_position(self) -> int:
        """Position of the newest committed event (0 if none)."""
        ...

    def subscribe(self, last_event_id: int | None) -> AsyncIterator[StreamItem]:
        """Events after ``last_event_id`` (only new ones if None), then live, forever."""
        ...
