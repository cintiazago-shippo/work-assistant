"""Goals end to end: todos -> activity log -> automatic goal progress (F6 PRF-FR-01..03)."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import date, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import text

from tests.conftest import TEST_TOKEN
from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings
from work_assistant.shared_kernel.infrastructure.db import Database

GOALS = "/api/v1/performance/goals"


@pytest.fixture
async def app(db: Database, migrated: str) -> AsyncIterator[FastAPI]:
    application = create_app(
        Settings(
            session_token=SecretStr(TEST_TOKEN),
            database_url=migrated,
            log_json=False,
            timezone="America/Sao_Paulo",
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


async def eventually(check: Callable[[], Awaitable[bool]], what: str) -> None:
    for _ in range(100):
        if await check():
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"timed out waiting for: {what}")


async def create_goal(client: httpx.AsyncClient, **body: Any) -> dict[str, Any]:
    response = await client.post(GOALS, json=body)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def goal(client: httpx.AsyncClient, goal_id: str) -> dict[str, Any]:
    fetched: dict[str, Any] = (await client.get(f"{GOALS}/{goal_id}")).json()
    return fetched


async def add_todo(client: httpx.AsyncClient, title: str) -> str:
    todo_id: str = (await client.post("/api/v1/todos", json={"text": title})).json()["id"]
    return todo_id


async def outbox_types(db: Database) -> list[str]:
    async with db.engine.connect() as conn:
        rows = await conn.execute(text("SELECT event_type FROM core.outbox ORDER BY position"))
        return [r[0] for r in rows]


async def test_acceptance_day_goal_close_3_todos(client: httpx.AsyncClient, db: Database) -> None:
    todos = [await add_todo(client, f"todo {i}") for i in range(3)]
    created = await create_goal(
        client, title="Close 3 todos", period="day", kind="todos_closed", target=3
    )
    assert (created["progress"], created["achieved"]) == (0, False)

    for todo_id in todos:
        await client.post(f"/api/v1/todos/{todo_id}:complete")

    async def done() -> bool:
        return bool((await goal(client, created["id"]))["achieved"])

    await eventually(done, "the goal reaches 3/3")
    assert (await goal(client, created["id"]))["progress"] == 3
    types = await outbox_types(db)
    assert "Performance.GoalProgressed" in types
    assert types.count("Performance.GoalAchieved") == 1

    # Unchecking a todo lowers the progress again.
    await client.post(f"/api/v1/todos/{todos[0]}:reopen")

    async def lowered() -> bool:
        return bool((await goal(client, created["id"]))["progress"] == 2)

    await eventually(lowered, "the goal goes back to 2/3")


async def test_todos_closed_before_the_goal_count(client: httpx.AsyncClient) -> None:
    todo_id = await add_todo(client, "early bird")
    await client.post(f"/api/v1/todos/{todo_id}:complete")

    async def logged() -> bool:
        entries = (await client.get("/api/v1/activity")).json()["items"]
        return bool(any(e["kind"] == "todos.todo_completed" for e in entries))

    await eventually(logged, "the completion reaches the activity log")
    created = await create_goal(
        client, title="Close todos this week", period="week", kind="todos_closed", target=5
    )

    assert created["progress"] == 1
    assert created["period"]["kind"] == "week"


async def test_acceptance_week_goal_merge_3_prs_by_hand(client: httpx.AsyncClient) -> None:
    created = await create_goal(
        client, title="Merge 3 PRs", period="week", kind="counter", target=3
    )
    url = f"{GOALS}/{created['id']}:progress"

    for progress in (1, 2, 3):
        response = await client.post(url, json={"progress": progress})
        assert response.status_code == 200
    body = response.json()
    assert (body["progress"], body["target"], body["achieved"]) == (3, 3, True)

    both = await client.post(url, json={"progress": 1, "done": True})
    assert both.status_code == 422
    checkbox_only = await client.post(url, json={"done": True})
    assert checkbox_only.status_code == 409


async def test_prf_fr_03_list_with_roll_up(client: httpx.AsyncClient) -> None:
    month = await create_goal(client, title="Ship the MVP", period="month", kind="checkbox")
    week = await create_goal(
        client,
        title="Finish M1",
        period="week",
        kind="checkbox",
        parent_id=month["id"],
    )
    day = await create_goal(
        client, title="Goals UI", period="day", kind="checkbox", parent_id=week["id"]
    )
    tomorrow = (date.fromisoformat(day["period"]["start"]) + timedelta(days=1)).isoformat()
    await create_goal(client, title="Later", period="day", kind="checkbox", date=tomorrow)

    overview = (await client.get(GOALS)).json()

    assert overview["day"]["start"] == day["period"]["start"]
    assert {g["title"]: g["parent_id"] for g in overview["goals"]} == {
        "Ship the MVP": None,
        "Finish M1": month["id"],
        "Goals UI": week["id"],
    }
    later = (await client.get(GOALS, params={"date": tomorrow})).json()
    assert "Later" in [g["title"] for g in later["goals"]]

    wrong = await client.post(
        GOALS,
        json={"title": "x", "period": "month", "kind": "checkbox", "parent_id": day["id"]},
    )
    assert wrong.status_code == 422


async def test_edit_with_if_match_and_archive(client: httpx.AsyncClient) -> None:
    created = await create_goal(client, title="Read", period="day", kind="counter", target=2)
    url = f"{GOALS}/{created['id']}"

    edited = await client.patch(url, json={"title": "Read 2 papers"}, headers={"If-Match": "1"})
    assert edited.json()["title"] == "Read 2 papers"
    stale = await client.patch(url, json={"title": "x"}, headers={"If-Match": "1"})
    assert stale.status_code == 412

    assert (await client.delete(url)).status_code == 204
    assert (await client.get(GOALS)).json()["goals"] == []
    assert (await client.get(url)).json()["status"] == "archived"


async def test_s2_9_restore_undoes_archive_and_recounts(client: httpx.AsyncClient) -> None:
    created = await create_goal(
        client, title="Close 2 todos", period="day", kind="todos_closed", target=2
    )
    url = f"{GOALS}/{created['id']}"
    assert (await client.delete(url)).status_code == 204

    # Closed while the goal is archived: not counted until it is restored.
    todo_id = await add_todo(client, "while archived")
    await client.post(f"/api/v1/todos/{todo_id}:complete")

    async def logged() -> bool:
        entries = (await client.get("/api/v1/activity")).json()["items"]
        return bool(any(e["kind"] == "todos.todo_completed" for e in entries))

    await eventually(logged, "the completion reaches the activity log")
    assert (await client.get(url)).json()["progress"] == 0

    restored = await client.post(f"{url}:restore")
    assert restored.status_code == 200
    assert restored.json()["status"] == "active"
    assert restored.json()["progress"] == 1
    assert [g["id"] for g in (await client.get(GOALS)).json()["goals"]] == [created["id"]]

    again = await client.post(f"{url}:restore")  # already active: unchanged
    assert again.json()["version"] == restored.json()["version"]
