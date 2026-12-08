"""Bookmark aggregate: the reference example of a module's domain layer.

Pure Python: no frameworks, no I/O. Invariants are enforced here.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar

from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityRecord
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId
from work_assistant.shared_kernel.domain.values import WorkItemRef

MAX_TITLE = 200


class BookmarkId(EntityId):
    prefix = "bookmark"


@dataclass(frozen=True, kw_only=True)
class BookmarkSaved(ActivityEvent):
    """Also part of the activity log: extend ``ActivityEvent`` and describe it."""

    event_type: ClassVar[str] = "Bookmarks.BookmarkSaved"
    title: str
    url: str

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            kind="bookmarks.bookmark_saved",
            item=WorkItemRef("bookmarks", "bookmark", self.aggregate_id),
            summary=f"Saved {self.title}",
            metadata={"url": self.url},
        )


@dataclass(frozen=True, kw_only=True)
class BookmarkRenamed(DomainEvent):
    event_type: ClassVar[str] = "Bookmarks.BookmarkRenamed"
    old_title: str
    new_title: str


def _clean_title(title: str) -> str:
    cleaned = " ".join(title.split())
    if not cleaned:
        raise InvalidValue("title must not be empty")
    if len(cleaned) > MAX_TITLE:
        raise InvalidValue(f"title must be at most {MAX_TITLE} characters")
    return cleaned


class Bookmark(AggregateRoot[BookmarkId]):
    def __init__(
        self,
        id: BookmarkId,  # noqa: A002
        *,
        title: str,
        url: str,
        created_at: datetime,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.title = title
        self.url = url
        self.created_at = created_at

    @classmethod
    def save(cls, *, title: str, url: str, at: datetime) -> "Bookmark":
        if not url.startswith(("https://", "http://")):
            raise InvalidValue("url must start with http:// or https://")
        bookmark = cls(BookmarkId.new(), title=_clean_title(title), url=url, created_at=at)
        bookmark._record(
            BookmarkSaved(
                aggregate_id=str(bookmark.id), occurred_at=at, title=bookmark.title, url=url
            )
        )
        return bookmark

    def rename(self, title: str, at: datetime) -> None:
        new_title = _clean_title(title)
        if new_title == self.title:
            return  # no change, no event
        old, self.title = self.title, new_title
        self._record(
            BookmarkRenamed(
                aggregate_id=str(self.id), occurred_at=at, old_title=old, new_title=new_title
            )
        )
