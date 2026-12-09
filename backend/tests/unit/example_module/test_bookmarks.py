"""Reference unit tests for a module: domain rules, and use cases with in-memory fakes."""

from datetime import UTC, datetime, timedelta
from types import TracebackType
from typing import Any, Self

import pytest

from tests.support.modules.bookmarks.application.ports import BookmarkRepository
from tests.support.modules.bookmarks.application.use_cases import (
    DailyDigest,
    EnqueueLinkCheck,
    GetBookmarkHandler,
    NotifyWhenSaved,
    RenameBookmark,
    RenameBookmarkHandler,
    SaveBookmark,
    SaveBookmarkHandler,
    VerifyLink,
)
from tests.support.modules.bookmarks.domain.bookmark import (
    Bookmark,
    BookmarkId,
    BookmarkRenamed,
    BookmarkSaved,
)
from tests.support.modules.bookmarks.infrastructure.repository import InMemoryNotifier
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, InvalidValue, NotFound
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.testing import FixedClock

NOW = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)


# ------------------------------------------------------------------ domain


def test_saving_records_an_event_with_the_cleaned_title() -> None:
    bookmark = Bookmark.save(title="  Clean   Architecture ", url="https://x.dev", at=NOW)

    assert bookmark.title == "Clean Architecture"
    [event] = bookmark.pending_events
    assert isinstance(event, BookmarkSaved)
    assert event.title == "Clean Architecture"


@pytest.mark.parametrize(
    ("title", "url"), [("", "https://x.dev"), ("x" * 201, "https://x.dev"), ("ok", "ftp://x")]
)
def test_invalid_bookmarks_are_rejected(title: str, url: str) -> None:
    with pytest.raises(InvalidValue):
        Bookmark.save(title=title, url=url, at=NOW)


def test_renaming_to_the_same_title_records_nothing() -> None:
    bookmark = Bookmark.save(title="A", url="https://x.dev", at=NOW)
    bookmark.pull_events()

    bookmark.rename(" A ", NOW)
    assert bookmark.pull_events() == []

    bookmark.rename("B", NOW)
    [event] = bookmark.pull_events()
    assert isinstance(event, BookmarkRenamed)
    assert (event.old_title, event.new_title) == ("A", "B")


# ------------------------------------------------------------------ fakes


class FakeRepository:
    def __init__(self, uow: "FakeUow") -> None:
        self._uow = uow

    async def add(self, bookmark: Bookmark) -> None:
        bookmark.version = 1
        self._uow.store[bookmark.id] = bookmark
        self._uow.track(bookmark)

    async def get(self, bookmark_id: BookmarkId) -> Bookmark:
        try:
            bookmark = self._uow.store[bookmark_id]
        except KeyError:
            raise NotFound(str(bookmark_id)) from None
        self._uow.track(bookmark)
        return bookmark

    async def save(self, bookmark: Bookmark, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != bookmark.version:
            raise ConcurrencyConflict("stale")
        bookmark.version += 1


class FakeUow:
    """In-memory ``BookmarksUnitOfWork``: records committed events instead of an outbox."""

    def __init__(self) -> None:
        self.store: dict[BookmarkId, Bookmark] = {}
        self.committed_events: list[DomainEvent] = []
        self._tracked: list[AggregateRoot[Any]] = []

    async def __aenter__(self) -> Self:
        self._tracked = []
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._tracked = []

    @property
    def bookmarks(self) -> BookmarkRepository:
        return FakeRepository(self)

    def track(self, aggregate: AggregateRoot[Any]) -> None:
        self._tracked.append(aggregate)

    def publish(self, event: DomainEvent) -> None:
        self.committed_events.append(event)

    async def commit(self) -> None:
        for aggregate in self._tracked:
            self.committed_events.extend(aggregate.pull_events())

    async def rollback(self) -> None:
        pass


# ------------------------------------------------------------------ use cases


async def test_save_then_get() -> None:
    uow, clock = FakeUow(), FixedClock(NOW)
    saved = await SaveBookmarkHandler(lambda: uow, clock)(SaveBookmark("Spec", "https://s.dev"))

    fetched = await GetBookmarkHandler(lambda: uow)(saved.id)

    assert fetched == saved
    assert fetched.version == 1
    assert [e.event_type for e in uow.committed_events] == ["Bookmarks.BookmarkSaved"]


async def test_rename_checks_the_expected_version() -> None:
    uow, clock = FakeUow(), FixedClock(NOW)
    saved = await SaveBookmarkHandler(lambda: uow, clock)(SaveBookmark("A", "https://a.dev"))
    rename = RenameBookmarkHandler(lambda: uow, clock)
    clock.advance(timedelta(minutes=1))

    renamed = await rename(RenameBookmark(saved.id, "B", expected_version=1))
    assert (renamed.title, renamed.version) == ("B", 2)

    with pytest.raises(ConcurrencyConflict):
        await rename(RenameBookmark(saved.id, "C", expected_version=1))


async def test_get_unknown_bookmark_raises_not_found() -> None:
    with pytest.raises(NotFound):
        await GetBookmarkHandler(FakeUow)(str(BookmarkId.new()))


async def test_saved_event_notifies() -> None:
    notifier = InMemoryNotifier()
    event = BookmarkSaved(aggregate_id="b", occurred_at=NOW, title="Spec", url="https://s.dev")

    await NotifyWhenSaved(notifier)(event)

    assert notifier.messages == ["Saved: Spec"]


class FakeJobQueue:
    def __init__(self) -> None:
        self.enqueued: list[tuple[str, dict[str, Any]]] = []

    async def enqueue(self, job: str, **kwargs: Any) -> None:
        self.enqueued.append((job, kwargs))


async def test_saved_event_enqueues_a_link_check() -> None:
    jobs = FakeJobQueue()
    event = BookmarkSaved(aggregate_id="b1", occurred_at=NOW, title="T", url="https://s.dev")

    await EnqueueLinkCheck(jobs)(event)

    assert jobs.enqueued == [
        ("bookmarks.verify_link", {"bookmark_id": "b1", "url": "https://s.dev"})
    ]


async def test_jobs_notify() -> None:
    notifier = InMemoryNotifier()

    await VerifyLink(notifier)(bookmark_id="b1", url="https://s.dev")
    await DailyDigest(notifier)(timestamp=1_800_000_000)

    assert notifier.messages == ["Checked: https://s.dev", "Digest for 1800000000"]
