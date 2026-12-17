"""Shared services every module can depend on (wired in ``app/bootstrap.py``).

A module's own container declares ``core = providers.DependenciesContainer()`` and is
created with this container, e.g. ``BookmarksContainer(core=core)``.
"""

from zoneinfo import ZoneInfo

from dependency_injector import containers, providers

from work_assistant.shared_kernel.application.facades import FacadeRegistry
from work_assistant.shared_kernel.application.mcp_tools import McpToolRegistry
from work_assistant.shared_kernel.infrastructure.clock import SystemClock
from work_assistant.shared_kernel.infrastructure.commit_signal import CommitSignal
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_bus import InProcessEventBus
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.event_stream import EventStream
from work_assistant.shared_kernel.infrastructure.jobs import ProcrastinateJobQueue
from work_assistant.shared_kernel.infrastructure.outbox import OutboxDispatcher
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork


def _database(url: str | None) -> Database | None:
    return Database(url) if url else None


def _dispatcher(
    db: Database | None, registry: EventRegistry, bus: InProcessEventBus, signal: CommitSignal
) -> OutboxDispatcher | None:
    if db is None:
        return None
    dispatcher = OutboxDispatcher(db, registry, bus)
    signal.subscribe(dispatcher.notify)  # dispatch right after each commit
    return dispatcher


def _event_stream(db: Database | None, signal: CommitSignal) -> EventStream | None:
    return EventStream(db, signal) if db is not None else None


def _job_queue(url: str | None, timezone: ZoneInfo, concurrency: int) -> ProcrastinateJobQueue:
    if url:
        return ProcrastinateJobQueue.for_database(url, timezone, concurrency=concurrency)
    return ProcrastinateJobQueue.in_memory(timezone)


def _required_db(db: Database | None) -> Database:
    if db is None:
        raise RuntimeError("this operation needs a database: set WA_DATABASE_URL")
    return db


class CoreContainer(containers.DeclarativeContainer):
    config = providers.Configuration(strict=True)

    user_timezone = providers.Singleton(ZoneInfo, config.timezone)
    clock = providers.Singleton(
        SystemClock, timezone=user_timezone, offset_hours=config.clock_offset_hours
    )
    event_registry = providers.Singleton(EventRegistry)
    event_bus = providers.Singleton(InProcessEventBus)
    database = providers.Singleton(_database, config.database_url)
    commit_signal = providers.Singleton(CommitSignal)
    outbox_dispatcher = providers.Singleton(
        _dispatcher, database, event_registry, event_bus, commit_signal
    )
    event_stream = providers.Singleton(_event_stream, database, commit_signal)
    job_queue = providers.Singleton(
        _job_queue, config.database_url, user_timezone, config.jobs_concurrency
    )
    #: Public queries modules offer each other (``Module.facades``).
    facades = providers.Singleton(FacadeRegistry)
    mcp_tools = providers.Singleton(McpToolRegistry)

    # Building blocks for module units of work (see SqlAlchemyUnitOfWork subclasses).
    required_database = providers.Callable(_required_db, database)
    commit_notifier = commit_signal.provided.fire

    # A new unit of work per use case invocation (modules usually subclass it to expose
    # their repositories).
    unit_of_work = providers.Factory(
        SqlAlchemyUnitOfWork,
        db=required_database,
        registry=event_registry,
        on_committed=commit_notifier,
    )
