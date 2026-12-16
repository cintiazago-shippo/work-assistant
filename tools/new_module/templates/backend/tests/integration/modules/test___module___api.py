"""{{label}} end to end: HTTP -> use case -> Postgres -> outbox (generated, extend it)."""

from collections.abc import AsyncIterator

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import text

from tests.conftest import TEST_TOKEN
from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings
from work_assistant.shared_kernel.infrastructure.db import Database


@pytest.fixture
async def client(db: Database, migrated: str) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(
        Settings(
            session_token=SecretStr(TEST_TOKEN),
            database_url=migrated,
            log_json=False,
            timezone="UTC",
            _env_file=None,
        )
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://t",
            headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        ) as c,
    ):
        yield c


async def test_create_list_and_get(client: httpx.AsyncClient, db: Database) -> None:
    created = await client.post("/api/v1/{{module}}", json={"title": "First"})
    assert created.status_code == 201
    item = created.json()

    listed = await client.get("/api/v1/{{module}}")
    fetched = await client.get(f"/api/v1/{{module}}/{item['id']}")

    assert [i["title"] for i in listed.json()] == ["First"]
    assert fetched.json() == item
    async with db.engine.connect() as conn:
        event_types = (await conn.execute(text("SELECT event_type FROM core.outbox"))).scalars()
        # Other modules write events too (e.g. Performance.DayOpened at startup): keep ours.
        ours = [t for t in event_types if t.startswith("{{Module}}.")]
        assert ours == ["{{Module}}.{{Entity}}Created"]


async def test_errors_are_problem_details(client: httpx.AsyncClient) -> None:
    blank = await client.post("/api/v1/{{module}}", json={"title": "   "})
    missing = await client.get("/api/v1/{{module}}/01a25650-0000-7000-8000-000000000000")

    assert (blank.status_code, blank.json()["code"]) == (422, "INVALID_VALUE")
    assert (missing.status_code, missing.json()["code"]) == (404, "NOT_FOUND")
