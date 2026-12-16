"""The day and its summary end to end (F6 PRF-FR-11, M4-D4, M4-D7, S4.1)."""

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import text

from tests.conftest import TEST_TOKEN
from tests.support.fake_github import FakeGitHubState, fake_gh, running_fake_github
from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings
from work_assistant.shared_kernel.infrastructure.db import Database

DAYS = "/api/v1/performance/days"
ME = "cintiazago-shippo"


@pytest.fixture
def fake() -> Iterator[FakeGitHubState]:
    with running_fake_github() as state:
        yield state


@pytest.fixture
async def app(
    db: Database,
    migrated: str,
    fake: FakeGitHubState,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[FastAPI]:
    monkeypatch.setenv("WA_GH_CLI", str(fake_gh(tmp_path)))
    application = create_app(
        Settings(
            session_token=SecretStr(TEST_TOKEN),
            database_url=migrated,
            log_json=False,
            timezone="America/Sao_Paulo",
            data_dir=tmp_path / "data",
            github_api_url=fake.base_url,
            github_orgs="goshippo, shippo-labs",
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
        timeout=30,
    ) as c:
        yield c


async def add_todo(client: httpx.AsyncClient, text_: str) -> str:
    response = await client.post("/api/v1/todos", json={"text": text_})
    assert response.status_code == 201, response.text
    todo_id: str = response.json()["id"]
    return todo_id


async def today(client: httpx.AsyncClient) -> dict[str, Any]:
    response = await client.get(f"{DAYS}/today")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_prf_fr_11_today_counts_todos_added_done_and_unfinished(
    client: httpx.AsyncClient,
) -> None:
    opened = await today(client)  # startup opened the day with an empty Today list
    assert opened["status"] == "open"
    assert opened["planned"] == []

    first = await add_todo(client, "Review the webhooks PR !high")
    await add_todo(client, "Reply to Ana")
    await client.post(f"/api/v1/todos/{first}:complete")

    day = await today(client)
    todos = day["summary"]["todos"]
    assert (todos["planned"], todos["done_total"], todos["added_done"]) == (0, 1, 1)
    assert [(t["title"], t["done"]) for t in todos["added"]] == [
        ("Review the webhooks PR", True),
        ("Reply to Ana", False),
    ]
    assert [t["title"] for t in todos["unfinished"]] == ["Reply to Ana"]
    assert day["summary"]["stats"]["todos_added"] == 2
    start = datetime.fromisoformat(day["start"])
    assert start.astimezone(UTC).time().hour == 7  # 04:00 in São Paulo


async def test_m4_d7_a_day_opened_later_takes_the_today_list(
    client: httpx.AsyncClient, db: Database
) -> None:
    await add_todo(client, "Write the CET-88 plan review")
    async with db.engine.begin() as conn:
        await conn.execute(text("DELETE FROM performance.daily_reviews"))

    day = await today(client)

    assert [p["title"] for p in day["planned"]] == ["Write the CET-88 plan review"]
    assert day["summary"]["todos"]["planned"] == 1
    assert day["summary"]["todos"]["added"] == []  # planned todos don't count as added


def item(number: int, repo: str, author: str, *, merged: bool = False) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat()
    return {
        "number": number,
        "title": f"PR {number}",
        "repository_url": f"https://api.github.com/repos/goshippo/{repo}",
        "user": {"login": author},
        "html_url": f"https://github.com/goshippo/{repo}/pull/{number}",
        "updated_at": now,
        "created_at": now,
        "pull_request": {"merged_at": now if merged else None},
    }


async def test_m4_d4_github_merged_opened_and_my_reviews(
    client: httpx.AsyncClient, fake: FakeGitHubState
) -> None:
    fake.search = {
        "merged": [item(87, "rateService", ME, merged=True)],
        "authored": [item(412, "rating", ME)],
        "reviewed": [item(405, "webhooks", "ana")],
    }
    mine = {
        "user": {"login": ME},
        "state": "APPROVED",
        "submitted_at": datetime.now(UTC).isoformat(),
    }
    fake.pulls[405] = {"reviews": [mine, "COMMENTED"]}

    response = await client.post(f"{DAYS}/today:refresh-github")
    assert response.status_code == 200, response.text
    github = response.json()["summary"]["github"]

    assert github["status"] == "ok"
    assert [(p["repo"], p["number"]) for p in github["merged"]] == [("goshippo/rateService", 87)]
    assert [p["number"] for p in github["opened"]] == [412]
    assert [(r["number"], r["author"], r["states"]) for r in github["reviews"]] == [
        (405, "ana", ["APPROVED"])
    ]
    assert all("org:goshippo org:shippo-labs" in q for q in fake.queries)
    stats = response.json()["summary"]["stats"]
    assert (stats["prs_merged"], stats["prs_opened"], stats["reviews"]) == (1, 1, 1)


async def test_github_unreachable_leaves_the_rest(
    client: httpx.AsyncClient, fake: FakeGitHubState
) -> None:
    fake.token = "gho_other"  # gh's token is refused
    day = (await client.post(f"{DAYS}/today:refresh-github")).json()
    assert day["summary"]["github"]["status"] == "unavailable"
    assert "gh auth refresh" in day["summary"]["github"]["reason"]
    assert day["summary"]["stats"]["prs_merged"] is None
    assert day["status"] == "open"


async def test_past_future_and_bad_dates(client: httpx.AsyncClient) -> None:
    past = await client.get(f"{DAYS}/{date.today() - timedelta(days=30)}")
    assert past.status_code == 200
    assert past.json()["status"] == "none"
    future = await client.get(f"{DAYS}/{date.today() + timedelta(days=3)}")
    assert future.status_code == 422
    assert (await client.get(f"{DAYS}/yesterday")).status_code == 422
