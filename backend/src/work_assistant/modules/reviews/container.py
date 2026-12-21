"""This module's dependency container: wires its adapters to its ports."""

from datetime import time
from pathlib import Path

from dependency_injector import containers, providers

from work_assistant.modules.reviews.application.ai_review import AiReviewHandler
from work_assistant.modules.reviews.application.submission import SubmissionHandler
from work_assistant.modules.reviews.application.use_cases import (
    ActionsHandler,
    GetQueueHandler,
    RefreshHandler,
    SyncReviewsHandler,
    SyncState,
)
from work_assistant.modules.reviews.application.workspace import WorkspaceHandler
from work_assistant.modules.reviews.infrastructure.agent import PlatformReviewAgent
from work_assistant.modules.reviews.infrastructure.checkouts import GitCheckouts
from work_assistant.modules.reviews.infrastructure.github_source import FacadeReviewSource
from work_assistant.modules.reviews.infrastructure.repository import SqlReviewsUnitOfWork
from work_assistant.modules.reviews.infrastructure.review_writer import FacadeReviewWriter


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
    checkouts = providers.Singleton(
        GitCheckouts, root=providers.Callable(Path, core.config.provided["repos_root"])
    )
    agent = providers.Singleton(
        PlatformReviewAgent,
        facades=core.facades,
        data_dir=providers.Callable(Path, core.config.provided["data_dir"]),
    )
    ai = providers.Factory(
        AiReviewHandler,
        uow=unit_of_work.provider,
        source=source,
        checkouts=checkouts,
        agent=agent,
        clock=core.clock,
    )
    workspace = providers.Factory(
        WorkspaceHandler, uow=unit_of_work.provider, source=source, clock=core.clock
    )
    writer = providers.Singleton(FacadeReviewWriter, facades=core.facades)
    submission = providers.Factory(
        SubmissionHandler,
        uow=unit_of_work.provider,
        source=source,
        writer=writer,
        clock=core.clock,
    )
