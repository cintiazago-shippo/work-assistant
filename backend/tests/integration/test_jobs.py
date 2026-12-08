"""The job queue against real Postgres (procrastinate tables in the core schema)."""

from collections.abc import AsyncIterator
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from work_assistant.shared_kernel.application.jobs import JobDefinition
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.jobs import ProcrastinateJobQueue


@pytest.fixture
async def queue(db: Database) -> AsyncIterator[ProcrastinateJobQueue]:
    q = ProcrastinateJobQueue.for_database(db.url, ZoneInfo("America/Sao_Paulo"))
    yield q
    await q.close()


async def job_statuses(db: Database) -> dict[str, str]:
    async with db.engine.connect() as conn:
        rows = await conn.execute(text("SELECT task_name, status FROM core.procrastinate_jobs"))
        return {r.task_name: r.status for r in rows}


async def test_jobs_are_stored_in_core_and_run(db: Database, queue: ProcrastinateJobQueue) -> None:
    received: list[dict[str, Any]] = []

    async def handler(**kwargs: Any) -> None:
        received.append(kwargs)

    queue.register(JobDefinition("tests.record", handler))
    await queue.open()

    await queue.enqueue("tests.record", note="hello", count=2)
    assert await job_statuses(db) == {"tests.record": "todo"}

    await queue.run_pending()

    assert received == [{"note": "hello", "count": 2}]
    assert await job_statuses(db) == {"tests.record": "succeeded"}


async def test_failed_jobs_are_kept_as_failed(db: Database, queue: ProcrastinateJobQueue) -> None:
    async def broken() -> None:
        raise RuntimeError("boom")

    queue.register(JobDefinition("tests.broken", broken, retries=0))
    await queue.open()

    await queue.enqueue("tests.broken")
    await queue.run_pending()

    assert await job_statuses(db) == {"tests.broken": "failed"}


async def test_nothing_is_created_outside_core(db: Database) -> None:
    async with db.engine.connect() as conn:
        leaked = await conn.execute(
            text(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_name LIKE 'procrastinate%' AND table_schema <> 'core'"
            )
        )
        assert leaked.scalar() == 0
