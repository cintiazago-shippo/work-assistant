"""Ports: what the use cases need from the outside world. Implemented in infrastructure."""

from typing import Protocol

from tests.support.modules.bookmarks.domain.bookmark import Bookmark, BookmarkId
from work_assistant.shared_kernel.application.ports import UnitOfWork


class BookmarkRepository(Protocol):
    async def add(self, bookmark: Bookmark) -> None: ...

    async def get(self, bookmark_id: BookmarkId) -> Bookmark:
        """Raises ``NotFound``."""
        ...

    async def save(self, bookmark: Bookmark, *, expected_version: int | None = None) -> None:
        """Persist changes. Raises ``ConcurrencyConflict`` if the version moved on."""
        ...


class BookmarksUnitOfWork(UnitOfWork, Protocol):
    """A transaction that also exposes this module's repositories."""

    @property
    def bookmarks(self) -> BookmarkRepository: ...


class Notifier(Protocol):
    async def notify(self, message: str) -> None: ...
