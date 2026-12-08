"""Job declarations and the procrastinate adapter (in-memory connector)."""

from collections.abc import AsyncIterator
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from work_assistant.shared_kernel.application.jobs import JobDefinition
from work_assistant.shared_kernel.infrastructure.jobs import (
    ProcrastinateJobQueue,
    UnknownJob,
    psycopg_conninfo,
)

TZ = ZoneInfo("America/Sao_Paulo")


async def noop(**_kwargs: Any) -> None:
    pass


@pytest.mark.parametrize("name", ["todos", "Todos.x", "todos.", "todos.x.y", ".x", "todos.X"])
def test_job_names_must_be_module_dot_job(name: str) -> None:
    with pytest.raises(ValueError, match=r"<module>\.<job>"):
        JobDefinition(name, noop)


def test_retries_cannot_be_negative() -> None:
    with pytest.raises(ValueError, match="retries"):
        JobDefinition("todos.x", noop, retries=-1)


def test_conninfo_drops_the_sqlalchemy_driver() -> None:
    assert (
        psycopg_conninfo("postgresql+psycopg://u:p@127.0.0.1:5433/db")
        == "postgresql://u:p@127.0.0.1:5433/db"
    )
    assert psycopg_conninfo("postgresql://h/db") == "postgresql://h/db"


@pytest.fixture
async def queue() -> AsyncIterator[ProcrastinateJobQueue]:
    q = ProcrastinateJobQueue.in_memory(TZ)
    yield q
    await q.close()


def statuses(queue: ProcrastinateJobQueue) -> dict[str, str]:
    jobs = queue._app.connector.jobs  # type: ignore[attr-defined]  # InMemoryConnector
    return {j["task_name"]: j["status"] for j in jobs.values()}


async def test_enqueued_jobs_run_with_their_arguments(queue: ProcrastinateJobQueue) -> None:
    received: list[dict[str, Any]] = []

    async def handler(**kwargs: Any) -> None:
        received.append(kwargs)

    queue.register(JobDefinition("todos.remind", handler))
    await queue.open()

    await queue.enqueue("todos.remind", todo_id="t1", minutes=15)
    await queue.run_pending()

    assert received == [{"todo_id": "t1", "minutes": 15}]
    assert statuses(queue) == {"todos.remind": "succeeded"}


async def test_failing_job_without_retries_is_marked_failed(queue: ProcrastinateJobQueue) -> None:
    async def broken() -> None:
        raise RuntimeError("boom")

    queue.register(JobDefinition("todos.broken", broken, retries=0))
    await queue.open()

    await queue.enqueue("todos.broken")
    await queue.run_pending()

    assert statuses(queue) == {"todos.broken": "failed"}


async def test_failing_job_with_retries_is_scheduled_again(queue: ProcrastinateJobQueue) -> None:
    async def flaky() -> None:
        raise RuntimeError("not yet")

    queue.register(JobDefinition("todos.flaky", flaky, retries=3))
    await queue.open()

    await queue.enqueue("todos.flaky")
    await queue.run_pending()

    assert statuses(queue) == {"todos.flaky": "todo"}  # waiting for its retry


async def test_unknown_jobs_cannot_be_enqueued(queue: ProcrastinateJobQueue) -> None:
    await queue.open()

    with pytest.raises(UnknownJob, match=r"todos\.nope"):
        await queue.enqueue("todos.nope")


def test_registration_errors(queue: ProcrastinateJobQueue) -> None:
    queue.register(JobDefinition("todos.a", noop))

    with pytest.raises(ValueError, match="already registered"):
        queue.register(JobDefinition("todos.a", noop))
    with pytest.raises(ValueError, match="invalid cron"):
        queue.register(JobDefinition("todos.b", noop, cron="every day"))


def test_cron_jobs_are_scheduled_in_the_user_timezone(queue: ProcrastinateJobQueue) -> None:
    queue.register(JobDefinition("performance.end_of_day", noop, cron="0 18 * * 1-5"))

    [periodic] = queue._app.periodic_registry.periodic_tasks.values()
    assert periodic.task.name == "performance.end_of_day"
    assert periodic.cron == "0 18 * * 1-5"
    assert str(periodic.tzinfo) == "America/Sao_Paulo"


def test_in_memory_queue_has_no_background_worker(queue: ProcrastinateJobQueue) -> None:
    with pytest.raises(RuntimeError, match="no background worker"):
        queue.start_worker()
