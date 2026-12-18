"""The review queue end to end (S5.1): a fake GitHub → ``POST /reviews/queue:refresh`` →
Postgres → ``GET /reviews/queue``; snooze, move, a PR leaving, GitHub signed out
(REV-FR-01, 02, M5-D1, P1, P2)."""

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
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

API = "/api/v1/reviews"


def found(number: int, repo: str = "webhooks") -> dict[str, Any]:
    """A search hit as GitHub sends it."""
    return {
        "repository_url": f"https://api.github.com/repos/goshippo/{repo}",
        "number": number,
        "title": f"PR {number}",
        "user": {"login": "ana"},
        "html_url": f"https://github.com/goshippo/{repo}/pull/{number}",
        "updated_at": "2026-12-16T12:00:00Z",
        "draft": False,
    }


def hours_ago(hours: float) -> str:
    return (datetime.now(UTC) - timedelta(hours=hours)).isoformat()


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


async def refresh(client: httpx.AsyncClient) -> dict[str, Any]:
    answer = await client.post(f"{API}/queue:refresh")
    assert answer.status_code == 200, answer.text
    queue: dict[str, Any] = answer.json()
    return queue


async def test_rev_fr_01_02_the_queue_from_github_in_score_order(
    client: httpx.AsyncClient, fake: FakeGitHubState, db: Database
) -> None:
    fake.search = {"review": [found(418), found(7, "billing"), found(9, "api"), found(3, "api")]}
    fake.pulls[418] = {
        "draft": False,
        "additions": 412,
        "deletions": 88,
        "requested_at": hours_ago(1),
    }
    fake.pulls[7] = {
        "draft": False,
        "requested": [],
        "teams": ["payments"],
        "labels": ["urgent"],
        "additions": 90,
        "deletions": 4,
        "requested_at": hours_ago(2),
        "head": "feat/refunds",
    }
    fake.pulls[11] = {"base": "feat/refunds"}  # stacked on #7
    fake.pulls[9] = {
        "draft": False,
        "ci": "failure",
        "additions": 900,
        "deletions": 400,
        "requested_at": hours_ago(3),
    }
    fake.pulls[3] = {"draft": True}

    q = await refresh(client)

    assert any("review-requested:@me" in x and "org:goshippo" in x for x in fake.queries)
    assert [i["number"] for i in q["items"]] == [7, 418, 9]
    assert [i["number"] for i in q["drafts"]] == [3]
    refunds = q["items"][0]
    assert (refunds["to_me"], refunds["teams"], refunds["labels"], refunds["stacked"]) == (
        False,
        ["goshippo/payments"],
        ["urgent"],
        1,
    )
    assert [r["label"] for r in refunds["reasons"]] == [
        "Waiting 2 h",
        "Label urgent",
        "1 open PR stacked on it",
        "CI passing",
        "Size +90 / \u22124",
    ]
    assert refunds["score"] == 2 + 30 + 12 + 10 + 10
    assert q["items"][2]["ci"] == "failing"
    assert q["synced_at"] is not None
    assert q["sync"] == {"running": False, "error": None, "reset_at": None}
    assert (await client.get(f"{API}/queue")).json()["items"] == q["items"]

    async with db.session() as s:
        rows = (await s.execute(text("SELECT count(*) FROM reviews.review_requests"))).scalar()
        events = (
            await s.execute(
                text(
                    "SELECT count(*) FROM core.outbox WHERE event_type = 'Reviews.ReviewRequested'"
                )
            )
        ).scalar()
    assert (rows, events) == (4, 4)


async def test_snooze_move_and_a_pr_leaving(
    client: httpx.AsyncClient, fake: FakeGitHubState
) -> None:
    fake.search = {"review": [found(1), found(2), found(3)]}
    for n, h in ((1, 30), (2, 20), (3, 10)):
        fake.pulls[n] = {"draft": False, "requested_at": hours_ago(h)}
    q = await refresh(client)
    ids = {i["number"]: i["id"] for i in q["items"]}
    assert list(ids) == [1, 2, 3]

    moved = await client.post(f"{API}/{ids[3]}:move", json={"before_id": ids[1]})
    assert moved.status_code == 200, moved.text
    assert [i["number"] for i in moved.json()["items"]] == [3, 1, 2]
    both = await client.post(f"{API}/{ids[3]}:move", json={"before_id": ids[1], "after_id": ids[2]})
    assert both.status_code == 409

    until = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    snoozed = (await client.post(f"{API}/{ids[1]}:snooze", json={"until": until})).json()
    assert ([i["number"] for i in snoozed["items"]], snoozed["snoozed"]) == ([3, 2], 1)
    sleeping = (await client.get(f"{API}/queue/snoozed")).json()["items"]
    assert [i["number"] for i in sleeping] == [1]
    assert sleeping[0]["snooze"]["until"] is not None
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    assert (await client.post(f"{API}/{ids[2]}:snooze", json={"until": past})).status_code == 409
    back = (await client.post(f"{API}/{ids[1]}:unsnooze")).json()
    assert back["snoozed"] == 0
    tomorrow = await client.post(f"{API}/{ids[1]}:snooze", json={"until_tomorrow": True})
    assert tomorrow.json()["snoozed"] == 1
    await client.post(f"{API}/{ids[1]}:unsnooze")
    unmoved = (await client.post(f"{API}/{ids[3]}:unmove")).json()
    assert [i["number"] for i in unmoved["items"]] == [1, 2, 3]

    fake.search = {"review": [found(1), found(2)]}
    q = await refresh(client)
    assert [i["number"] for i in q["items"]] == [1, 2]
    assert (
        await client.post(f"{API}/{ids[3]}:snooze", json={"until_new_commits": True})
    ).status_code == 409
    assert (await client.post(f"{API}/not-an-id:unsnooze")).status_code == 404


async def test_signed_out_keeps_the_queue_and_says_why(
    client: httpx.AsyncClient, fake: FakeGitHubState
) -> None:
    fake.search = {"review": [found(5)]}
    fake.pulls[5] = {"draft": False}
    first = await refresh(client)
    fake.token = "expired"

    q = await refresh(client)

    assert [i["number"] for i in q["items"]] == [5]
    assert q["synced_at"] == first["synced_at"]
    assert "gh auth refresh" in q["sync"]["error"]


async def test_without_read_org_every_requested_team_is_shown(
    client: httpx.AsyncClient, fake: FakeGitHubState
) -> None:
    fake.teams = None
    fake.search = {"review": [found(8)]}
    fake.pulls[8] = {"draft": False, "requested": [], "teams": ["platform", "payments"]}
    [item] = (await refresh(client))["items"]
    assert item["teams"] == ["goshippo/platform", "goshippo/payments"]
