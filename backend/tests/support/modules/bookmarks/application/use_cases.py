"""Use cases (commands and queries). Depend only on ports and the domain."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from tests.support.modules.bookmarks.application.ports import BookmarksUnitOfWork, Notifier
from tests.support.modules.bookmarks.domain.bookmark import (
    Bookmark,
    BookmarkId,
    BookmarkSaved,
)
from work_assistant.shared_kernel.application.ports import Clock, JobQueue

type UowFactory = Callable[[], BookmarksUnitOfWork]


@dataclass(frozen=True)
class BookmarkView:
    """Read DTO returned to the interface layer."""

    id: str
    title: str
    url: str
    created_at: datetime
    version: int

    @staticmethod
    def of(bookmark: Bookmark) -> "BookmarkView":
        return BookmarkView(
            id=str(bookmark.id),
            title=bookmark.title,
            url=bookmark.url,
            created_at=bookmark.created_at,
            version=bookmark.version,
        )


# ------------------------------------------------------------------ commands


@dataclass(frozen=True)
class SaveBookmark:
    title: str
    url: str


class SaveBookmarkHandler:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def __call__(self, cmd: SaveBookmark) -> BookmarkView:
        bookmark = Bookmark.save(title=cmd.title, url=cmd.url, at=self._clock.now())
        async with self._uow() as uow:
            await uow.bookmarks.add(bookmark)
            await uow.commit()
        return BookmarkView.of(bookmark)


@dataclass(frozen=True)
class RenameBookmark:
    bookmark_id: str
    title: str
    expected_version: int | None = None


class RenameBookmarkHandler:
    def __init__(self, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def __call__(self, cmd: RenameBookmark) -> BookmarkView:
        async with self._uow() as uow:
            bookmark = await uow.bookmarks.get(BookmarkId.parse(cmd.bookmark_id))
            bookmark.rename(cmd.title, self._clock.now())
            await uow.bookmarks.save(bookmark, expected_version=cmd.expected_version)
            await uow.commit()
        return BookmarkView.of(bookmark)


# ------------------------------------------------------------------ queries


class GetBookmarkHandler:
    def __init__(self, uow: UowFactory) -> None:
        self._uow = uow

    async def __call__(self, bookmark_id: str) -> BookmarkView:
        async with self._uow() as uow:
            return BookmarkView.of(await uow.bookmarks.get(BookmarkId.parse(bookmark_id)))


# ------------------------------------------------------------------ event handlers


class NotifyWhenSaved:
    """Reacts to committed events. Must be idempotent (at-least-once delivery)."""

    def __init__(self, notifier: Notifier) -> None:
        self._notifier = notifier

    async def __call__(self, event: BookmarkSaved) -> None:
        await self._notifier.notify(f"Saved: {event.title}")


class EnqueueLinkCheck:
    """Event handler that hands slow work to a background job."""

    def __init__(self, jobs: JobQueue) -> None:
        self._jobs = jobs

    async def __call__(self, event: BookmarkSaved) -> None:
        await self._jobs.enqueue(
            "bookmarks.verify_link", bookmark_id=event.aggregate_id, url=event.url
        )


# ------------------------------------------------------------------ jobs


class VerifyLink:
    """Job ``bookmarks.verify_link``. Idempotent: checking twice is harmless."""

    def __init__(self, notifier: Notifier) -> None:
        self._notifier = notifier

    async def __call__(self, bookmark_id: str, url: str) -> None:
        # A real module would fetch the URL through a port here.
        await self._notifier.notify(f"Checked: {url}")


class DailyDigest:
    """Scheduled job ``bookmarks.daily_digest`` (receives the scheduled Unix ``timestamp``)."""

    def __init__(self, notifier: Notifier) -> None:
        self._notifier = notifier

    async def __call__(self, timestamp: int) -> None:
        await self._notifier.notify(f"Digest for {timestamp}")
