"""Impact end to end (S3.5.1): a fake GitHub → Refresh → the PRs and reviews with size and
flow, the summary and the import status (IMP-FR-01, 03, 11, 12, 17; IMP-NFR-01)."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from datetime import date, timedelta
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

ME = "cintiazago-shippo"
API = "/api/v1/impact"


def first_of_last_month() -> date:
    first_this = date.today().replace(day=1)
    return (first_this - timedelta(days=1)).replace(day=1)


def item(number: int, author: str, merged: str | None, *, state: str = "closed") -> dict[str, Any]:
    return {
        "repository_url": "https://api.github.com/repos/goshippo/rating",
        "number": number,
        "title": f"PR {number}",
        "user": {"login": author, "type": "Bot" if author.endswith("[bot]") else "User"},
        "html_url": f"https://github.com/goshippo/rating/pull/{number}",
        "state": state,
        "created_at": f"{merged or '2026-12-10'}T08:00:00Z"
        if not merged
        else f"{merged}T08:00:00Z",
        "updated_at": f"{merged or '2026-12-10'}T20:00:00Z",
        "pull_request": {"merged_at": f"{merged}T18:00:00Z" if merged else None},
    }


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


async def refreshed(client: httpx.AsyncClient) -> dict[str, Any]:
    started = await client.post(f"{API}:refresh")
    assert started.status_code == 200, started.text
    status: dict[str, Any] = started.json()
    for _ in range(300):
        status = (await client.get(f"{API}/status")).json()
        if not status["running"]:
            break
        await asyncio.sleep(0.05)
    assert not status["running"], status
    return status


async def test_imp_fr_01_refresh_imports_prs_and_reviews_with_size_and_flow(
    client: httpx.AsyncClient, fake: FakeGitHubState, db: Database
) -> None:
    month = first_of_last_month()
    merged = (month + timedelta(days=9)).isoformat()
    before = (await client.get(f"{API}/status")).json()
    assert (before["backfilled"], before["last_success_at"]) == (False, None)

    fake.search = {
        "merged": [item(233, ME, merged), item(9, "dependabot[bot]", merged)],
        "reviewed": [item(301, "ana", merged)],
    }
    opened = (month + timedelta(days=7)).isoformat()
    fake.pulls[233] = {
        "state": "merged",
        "author": ME,
        "created_at": f"{opened}T08:00:00Z",
        "merged_at": f"{merged}T18:00:00Z",
        "additions": 120,
        "deletions": 30,
        "files": ["src/rates.py", "tests/test_rates.py", "README.md"],
        "commits": [
            [f"{opened}T06:00:00Z", f"{opened}T06:00:00Z"],
            [f"{merged}T10:00:00Z", f"{merged}T10:00:00Z"],
        ],
        "reviews": [
            {
                "user": {"login": "bob"},
                "state": "CHANGES_REQUESTED",
                "submitted_at": f"{opened}T12:00:00Z",
            },
            {"user": {"login": "bob"}, "state": "APPROVED", "submitted_at": f"{merged}T12:00:00Z"},
        ],
        "review_comments": ["bob", "bob", ME],
        "conversation": ["ci[bot]"],
    }
    fake.pulls[301] = {
        "state": "merged",
        "author": "ana",
        "reviews": [
            {"user": {"login": ME}, "state": "APPROVED", "submitted_at": f"{merged}T12:00:00Z"}
        ],
        "review_comments": [ME, ME],
        "conversation": [],
    }

    status = await refreshed(client)
    assert status["last_error"] is None, status
    assert (status["backfilled"], status["prs"], status["reviews"]) == (True, 1, 1)
    assert any("merged:" in q and "org:goshippo" in q for q in fake.queries)

    last = (date.today().replace(day=1) - timedelta(days=1)).isoformat()
    period = {"from": month.isoformat(), "to": last}
    [pr] = (await client.get(f"{API}/deliveries", params=period)).json()
    assert pr["external_id"] == "goshippo/rating#233"
    assert (pr["additions"], pr["deletions"], pr["files"], pr["test_files"]) == (120, 30, 3, 1)
    assert (pr["review_rounds"], pr["review_comments"], pr["reviewers"]) == (2, 2, ["bob"])
    assert pr["cycle_time_s"] == 2 * 86400 + 12 * 3600  # first commit 06:00 → merged 18:00
    assert pr["stacked"] is False

    [review] = (await client.get(f"{API}/reviews", params=period)).json()
    assert (review["author"], review["states"], review["comments"]) == ("ana", ["APPROVED"], 2)

    summary = (await client.get(f"{API}/summary", params=period)).json()
    assert summary["numbers"]["prs_merged"] == 1
    assert summary["numbers"]["prs_reviewed"] == 1
    assert summary["numbers"]["tests_pct"] == 33
    assert summary["previous"]["prs_merged"] == 0

    # A second refresh finds nothing new: the PR's details aren't read again
    fake.pulls[233]["additions"] = 999
    await refreshed(client)
    [again] = (await client.get(f"{API}/deliveries", params=period)).json()
    assert again["additions"] == 120

    async with db.engine.connect() as conn:
        kinds = (await conn.execute(text("SELECT event_type FROM core.outbox"))).scalars().all()
    assert "Impact.ImportFinished" in kinds


async def test_imp_nfr_04_signed_out_keeps_everything_and_says_what_to_run(
    client: httpx.AsyncClient, fake: FakeGitHubState
) -> None:
    fake.token = "something-else"  # gh's token is refused
    status = await refreshed(client)
    assert status["last_error"] is not None
    assert "gh auth" in status["last_error"]
    assert status["backfilled"] is False


async def test_periods_are_checked(client: httpx.AsyncClient) -> None:
    bad = await client.get(f"{API}/deliveries", params={"from": "2026-12-02", "to": "2026-12-01"})
    assert bad.status_code == 422
