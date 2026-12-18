"""This module's dependency container: wires its adapters to its ports."""

from datetime import time

from dependency_injector import containers, providers

from work_assistant.modules.reviews.application.use_cases import (
    ActionsHandler,
    GetQueueHandler,
    RefreshHandler,
    SyncReviewsHandler,
    SyncState,
)
from work_assistant.modules.reviews.infrastructure.github_source import FacadeReviewSource
from work_assistant.modules.reviews.infrastructure.repository import SqlReviewsUnitOfWork


class ReviewsContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    unit_of_work = providers.Factory(
        SqlReviewsUnitOfWork,
        db=core.required_database,
        registry=core.event_registry,
        on_committed=core.commit_notifier,
    )
    source = providers.Singleton(
        FacadeReviewSource, facades=core.facades, orgs=core.config.provided["github_orgs"]
    )
    # One of each: the sync holds the "one at a time" lock and the state the page shows.
    sync_state = providers.Singleton(SyncState)
    sync = providers.Singleton(
        SyncReviewsHandler,
        uow=unit_of_work.provider,
        source=source,
        clock=core.clock,
        state=sync_state,
    )
    queue = providers.Factory(
        GetQueueHandler,
        uow=unit_of_work.provider,
        clock=core.clock,
        state=sync_state,
    )
    refresh = providers.Factory(RefreshHandler, sync=sync, queue=queue)
    actions = providers.Factory(
        ActionsHandler,
        uow=unit_of_work.provider,
        clock=core.clock,
        queue=queue,
        day_starts_at=providers.Callable(time.fromisoformat, core.config.provided["day_starts_at"]),
    )
