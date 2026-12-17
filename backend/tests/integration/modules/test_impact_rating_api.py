"""The complexity rating end to end (S3.5.3): a fake GitHub → Refresh → the job rates the new PR
with a scripted ``complexity-rater`` → my level, Re-rate keeps it, clearing it, the level
definitions and the progress (IMP-FR-04, IMP-FR-05, M3.5-D6, D17, D19)."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from tests.conftest import TEST_TOKEN
from tests.integration.modules.test_impact_api import ME, first_of_last_month, item, refreshed
from tests.support.fake_github import FakeGitHubState, fake_gh, running_fake_github
from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings
from work_assistant.shared_kernel.infrastructure.db import Database

API = "/api/v1/impact"
# The rater without AI: always Medium.
SCRIPTED_RATER = """
id: complexity-rater
name: Complexity rater (scripted)
description: Test double.
runtime: scripted
workspace: none
prompt: "{{ instructions }}"
limits: {max_cost_usd: 0.25}
script:
  - delay: 0
  - cost: 0.03
  - output: {level: medium, reason: "2 layers of one service, 50% tests"}
  - summary: Rated.
"""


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
    (tmp_path / "data" / "agents").mkdir(parents=True)
    (tmp_path / "data" / "agents" / "complexity-rater.yaml").write_text(SCRIPTED_RATER)
    application = create_app(
        Settings(
            session_token=SecretStr(TEST_TOKEN),
            database_url=migrated,
            log_json=False,
            timezone="UTC",
            data_dir=tmp_path / "data",
            github_api_url=fake.base_url,
            impact_backfill_months=1,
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


async def the_pr(client: httpx.AsyncClient, *, until: str | None = None) -> dict[str, Any]:
    month = first_of_last_month()
    last = (month.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    pr: dict[str, Any] = {}
    for _ in range(200):
        rows = (await client.get(f"{API}/deliveries?from={month}&to={last}")).json()
        assert len(rows) == 1, rows
        pr = rows[0]
        if until is None or pr["rating"]["state"] == until:
            return pr
        await asyncio.sleep(0.05)
    raise AssertionError(f"never {until}: {pr['rating']}")


async def test_imp_fr_04_05_a_new_pr_is_rated_once_and_my_level_sticks(
    client: httpx.AsyncClient, fake: FakeGitHubState
) -> None:
    merged = (first_of_last_month() + timedelta(days=9)).isoformat()
    fake.search = {"merged": [item(233, ME, merged)], "reviewed": []}
    fake.pulls[233] = {
        "state": "merged",
        "author": ME,
        "body": "Warm the cache after deploy.",
        "files": ["src/cache.py", "tests/test_cache.py", "uv.lock"],
        "conversation": [],
    }

    await refreshed(client)
    pr = await the_pr(client, until="rated")  # the job rated what the import added (M3.5-D17)

    rating = pr["rating"]
    assert rating["level"] == rating["ai_level"] == "medium"
    assert rating["reason"] == "2 layers of one service, 50% tests"
    assert (rating["model"], rating["cost_usd"], rating["my_level"]) == ("Sonnet", 0.03, None)
    status = (await client.get(f"{API}/status")).json()
    assert status["rating"] == {
        "waiting": 0,
        "rating": 0,
        "rated": 1,
        "failed": 0,
        "spent_today_usd": 0.03,
        "daily_cap_usd": 5.0,
    }

    # My level (IMP-FR-05); a stale version is refused
    mine = await client.put(
        f"{API}/deliveries/{pr['id']}/level", json={"level": "low", "version": pr["version"]}
    )
    assert mine.status_code == 200, mine.text
    assert (mine.json()["rating"]["level"], mine.json()["rating"]["ai_level"]) == ("low", "medium")
    stale = await client.put(
        f"{API}/deliveries/{pr['id']}/level", json={"level": "high", "version": pr["version"]}
    )
    assert stale.status_code == 412

    # Re-rate keeps my level (M3.5-D19); a second Rate while one runs is refused
    started = await client.post(f"{API}/deliveries/{pr['id']}:rate")
    assert started.status_code == 202, started.text
    assert started.json()["rating"]["state"] == "rating"
    again = await client.post(f"{API}/deliveries/{pr['id']}:rate")
    assert again.status_code in (202, 409)  # 409 unless the scripted run already ended
    pr = await the_pr(client, until="rated")
    assert (pr["rating"]["level"], pr["rating"]["my_level"]) == ("low", "low")

    cleared = await client.put(f"{API}/deliveries/{pr['id']}/level", json={"level": None})
    assert cleared.json()["rating"]["level"] == "medium"

    missing = await client.post(
        f"{API}/deliveries/delivery_0193b0a0-0000-7000-8000-00000000000a:rate"
    )
    assert missing.status_code == 404


async def test_the_level_definitions(client: httpx.AsyncClient) -> None:
    levels = (await client.get(f"{API}/levels")).json()
    assert [(lv["level"], lv["label"], lv["weight"]) for lv in levels] == [
        ("low", "Low", 1),
        ("medium", "Medium", 2),
        ("high", "High", 3),
        ("very_high", "Very high", 5),
    ]
    assert levels[0]["definition"].startswith("A small, local change")
