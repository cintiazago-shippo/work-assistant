"""This module's dependency container: wires its adapters to its ports."""

from dependency_injector import containers, providers

from tests.support.modules.bookmarks.application.use_cases import (
    DailyDigest,
    EnqueueLinkCheck,
    GetBookmarkHandler,
    NotifyWhenSaved,
    RenameBookmarkHandler,
    SaveBookmarkHandler,
    VerifyLink,
)
from tests.support.modules.bookmarks.infrastructure.repository import (
    InMemoryNotifier,
    SqlBookmarksUnitOfWork,
)


class BookmarksContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    unit_of_work = providers.Factory(
        SqlBookmarksUnitOfWork,
        db=core.required_database,
        registry=core.event_registry,
        on_committed=core.commit_notifier,
    )
    notifier = providers.Singleton(InMemoryNotifier)

    save_bookmark = providers.Factory(
        SaveBookmarkHandler, uow=unit_of_work.provider, clock=core.clock
    )
    rename_bookmark = providers.Factory(
        RenameBookmarkHandler, uow=unit_of_work.provider, clock=core.clock
    )
    get_bookmark = providers.Factory(GetBookmarkHandler, uow=unit_of_work.provider)
    notify_when_saved = providers.Factory(NotifyWhenSaved, notifier=notifier)
    enqueue_link_check = providers.Factory(EnqueueLinkCheck, jobs=core.job_queue)

    verify_link = providers.Factory(VerifyLink, notifier=notifier)
    daily_digest = providers.Factory(DailyDigest, notifier=notifier)
