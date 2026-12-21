"""Incidents end to end: HTTP -> use case -> Postgres -> outbox (generated, extend it)."""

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


API = "/api/v1/incidents"


async def test_inc_fr_01_open_list_edit_sources(client: httpx.AsyncClient, db: Database) -> None:
    parsed = await client.post(
        f"{API}/sources:parse", json={"link": "https://app.incident.io/shippo/incidents/221"}
    )
    assert parsed.json() == {
        "source": {
            "system": "incidentio", "key": "221",
            "url": "https://app.incident.io/shippo/incidents/221",
            "label": "incident.io 221", "detail": "",
        },
        "kind": "incident",
    }  # fmt: skip
    junk = await client.post(f"{API}/sources:parse", json={"link": "hello"})
    assert junk.status_code == 422

    first = await client.post(
        API,
        json={
            "source": "https://app.incident.io/shippo/incidents/221",
            "title": "Label purchase p95 above 4 s", "severity": "SEV2",
        },
    )  # fmt: skip
    assert first.status_code == 201, first.text
    item = first.json()
    assert (item["number"], item["kind"], item["status"], item["severity"]) == (
        1, "incident", "open", "SEV2",
    )  # fmt: skip
    second = (await client.post(API, json={"title": "Batch export misses a page"})).json()
    assert (second["number"], second["kind"]) == (2, "bug")
    assert (await client.post(API, json={"title": " "})).status_code == 422

    base = f"{API}/{item['id']}"
    edited = await client.patch(
        base, json={"status": "mitigated", "notes_md": "Rolled back"}, headers={"If-Match": "1"}
    )
    assert edited.status_code == 200, edited.text
    assert (edited.json()["status"], edited.json()["version"]) == ("mitigated", 2)
    stale = await client.patch(base, json={"title": "x"}, headers={"If-Match": "1"})
    assert stale.status_code == 412
    resolving = await client.patch(base, json={"status": "resolved"})
    assert resolving.status_code == 409

    added = await client.post(f"{base}/sources", json={"link": "CET-1840"})
    assert [s["system"] for s in added.json()["sources"]] == ["incidentio", "jira"]
    removed = await client.delete(f"{base}/sources/0")
    assert [s["key"] for s in removed.json()["sources"]] == ["CET-1840"]

    listed = (await client.get(API)).json()["items"]
    assert [i["number"] for i in listed] == [1, 2]  # newest updated first
    only_incidents = (await client.get(API, params={"kind": "incident"})).json()["items"]
    assert [i["number"] for i in only_incidents] == [1]
    mitigated = (await client.get(API, params={"status": "mitigated"})).json()["items"]
    assert [i["number"] for i in mitigated] == [1]
    assert (await client.get(f"{API}/{second['id']}")).json()["title"] == second["title"]

    entries = (await client.get("/api/v1/activity")).json()["items"]
    assert {
        "Opened investigation #1 · Label purchase p95 above 4 s",
        "Opened investigation #2 · Batch export misses a page",
    } <= {e["summary"] for e in entries}
    async with db.engine.connect() as conn:
        event_types = (await conn.execute(text("SELECT event_type FROM core.outbox"))).scalars()
        assert "Incidents.InvestigationOpened" in set(event_types)


async def test_errors_are_problem_details(client: httpx.AsyncClient) -> None:
    missing = await client.get(f"{API}/01a25650-0000-7000-8000-000000000000")
    assert (missing.status_code, missing.json()["code"]) == (404, "NOT_FOUND")
