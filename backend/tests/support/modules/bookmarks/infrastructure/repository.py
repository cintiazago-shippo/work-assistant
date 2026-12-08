"""SQLAlchemy adapters for the bookmarks ports."""

from typing import Any

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tests.support.modules.bookmarks.application.ports import BookmarkRepository
from tests.support.modules.bookmarks.domain.bookmark import Bookmark, BookmarkId
from tests.support.modules.bookmarks.infrastructure.tables import bookmarks
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, NotFound
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork


class SqlBookmarkRepository:
    """Maps rows to aggregates by hand: the domain stays persistence-ignorant."""

    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, bookmark: Bookmark) -> None:
        bookmark.version = 1
        await self._session.execute(insert(bookmarks).values(**_row(bookmark)))
        self._uow.track(bookmark)

    async def get(self, bookmark_id: BookmarkId) -> Bookmark:
        query = select(bookmarks).where(bookmarks.c.id == bookmark_id.value)
        row = (await self._session.execute(query)).mappings().one_or_none()
        if row is None:
            raise NotFound(f"bookmark {bookmark_id} not found")
        bookmark = Bookmark(
            BookmarkId(row["id"]),
            title=row["title"],
            url=row["url"],
            created_at=row["created_at"],
            version=row["version"],
        )
        self._uow.track(bookmark)
        return bookmark

    async def save(self, bookmark: Bookmark, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != bookmark.version:
            raise ConcurrencyConflict(
                f"bookmark {bookmark.id} is at version {bookmark.version}, not {expected_version}"
            )
        result = await self._session.execute(
            update(bookmarks)
            .where(bookmarks.c.id == bookmark.id.value, bookmarks.c.version == bookmark.version)
            .values(title=bookmark.title, url=bookmark.url, version=bookmark.version + 1)
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"bookmark {bookmark.id} was changed concurrently")
        bookmark.version += 1


def _row(bookmark: Bookmark) -> dict[str, Any]:
    return {
        "id": bookmark.id.value,
        "title": bookmark.title,
        "url": bookmark.url,
        "created_at": bookmark.created_at,
        "version": bookmark.version,
    }


class SqlBookmarksUnitOfWork(SqlAlchemyUnitOfWork):
    """Implements ``BookmarksUnitOfWork``: a transaction plus this module's repositories."""

    def __init__(self, db: Database, registry: EventRegistry, on_committed: Any = None) -> None:
        super().__init__(db, registry, on_committed)

    @property
    def bookmarks(self) -> BookmarkRepository:
        return SqlBookmarkRepository(self.session, self)


class InMemoryNotifier:
    """Stand-in adapter; a real module would call an OS notification gateway."""

    def __init__(self) -> None:
        self.messages: list[str] = []

    async def notify(self, message: str) -> None:
        self.messages.append(message)
