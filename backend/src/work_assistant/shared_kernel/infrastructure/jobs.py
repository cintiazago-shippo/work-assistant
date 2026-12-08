"""``JobQueue`` adapter on procrastinate (Postgres-backed; tables live in ``core``).

The worker runs inside the backend process, started and stopped with the app. Without a
database an in-memory connector is used: jobs can be enqueued and run explicitly with
``run_pending()`` (tests), but no worker is started.
"""

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from typing import Any
from zoneinfo import ZoneInfo

import structlog
from croniter import croniter
from procrastinate import App, PsycopgConnector, RetryStrategy
from procrastinate.connector import BaseConnector
from procrastinate.testing import InMemoryConnector

from work_assistant.shared_kernel.application.jobs import JobDefinition
from work_assistant.shared_kernel.application.ports import JsonValue

log = structlog.get_logger()


class UnknownJob(LookupError):
    pass


def psycopg_conninfo(sqlalchemy_url: str) -> str:
    """``postgresql+psycopg://...`` (SQLAlchemy) -> ``postgresql://...`` (psycopg)."""
    scheme, sep, rest = sqlalchemy_url.partition("://")
    return f"{scheme.split('+', 1)[0]}{sep}{rest}"


class ProcrastinateJobQueue:
    def __init__(
        self,
        connector: BaseConnector,
        timezone: ZoneInfo,
        *,
        concurrency: int = 2,
        persistent: bool = True,
    ) -> None:
        self._app = App(connector=connector)
        self._tz = timezone
        self._concurrency = concurrency
        self._persistent = persistent
        self._jobs: dict[str, JobDefinition] = {}
        self._opened = False
        self._worker: asyncio.Task[None] | None = None

    @classmethod
    def for_database(
        cls, database_url: str, timezone: ZoneInfo, *, concurrency: int = 2
    ) -> "ProcrastinateJobQueue":
        connector = PsycopgConnector(
            conninfo=psycopg_conninfo(database_url),
            kwargs={"options": "-c search_path=core"},  # procrastinate's tables live in core
        )
        return cls(connector, timezone, concurrency=concurrency)

    @classmethod
    def in_memory(cls, timezone: ZoneInfo) -> "ProcrastinateJobQueue":
        return cls(InMemoryConnector(), timezone, persistent=False)

    # ------------------------------------------------------------------ registration

    @property
    def job_names(self) -> list[str]:
        return sorted(self._jobs)

    def register(self, job: JobDefinition) -> None:
        if job.name in self._jobs:
            raise ValueError(f"job {job.name!r} is already registered")
        if job.cron is not None and not croniter.is_valid(job.cron):
            raise ValueError(f"job {job.name!r} has an invalid cron expression {job.cron!r}")

        task = self._app.task(
            name=job.name,
            queue=job.queue,
            retry=RetryStrategy(max_attempts=job.retries, exponential_wait=2)
            if job.retries
            else False,
        )(_logged(job.name, job.handler))
        if job.cron is not None:
            self._app.periodic(cron=job.cron, periodic_id=job.name, tzinfo=self._tz)(task)
        self._jobs[job.name] = job

    # ------------------------------------------------------------------ JobQueue port

    async def enqueue(self, job: str, **kwargs: JsonValue) -> None:
        if job not in self._jobs:
            raise UnknownJob(f"unknown job {job!r}; registered: {', '.join(self.job_names)}")
        await self._app.configure_task(job).defer_async(**kwargs)

    # ------------------------------------------------------------------ lifecycle

    async def open(self) -> None:
        if not self._opened:
            await self._app.open_async()
            self._opened = True

    async def close(self) -> None:
        await self.stop_worker()
        if self._opened:
            await self._app.close_async()
            self._opened = False

    def start_worker(self) -> None:
        """Run the worker in the background (needs a database)."""
        if not self._persistent:
            raise RuntimeError("the in-memory job queue has no background worker")
        if self._worker is None:
            self._worker = asyncio.create_task(self._run_worker(), name="job-worker")

    async def stop_worker(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker
            self._worker = None

    async def run_pending(self) -> None:
        """Run every job that is due now, then return (tests and manual runs)."""
        await self._app.run_worker_async(
            wait=False, install_signal_handlers=False, listen_notify=False
        )

    async def _run_worker(self) -> None:
        log.info("jobs.worker_started", jobs=self.job_names, concurrency=self._concurrency)
        await self._app.run_worker_async(
            concurrency=self._concurrency,
            install_signal_handlers=False,
            shutdown_graceful_timeout=5,
        )


def _logged(name: str, handler: Callable[..., Awaitable[None]]) -> Callable[..., Awaitable[None]]:
    async def run(**kwargs: Any) -> None:
        log.info("job.started", job=name)
        try:
            await handler(**kwargs)
        except Exception as exc:
            log.warning("job.failed", job=name, error=repr(exc))
            raise
        log.info("job.succeeded", job=name)

    run.__name__ = name.replace(".", "_")
    return run
