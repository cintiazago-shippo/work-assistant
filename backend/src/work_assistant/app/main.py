"""FastAPI application factory."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from work_assistant.app import health
from work_assistant.app.bootstrap import Application, bootstrap
from work_assistant.app.logging import configure_logging
from work_assistant.app.module_registry import DEFAULT_PACKAGE
from work_assistant.app.security import SessionTokenMiddleware
from work_assistant.app.settings import Settings
from work_assistant.shared_kernel.infrastructure.migrator import upgrade_all
from work_assistant.shared_kernel.interface.events import build_events_router
from work_assistant.shared_kernel.interface.problems import (
    PROBLEM_RESPONSES,
    install_problem_handlers,
)

API_PREFIX = "/api/v1"


def create_app(settings: Settings, modules_package: str = DEFAULT_PACKAGE) -> FastAPI:
    configure_logging(settings.log_level, json=settings.log_json)
    log = structlog.get_logger()
    application = bootstrap(settings, modules_package)
    core = application.core
    db = core.database()
    dispatcher = core.outbox_dispatcher()
    jobs = core.job_queue()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if db is not None and dispatcher is not None:
            await asyncio.to_thread(upgrade_all, db.url, application.migration_sources())
            dispatcher.start()
        await jobs.open()
        if db is not None:
            jobs.start_worker()
            for loaded in application.modules:
                await loaded.module.on_startup(loaded.container)
        log.info(
            "backend.started",
            port=settings.port,
            database=db is not None,
            modules=[m.module.name for m in application.modules],
            jobs=jobs.job_names,
        )
        try:
            yield
        finally:
            if db is not None:
                for loaded in reversed(application.modules):
                    await loaded.module.on_shutdown(loaded.container)
            await jobs.close()  # stops the worker first; running jobs get 5 s to finish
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
    app.state.application = application
    app.state.db = db

    # Order matters: CORS must wrap auth so browser preflights get CORS headers.
    app.add_middleware(
        SessionTokenMiddleware,
        token=settings.session_token.get_secret_value(),
        self_authenticated=tuple(
            f"{API_PREFIX}/{loaded.module.name}{path}"
            for loaded in application.modules
            for path in loaded.module.self_authenticated_paths
        ),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type", "If-Match", "Last-Event-ID"],
        # the renderer reads the exported deck's file name (S3.5.6)
        expose_headers=["Content-Disposition"],
    )

    install_problem_handlers(app)
    app.include_router(health.router, prefix=API_PREFIX, responses=PROBLEM_RESPONSES)
    app.include_router(
        build_events_router(core.event_stream), prefix=API_PREFIX, responses=PROBLEM_RESPONSES
    )
    _mount_modules(app, application)
    return app


def _mount_modules(app: FastAPI, application: Application) -> None:
    """Each module's routes live under /api/v1/<module name>, so modules cannot collide."""
    for loaded in application.modules:
        for router in loaded.routers:
            app.include_router(
                router,
                prefix=f"{API_PREFIX}/{loaded.module.name}",
                tags=[loaded.module.name],
                responses=PROBLEM_RESPONSES,
            )
