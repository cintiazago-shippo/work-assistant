"""S6.3 end to end: Investigate runs a scripted stand-in for the investigator through the
agents platform; its output becomes hypotheses, timeline entries and signals; I mark the root
cause and add notes (INC-FR-03, 04, 05)."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.conftest import TEST_TOKEN
from tests.integration.platform.test_agent_runs import make_settings
from work_assistant.app.main import create_app
from work_assistant.shared_kernel.infrastructure.db import Database

API = "/api/v1/incidents"

INVESTIGATOR = """
id: incident-investigator
name: Investigator (scripted)
runtime: scripted
workspace: git_worktree_readonly
repo_optional: true
read_only: true
prompt: |
  {% for doc in context %}context: {{ doc.path }}
  {% endfor %}{{ instructions }}
output_schema: {type: object}
script:
  - delay: 0
  - cost: 0.92
  - output:
      summary: "Deploy #402 removed the quote cache."
      hypotheses:
        - statement: "Deploy #402 removed the quote cache"
          confidence: 0.78
          evidence: [{text: "error rate 0.2% to 3.1% after the deploy"}]
          next_check: "Compare rating calls per purchase"
        - statement: "USPS is slower since 10:30"
          confidence: 0.3
          evidence: [{text: "USPS p95 4 s"}]
          next_check: "USPS latency by hour"
      timeline:
        - {at: "2026-12-22T13:35:00Z", what: "Deploy label-service #402"}
      signals:
        - {kind: log_query, title: "Rating calls per purchase", body: "SELECT count(*) … → 3"}
  - summary: "3 hypotheses"
"""


@pytest.fixture
async def client(db: Database, migrated: str, tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    settings = make_settings(migrated, tmp_path)
    (tmp_path / "agents" / "incident-investigator.yaml").write_text(INVESTIGATOR)
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://t",
            headers={"Authorization": f"Bearer {TEST_TOKEN}"},
            timeout=30,
        ) as c,
    ):
        yield c


async def until(client: httpx.AsyncClient, path: str, done: Any) -> Any:
    for _ in range(300):
        body = (await client.get(path)).json()
        if done(body):
            return body
        await asyncio.sleep(0.05)
    raise AssertionError(f"{path} never got there: {body}")


async def test_inc_fr_03_04_05_investigate_hypotheses_timeline(client: httpx.AsyncClient) -> None:
    item = (await client.post(API, json={"title": "Labels slow"})).json()
    base = f"{API}/{item['id']}"
    repos = (await client.get(f"{base}/repos")).json()
    assert repos == {"clones": [], "suggested": None, "commit": None}
    bad = await client.post(f"{base}/runs", json={"repo_path": "/nowhere"})
    assert bad.status_code == 422

    started = await client.post(f"{base}/runs", json={})
    assert started.status_code == 202, started.text
    assert started.json()["number"] == 1
    runs = await until(client, f"{base}/runs", lambda b: b["items"][0]["status"] != "running")
    run = runs["items"][0]
    assert (run["status"], run["summary"], run["cost_usd"]) == (
        "finished", "Deploy #402 removed the quote cache.", 0.92,
    )  # fmt: skip
    assert run["counts"] == {"added": 2, "updated": 0, "timeline": 1, "signals": 1}
    assert (await client.get(base)).json()["status"] == "investigating"

    listed = (await client.get(f"{base}/hypotheses")).json()
    first, second = listed["items"]
    assert (first["statement"], first["run"], first["added_by"]) == (
        "Deploy #402 removed the quote cache", 1, "agent",
    )  # fmt: skip
    marked = await client.post(f"{base}:root-cause", json={"hypothesis_id": first["id"]})
    assert marked.json()["root_cause_md"] == "Deploy #402 removed the quote cache"
    rejected = await client.patch(
        f"{base}/hypotheses/{second['id']}",
        json={"status": "rejected"},
        headers={"If-Match": str(second["version"])},
    )
    assert rejected.json()["status"] == "rejected"
    stale = await client.patch(
        f"{base}/hypotheses/{second['id']}", json={"statement": "x"}, headers={"If-Match": "1"}
    )
    assert stale.status_code == 412
    mine = await client.post(f"{base}/hypotheses", json={"statement": "Cache TTL too short"})
    assert mine.status_code == 201
    opened = (await client.get(base)).json()
    assert opened["root_cause_hypothesis_id"] == first["id"]
    assert opened["root_cause"] == "Deploy #402 removed the quote cache"

    note = await client.post(f"{base}/timeline", json={"what": "Rolled back #402"})
    assert note.status_code == 201
    timeline = await until(
        client, f"{base}/timeline", lambda b: any(e["kind"] == "status" for e in b["items"])
    )
    kinds = [(e["kind"], e["what"]) for e in timeline["items"]]
    assert ("agent", "Deploy label-service #402") in kinds
    assert ("status", "Status: Open → Investigating") in kinds
    assert ("me", "Rolled back #402") in kinds
    agent_entry = next(e for e in timeline["items"] if e["kind"] == "agent")
    assert (await client.delete(f"{base}/timeline/{agent_entry['id']}")).status_code == 409
    assert (await client.delete(f"{base}/timeline/{note.json()['id']}")).status_code == 204

    signals = (await client.get(f"{base}/signals")).json()["items"]
    found = next(s for s in signals if s["added_by"] == "agent")
    assert (found["kind"], found["source"]) == ("log_query", "agent:run-1")
    edited = await client.patch(base, json={"root_cause_md": "Deploy #402 dropped cache_quote()"})
    assert edited.json()["root_cause"] == "Deploy #402 dropped cache_quote()"
