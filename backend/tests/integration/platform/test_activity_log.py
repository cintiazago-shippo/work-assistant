"""Activity log against Postgres: recording (idempotent), the HTTP API and the facade."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import func, select, text

from tests.conftest import TEST_TOKEN
from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings
from work_assistant.platform.activity.api import ACTIVITY_QUERIES
from work_assistant.platform.activity.application.use_cases import RecordActivity
from work_assistant.platform.activity.domain.entry import ActivityRecorded
from work_assistant.platform.activity.infrastructure.repository import SqlActivityUnitOfWork
from work_assistant.platform.activity.infrastructure.tables import entries
from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityRecord
from work_assistant.shared_kernel.domain.values import WorkItemRef
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.testing import FixedClock

MONDAY = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


@dataclass(frozen=True, kw_only=True)
class ThingDone(ActivityEvent):
    event_type: ClassVar[str] = "Things.ThingDone"
    title: str
    kind: str = "things.thing_done"

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            kind=self.kind,
            item=WorkItemRef("things", "thing", self.aggregate_id),
            summary=self.title,
        )


def done(title: str, at: datetime, kind: str = "things.thing_done") -> ThingDone:
    return ThingDone(aggregate_id=f"thing_{title}", occurred_at=at, title=title, kind=kind)


@pytest.fixture
def recorder(db: Database) -> RecordActivity:
    registry = EventRegistry()
    registry.register(ActivityRecorded)
    return RecordActivity(uow=lambda: SqlActivityUnitOfWork(db, registry), clock=FixedClock(MONDAY))


async def outbox_types(db: Database) -> list[str]:
    async with db.engine.connect() as conn:
        rows = await conn.execute(text("SELECT event_type FROM core.outbox ORDER BY position"))
        return [r[0] for r in rows]


async def test_a_redelivered_event_is_recorded_once(db: Database, recorder: RecordActivity) -> None:
    event = done("a", MONDAY)

    await recorder(event)
    await recorder(event)  # at-least-once delivery

    async with db.engine.connect() as conn:
        assert await conn.scalar(select(func.count()).select_from(entries)) == 1
    assert await outbox_types(db) == ["Activity.ActivityRecorded"]


# ---------------------------------------------------------------- through the app


@pytest.fixture
async def app(db: Database, migrated: str) -> AsyncIterator[FastAPI]:
    application = create_app(
        Settings(
            session_token=SecretStr(TEST_TOKEN),
            database_url=migrated,
            log_json=False,
            timezone="America/Sao_Paulo",
            _env_file=None,
        ),
        modules_package="tests.support.modules",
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


async def wait_for_entries(client: httpx.AsyncClient, count: int) -> list[dict[str, Any]]:
    for _ in range(100):
        items: list[dict[str, Any]] = (await client.get("/api/v1/activity")).json()["items"]
        if len(items) >= count:
            return items
        await asyncio.sleep(0.05)
    raise AssertionError(f"expected {count} activity entries")


async def test_a_module_event_reaches_the_activity_log(client: httpx.AsyncClient) -> None:
    saved = await client.post(
        "/api/v1/bookmarks", json={"title": "Clean Arch", "url": "https://ca.dev"}
    )

    [entry] = await wait_for_entries(client, 1)

    assert entry["kind"] == "bookmarks.bookmark_saved"
    assert entry["item"] == {"module": "bookmarks", "type": "bookmark", "id": saved.json()["id"]}
    assert entry["summary"] == "Saved Clean Arch"
    assert entry["metadata"] == {"url": "https://ca.dev"}


async def seed(app: FastAPI, events: list[ThingDone]) -> None:
    [loaded] = [m for m in app.state.application.modules if m.module.name == "activity"]
    app.state.application.core.event_registry().register(ThingDone)
    record = loaded.container.record_activity()
    for event in events:
        await record(event)


async def test_list_filters_by_period_and_kind_newest_first(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await seed(
        app,
        [
            done("sunday", MONDAY - timedelta(days=1)),
            done("monday", MONDAY),
            done("other", MONDAY + timedelta(hours=1), kind="things.thing_dropped"),
            done("tuesday", MONDAY + timedelta(days=1)),
        ],
    )

    week = {"from": "2026-12-07T00:00:00Z", "to": "2026-12-14T00:00:00Z"}
    listed = (await client.get("/api/v1/activity", params=week)).json()
    assert [e["summary"] for e in listed["items"]] == ["tuesday", "other", "monday"]

    only_done = (
        await client.get("/api/v1/activity", params={**week, "kind": "things.thing_done"})
    ).json()
    assert [e["summary"] for e in only_done["items"]] == ["tuesday", "monday"]


async def test_list_is_paginated_with_a_cursor(app: FastAPI, client: httpx.AsyncClient) -> None:
    await seed(app, [done(str(i), MONDAY + timedelta(minutes=i)) for i in range(5)])

    seen: list[str] = []
    cursor: str | None = None
    while True:
        params: dict[str, Any] = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = (await client.get("/api/v1/activity", params=params)).json()
        seen += [e["summary"] for e in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break

    assert seen == ["4", "3", "2", "1", "0"]


async def test_invalid_bounds_are_a_problem(client: httpx.AsyncClient) -> None:
    response = await client.get(
        "/api/v1/activity", params={"from": "2026-12-08T00:00:00Z", "to": "2026-12-07T00:00:00Z"}
    )

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")


async def test_the_facade_counts_and_lists_a_period(app: FastAPI) -> None:
    await seed(
        app,
        [
            done("a", MONDAY),
            done("b", MONDAY + timedelta(hours=2)),
            done("c", MONDAY + timedelta(hours=3), kind="things.thing_dropped"),
            done("late", MONDAY + timedelta(days=1)),
        ],
    )
    queries = app.state.application.core.facades().get(ACTIVITY_QUERIES)
    day = {"start": MONDAY - timedelta(hours=12), "end": MONDAY + timedelta(hours=12)}

    assert await queries.count_by_kind(**day) == {
        "things.thing_done": 2,
        "things.thing_dropped": 1,
    }
    assert await queries.count_by_kind(**day, kinds=["things.thing_dropped"]) == {
        "things.thing_dropped": 1
    }
    assert [e.summary for e in await queries.entries(**day)] == ["a", "b", "c"]
