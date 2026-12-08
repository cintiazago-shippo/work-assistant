"""Module definition: everything this module plugs into the app (specs/01 §4)."""

from collections.abc import Sequence
from typing import Any

from fastapi import APIRouter
from sqlalchemy import MetaData

from tests.support.modules.bookmarks.container import BookmarksContainer
from tests.support.modules.bookmarks.domain.bookmark import BookmarkRenamed, BookmarkSaved
from tests.support.modules.bookmarks.infrastructure.tables import metadata
from tests.support.modules.bookmarks.interface.router import build_router
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import EventSubscription, Module


class BookmarksModule(Module[BookmarksContainer]):
    name = "bookmarks"
    schema = "bookmarks"

    def create_container(self, core: CoreContainer) -> BookmarksContainer:
        return BookmarksContainer(core=core)

    def metadata(self) -> MetaData:
        return metadata

    def routers(self, container: BookmarksContainer) -> Sequence[APIRouter]:
        return [
            build_router(
                save=container.save_bookmark(),
                rename=container.rename_bookmark(),
                get=container.get_bookmark(),
            )
        ]

    def event_types(self) -> Sequence[type[DomainEvent]]:
        return [BookmarkSaved, BookmarkRenamed]

    def event_handlers(self, container: BookmarksContainer) -> Sequence[EventSubscription[Any]]:
        return [EventSubscription(BookmarkSaved, container.notify_when_saved())]


MODULE = BookmarksModule()
