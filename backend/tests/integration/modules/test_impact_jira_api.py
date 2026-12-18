"""Impact + Jira end to end (S3.5.2): a fake Atlassian MCP and a fake GitHub → Refresh →
my tickets (assignee, Copilot, a Done Epic, one my PR mentions) with their PRs, and nothing
written to Jira (IMP-FR-02, IMP-NFR-01, M3.5-D12..D15)."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi import FastAPI

from tests.conftest import TEST_TOKEN
from tests.integration.modules.test_impact_api import ME, item
from tests.integration.platform.test_agent_runs import make_settings
from tests.integration.platform.test_atlassian import (  # noqa: F401 - fixtures
    SITE,
    connected,
    fake,
    keychain,
)
from tests.support.fake_atlassian import CALLS
from tests.support.fake_github import FakeGitHubState, fake_gh, running_fake_github
from tests.support.fake_oauth_mcp import FakeOAuthState, free_port
from work_assistant.shared_kernel.infrastructure.db import Database

API = "/api/v1/impact"


@pytest.fixture
def github() -> Iterator[FakeGitHubState]:
    with running_fake_github() as state:
        yield state


@pytest.fixture
async def base_url(  # noqa: PLR0917 - pytest fixtures
    db: Database,
    migrated: str,
    tmp_path: Path,
    keychain: Any,  # noqa: F811
    fake: FakeOAuthState,  # noqa: F811
    github: FakeGitHubState,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[str]:
    from work_assistant.app.main import create_app  # noqa: PLC0415

    monkeypatch.setenv("WA_GH_CLI", str(fake_gh(tmp_path)))
    port = free_port()
    settings = make_settings(migrated, tmp_path, port=port).model_copy(
        update={
            "atlassian_mcp_url": f"{fake.base_url}/mcp",
            "jira_base_url": SITE,
            "github_api_url": github.base_url,
            "impact_backfill_months": 1,
        }
    )
    application: FastAPI = create_app(settings)
    server = uvicorn.Server(
        uvicorn.Config(application, host="127.0.0.1", port=port, log_level="warning")
    )
    task = asyncio.create_task(server.serve())
    while not server.started:
        if task.done():
            task.result()
        await asyncio.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, 10)


@pytest.fixture
async def client(base_url: str) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        base_url=base_url, headers={"Authorization": f"Bearer {TEST_TOKEN}"}, timeout=30
    ) as c:
        yield c


async def refreshed(client: httpx.AsyncClient) -> dict[str, Any]:
    status: dict[str, Any] = (await client.post(f"{API}:refresh")).json()
    for _ in range(400):
        status = (await client.get(f"{API}/status")).json()
        if not status["running"]:
            break
        await asyncio.sleep(0.05)
    assert not status["running"], status
    return status


async def test_imp_fr_02_tickets_with_their_prs_and_jira_left_untouched(
    client: httpx.AsyncClient, github: FakeGitHubState
) -> None:
    month = (date.today().replace(day=1) - timedelta(days=1)).replace(day=1)
    merged = (month + timedelta(days=11)).isoformat()
    pr = item(501, ME, merged)
    pr["title"] = "ATP-9001: parse Royal Mail events"
    github.search = {"merged": [pr], "reviewed": []}
    github.pulls[501] = {
        "state": "merged",
        "author": ME,
        "head": "atp-9001-parse-events",
        "body": "Also closes CET-77. Uses UTF-8.",
        "files": ["src/events.py"],
        "conversation": [],
    }

    # Jira not connected: GitHub imports, the status says what to do
    first = await refreshed(client)
    assert first["last_error"] is None
    assert "connect Atlassian" in (first["jira_error"] or ""), first

    await connected(client)
    second = await refreshed(client)
    assert second["jira_error"] is None, second

    last = (date.today().replace(day=1) - timedelta(days=1)).isoformat()
    period = {"from": month.isoformat(), "to": last}
    tickets = {t["key"]: t for t in (await client.get(f"{API}/tickets", params=period)).json()}
    assert set(tickets) == {"ATP-9000", "ATP-9001", "ATP-9002", "CET-77"}
    assert (tickets["ATP-9000"]["issue_type"], tickets["ATP-9000"]["role"]) == ("Epic", "copilot")
    assert tickets["ATP-9001"]["role"] == "assignee"
    assert tickets["ATP-9001"]["points"] == 3.0
    assert tickets["ATP-9001"]["epic_key"] == "ATP-9000"
    assert tickets["ATP-9002"]["role"] == "copilot"
    assert tickets["CET-77"]["role"] == "via_pr"
    assert [p["external_id"] for p in tickets["ATP-9001"]["prs"]] == ["goshippo/rating#501"]

    [delivery] = (await client.get(f"{API}/deliveries", params=period)).json()
    assert delivery["jira_keys"] == ["ATP-9001", "CET-77"]
    summary = (await client.get(f"{API}/summary", params=period)).json()
    assert summary["numbers"]["tickets_done"] == 4

    writes = [name for name, _ in CALLS if name not in {"searchJiraIssuesUsingJql", "getJiraIssue"}]
    assert writes == [], writes  # read-only (SEC-NFR-14)
