"""Todos end to end: HTTP -> use cases -> Postgres -> outbox -> activity log (F7)."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import text

from tests.conftest import TEST_TOKEN
from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings
from work_assistant.modules.todos.domain.todo import EVENT_TYPES
from work_assistant.modules.todos.infrastructure.repository import SqlTodosUnitOfWork
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry


@pytest.fixture
async def app(db: Database, migrated: str) -> AsyncIterator[FastAPI]:
    application = create_app(
        Settings(
            session_token=SecretStr(TEST_TOKEN),
            database_url=migrated,
            log_json=False,
            timezone="America/Sao_Paulo",
            jira_base_url="https://shippo.atlassian.net",
            _env_file=None,
        )
    )
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://t",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
    ) as c:
        yield c


async def add(client: httpx.AsyncClient, text_: str) -> dict[str, Any]:
    response = await client.post("/api/v1/todos", json={"text": text_})
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def titles(client: httpx.AsyncClient, view: str = "today") -> list[str]:
    response = await client.get("/api/v1/todos", params={"view": view})
    return [t["title"] for t in response.json()["items"]]


async def test_tod_fr_01_acceptance_quick_add(client: httpx.AsyncClient) -> None:
    todo = await add(client, "Review CET-88 !high @tomorrow")

    assert todo["title"] == "Review CET-88"
    assert todo["priority"] == "high"
    assert todo["status"] == "open"
    assert todo["links"] == [
        {
            "system": "jira",
            "key": "CET-88",
            "url": "https://shippo.atlassian.net/browse/CET-88",
        }
    ]
    assert await titles(client, "upcoming") == ["Review CET-88"]


async def test_tod_fr_01_parse_preview(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/v1/todos:parse", json={"text": "Read #study !low"})

    assert response.status_code == 200
    assert response.json() | {"due_date": None} == {
        "title": "Read",
        "priority": "low",
        "tags": ["study"],
        "due_date": None,
        "links": [],
    }
    assert await titles(client) == []

    bad = await client.post("/api/v1/todos:parse", json={"text": "#only-a-tag"})
    assert bad.status_code == 422
    assert bad.json()["code"] == "INVALID_VALUE"


async def test_tod_fr_03_acceptance_complete_reaches_the_activity_log(
    client: httpx.AsyncClient,
) -> None:
    todo = await add(client, "Ship it")

    done = await client.post(f"/api/v1/todos/{todo['id']}:complete", headers={"If-Match": "1"})

    assert done.status_code == 200
    assert done.json()["status"] == "done"
    assert await titles(client, "done") == ["Ship it"]
    for _ in range(100):
        entries = (await client.get("/api/v1/activity")).json()["items"]
        if any(e["kind"] == "todos.todo_completed" for e in entries):
            break
        await asyncio.sleep(0.05)
    completed = next(e for e in entries if e["kind"] == "todos.todo_completed")
    assert completed["item"] == {"module": "todos", "type": "todo", "id": todo["id"]}
    assert completed["summary"] == "Completed Ship it"


async def test_tod_fr_03_acceptance_delete_and_undo_restores_the_position(
    client: httpx.AsyncClient,
) -> None:
    first, _ = await add(client, "first"), await add(client, "second")

    deleted = await client.delete(f"/api/v1/todos/{first['id']}")
    assert deleted.status_code == 204
    assert await titles(client) == ["second"]

    restored = await client.post(f"/api/v1/todos/{first['id']}:restore")
    assert restored.json()["deleted"] is False
    assert await titles(client) == ["first", "second"]


async def test_tod_fr_03_reorder_including_to_the_top(client: httpx.AsyncClient) -> None:
    a, b, c = [await add(client, t) for t in ("a", "b", "c")]

    moved = await client.post(f"/api/v1/todos/{c['id']}:move", json={"before_id": a["id"]})
    assert moved.status_code == 200
    # The new first key ("Zz") sorts before "a0" only with byte order: the C collation.
    assert await titles(client) == ["c", "a", "b"]

    await client.post(f"/api/v1/todos/{a['id']}:move", json={"after_id": b["id"]})
    assert await titles(client) == ["c", "b", "a"]

    stale = await client.post(
        f"/api/v1/todos/{c['id']}:move", json={"after_id": a["id"], "before_id": b["id"]}
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "TODO_LIST_CHANGED"


async def test_tod_fr_03_edit_needs_the_current_version(client: httpx.AsyncClient) -> None:
    todo = await add(client, "Draft")
    url = f"/api/v1/todos/{todo['id']}"

    edited = await client.patch(
        url,
        json={"title": "Draft CET-5", "notes": "n", "tags": ["Docs"]},
        headers={"If-Match": "1"},
    )
    assert edited.status_code == 200
    body = edited.json()
    assert (body["title"], body["notes"], body["tags"], body["version"]) == (
        "Draft CET-5",
        "n",
        ["docs"],
        2,
    )
    assert body["links"][0]["key"] == "CET-5"

    stale = await client.patch(url, json={"title": "X"}, headers={"If-Match": "1"})
    assert stale.status_code == 412

    cleared = await client.patch(url, json={"notes": None}, headers={"If-Match": "2"})
    assert cleared.json()["notes"] is None


@pytest.mark.parametrize(
    "todo_id",
    ["0193a0c8-0000-7000-8000-000000000000", "not-an-id", "550e8400-e29b-41d4-a716-446655440000"],
)
async def test_unknown_or_malformed_ids_are_404(client: httpx.AsyncClient, todo_id: str) -> None:
    response = await client.get(f"/api/v1/todos/{todo_id}")

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


async def test_tod_fr_06_overdue_first_then_move_all_to_today(
    app: FastAPI, client: httpx.AsyncClient, db: Database
) -> None:
    await add(client, "today one")
    old = await add(client, "old")
    async with db.engine.begin() as conn:  # pretend it was planned for last week
        await conn.execute(
            text("UPDATE todos.todos SET due_date = due_date - 7 WHERE title = 'old'")
        )

    listed = (await client.get("/api/v1/todos")).json()["items"]
    assert [(t["title"], t["overdue"]) for t in listed] == [("old", True), ("today one", False)]
    summary = (await client.get("/api/v1/todos/summary")).json()
    assert summary == {"open_today": 1, "overdue": 1, "done_today": 0}

    moved = await client.post("/api/v1/todos:move-overdue-to-today")
    assert moved.json() == {"moved": 1}
    assert await titles(client, "overdue") == []
    assert (await client.get(f"/api/v1/todos/{old['id']}")).json()["overdue"] is False


async def test_purge_removes_only_todos_deleted_over_a_week_ago(
    client: httpx.AsyncClient, db: Database
) -> None:
    old, recent = await add(client, "old"), await add(client, "recent")
    for todo in (old, recent):
        await client.delete(f"/api/v1/todos/{todo['id']}")
    async with db.engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE todos.todos SET deleted_at = now() - interval '8 days' WHERE title = 'old'"
            )
        )
    registry = EventRegistry()
    registry.register(*EVENT_TYPES)

    async with SqlTodosUnitOfWork(db, registry) as uow:
        purged = await uow.todos.purge_deleted(datetime.now(UTC) - timedelta(days=7))
        await uow.commit()

    assert purged == 1
    assert (await client.get(f"/api/v1/todos/{recent['id']}")).status_code == 200
    assert (await client.get(f"/api/v1/todos/{old['id']}")).status_code == 404
