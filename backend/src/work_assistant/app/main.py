"""FastAPI application factory."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from work_assistant.app import health
from work_assistant.app.logging import configure_logging
from work_assistant.app.migrate_cli import migration_sources
from work_assistant.app.security import SessionTokenMiddleware
from work_assistant.app.settings import Settings
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_bus import InProcessEventBus
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.migrator import upgrade_all
from work_assistant.shared_kernel.infrastructure.outbox import OutboxDispatcher
from work_assistant.shared_kernel.interface.problems import install_problem_handlers

API_PREFIX = "/api/v1"


def create_app(settings: Settings) -> FastAPI:
    configure_logging(settings.log_level, json=settings.log_json)
    log = structlog.get_logger()

    # Wiring moves to app/bootstrap.py (dependency-injector) in slice S0.5.
    registry = EventRegistry()
    bus = InProcessEventBus()
    db = Database(settings.database_url) if settings.database_url else None
    dispatcher = OutboxDispatcher(db, registry, bus) if db else None

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if db is not None and dispatcher is not None and settings.database_url:
            await asyncio.to_thread(upgrade_all, settings.database_url, migration_sources())
            dispatcher.start()
        log.info("backend.started", port=settings.port, database=db is not None)
        try:
            yield
        finally:
            if dispatcher is not None:
                await dispatcher.stop()
            if db is not None:
                await db.dispose()
            log.info("backend.stopped")

    app = FastAPI(
        title="Work Assistant API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.db = db
    app.state.event_registry = registry
    app.state.event_bus = bus
    app.state.outbox_dispatcher = dispatcher

    # Order matters: CORS must wrap auth so browser preflights get CORS headers.
    app.add_middleware(SessionTokenMiddleware, token=settings.session_token.get_secret_value())
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type", "If-Match", "Last-Event-ID"],
    )

    install_problem_handlers(app)
    app.include_router(health.router, prefix=API_PREFIX)
    return app
