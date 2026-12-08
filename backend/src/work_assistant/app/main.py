"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from work_assistant.app import health
from work_assistant.app.logging import configure_logging
from work_assistant.app.security import SessionTokenMiddleware
from work_assistant.app.settings import Settings
from work_assistant.shared_kernel.interface.problems import install_problem_handlers

API_PREFIX = "/api/v1"


def create_app(settings: Settings) -> FastAPI:
    configure_logging(settings.log_level, json=settings.log_json)
    log = structlog.get_logger()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        log.info("backend.started", port=settings.port)
        yield
        log.info("backend.stopped")

    app = FastAPI(
        title="Work Assistant API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )
    app.state.settings = settings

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
