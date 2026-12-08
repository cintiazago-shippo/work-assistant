"""End to end through a plugged-in module: HTTP -> use case -> Postgres -> outbox -> handler."""

import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from tests.conftest import TEST_TOKEN
from tests.support.modules.bookmarks.container import BookmarksContainer
from tests.support.modules.bookmarks.infrastructure.repository import InMemoryNotifier
from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings
from work_assistant.shared_kernel.infrastructure.db import Database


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


def notifier(app: FastAPI) -> InMemoryNotifier:
    [loaded] = [m for m in app.state.application.modules if m.module.name == "bookmarks"]
    container: BookmarksContainer = loaded.container
    result: InMemoryNotifier = container.notifier()
    return result


async def test_save_get_rename_and_event_handler(app: FastAPI, client: httpx.AsyncClient) -> None:
    created = await client.post(
        "/api/v1/bookmarks", json={"title": "Clean Arch", "url": "https://ca.dev"}
    )
    assert created.status_code == 201
    bookmark = created.json()
    assert bookmark["version"] == 1

    fetched = await client.get(f"/api/v1/bookmarks/{bookmark['id']}")
    assert fetched.json()["title"] == "Clean Arch"

    renamed = await client.patch(
        f"/api/v1/bookmarks/{bookmark['id']}", json={"title": "DDD"}, headers={"If-Match": "1"}
    )
    assert renamed.status_code == 200
    assert renamed.json()["version"] == 2

    stale = await client.patch(
        f"/api/v1/bookmarks/{bookmark['id']}", json={"title": "X"}, headers={"If-Match": "1"}
    )
    assert stale.status_code == 412
    assert stale.json()["code"] == "CONCURRENCY_CONFLICT"

    # After commit the outbox delivers BookmarkSaved to the module's handlers; one of them
    # enqueues the verify_link job, which the background worker then runs.
    expected = {"Saved: Clean Arch", "Checked: https://ca.dev"}
    for _ in range(100):
        if set(notifier(app).messages) >= expected:
            break
        await asyncio.sleep(0.05)
    # The scheduled daily_digest (weekdays 18:00) may also run if the test runs then.
    messages = [m for m in notifier(app).messages if not m.startswith("Digest for")]
    assert sorted(messages) == sorted(expected)


async def test_domain_errors_become_problem_responses(client: httpx.AsyncClient) -> None:
    invalid = await client.post("/api/v1/bookmarks", json={"title": "x", "url": "ftp://nope"})
    missing = await client.get("/api/v1/bookmarks/01a25650-0000-7000-8000-000000000000")

    assert (invalid.status_code, invalid.json()["code"]) == (422, "INVALID_VALUE")
    assert (missing.status_code, missing.json()["code"]) == (404, "NOT_FOUND")
