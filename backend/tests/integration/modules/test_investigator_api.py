"""S6.3 end to end: Investigate runs a scripted stand-in for the investigator through the
agents platform; its output becomes hypotheses, timeline entries and signals; I mark the root
cause and add notes (INC-FR-03, 04, 05)."""

import asyncio
import subprocess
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


FAILURE = "AssertionError: quote called 3 times, expected 1"
GIT = "git -c user.email=t@example.com -c user.name=t"
REPRODUCER = f"""
id: bug-reproducer
name: Reproducer (scripted)
runtime: scripted
workspace: git_worktree
shell_allowlist: ["printf", "git -c"]
prompt: "{{{{ instructions }}}}"
output_schema: {{type: object}}
script:
  - tool: Bash
    input:
      command: >-
        printf 'def test_quotes_once():\\n    calls = 3\\n'
        >> test_quotes.py &&
        printf '    assert calls == 1, "quote called 3 times, expected 1"\\n'
        >> test_quotes.py &&
        {GIT} add test_quotes.py && {GIT} commit -qm "test: quotes once"
    exec: true
  - cost: 1.12
  - output:
      summary: "A test that counts quote calls per purchase."
      reproduced: true
      test_path: test_quotes.py
      test_name: test_quotes_once
      test_command: "pytest test_quotes.py -q -p no:cacheprovider"
      failure: "{FAILURE}"
      why: "Without the cache each purchase quotes again."
  - summary: "Committed a failing test"
"""


def git(cwd: Path | str, *args: str) -> str:
    done = subprocess.run(  # noqa: S603 - test repo
        ["/usr/bin/env", "git", *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return done.stdout


def make_clone(path: Path) -> None:
    path.mkdir(parents=True)
    (path / "README.md").write_text("labels\n")
    git(path, "init", "-q", "-b", "main")
    git(path, "add", ".")
    git(path, *GIT.split()[1:], "commit", "-qm", "init")


@pytest.fixture
async def client(db: Database, migrated: str, tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    settings = make_settings(migrated, tmp_path)
    (tmp_path / "agents" / "incident-investigator.yaml").write_text(INVESTIGATOR)
    (tmp_path / "agents" / "bug-reproducer.yaml").write_text(REPRODUCER)
    make_clone(tmp_path / "projects" / "label-service")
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
    assert [c["name"] for c in repos["clones"]] == ["label-service"]  # the S6.5 clone
    assert (repos["suggested"], repos["commit"]) == (None, None)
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


async def test_s6_4_waiting_fix_task_done_hint_resolve_close(client: httpx.AsyncClient) -> None:
    """INC-FR-07, F2 "Resolving", F1: Investigation ready → mark → Create fix task → the task
    is done → resolve (prefilled) → close."""
    item = (await client.post(API, json={"title": "Labels slow"})).json()
    base = f"{API}/{item['id']}"
    assert (await client.post(f"{base}/fix-task")).status_code == 409  # no root cause yet

    await client.post(f"{base}/runs", json={})
    await until(client, f"{base}/runs", lambda b: b["items"][0]["status"] != "running")
    waiting = (await client.get(f"{API}/waiting")).json()["items"]
    assert [(w["number"], w["hypotheses"]) for w in waiting] == [(item["number"], 2)]

    first = (await client.get(f"{base}/hypotheses")).json()["items"][0]
    await client.post(f"{base}:root-cause", json={"hypothesis_id": first["id"]})
    assert (await client.get(f"{API}/waiting")).json()["items"] == []

    made = await client.post(f"{base}/fix-task")
    assert made.status_code == 200, made.text
    linked = made.json()
    assert (linked["fix_task_title"], linked["fix_task_done"]) == ("Fix: Labels slow", False)
    task = (await client.get(f"/api/v1/tasks/{linked['fix_task_id']}")).json()
    assert task["status"] == "backlog"
    assert task["origin"] == {"module": "incidents", "type": "investigation", "id": item["id"]}
    assert "Compare rating calls per purchase" in task["description_md"]
    assert task["description_md"].endswith(f"From investigation #{item['number']}")
    again = (await client.post(f"{base}/fix-task")).json()
    assert again["fix_task_id"] == linked["fix_task_id"]

    await client.post(f"/api/v1/tasks/{task['id']}:status", json={"status": "done"})
    hinted = await until(client, base, lambda b: b["fix_task_done"])
    assert hinted["status"] == "investigating"  # a hint only: never resolves by itself
    assert "resolved" in hinted["allowed_moves"]

    stale = await client.post(
        f"{base}:resolve", json={"root_cause_md": "x"}, headers={"If-Match": "1"}
    )
    assert stale.status_code == 412
    resolved = await client.post(
        f"{base}:resolve",
        json={"root_cause_md": hinted["root_cause_md"]},
        headers={"If-Match": str(hinted["version"])},
    )
    assert resolved.status_code == 200, resolved.text
    assert (resolved.json()["status"], resolved.json()["allowed_moves"]) == (
        "resolved", ["investigating", "closed"],
    )  # fmt: skip
    closed = await client.patch(base, json={"status": "closed"})
    assert closed.json()["status"] == "closed"


async def test_inc_fr_06_write_a_failing_test_on_a_local_branch(
    client: httpx.AsyncClient, tmp_path: Path
) -> None:
    """S6.5: the scripted reproducer commits a test on wa/inv-N-repro; the app runs it again
    and says it fails as expected; Create fix task carries it; nothing is pushed."""
    item = (await client.post(API, json={"title": "Labels slow"})).json()
    base = f"{API}/{item['id']}"
    clone = str(tmp_path / "projects" / "label-service")
    no_cause = await client.post(f"{base}/repro-runs", json={"repo_path": clone})
    assert no_cause.status_code == 409
    await client.patch(base, json={"root_cause_md": "Deploy #402 removed the quote cache"})

    started = await client.post(f"{base}/repro-runs", json={"repo_path": clone})
    assert started.status_code == 202, started.text
    assert (started.json()["profile"], started.json()["branch"]) == (
        "reproducer", f"wa/inv-{item['number']}-repro",
    )  # fmt: skip
    runs = await until(client, f"{base}/runs", lambda b: b["items"][0]["status"] != "running")
    run = runs["items"][0]
    assert run["status"] == "finished", run
    repro = run["repro"]
    assert repro["verdict"] == "fails_as_expected", repro
    assert FAILURE in repro["output"]
    assert repro["test_command"] == "pytest test_quotes.py -q -p no:cacheprovider"
    branch = git(clone, "log", "-1", "--format=%H %s", run["branch"]).split(maxsplit=1)
    assert branch == [run["commit"], "test: quotes once\n"]
    timeline = (await client.get(f"{base}/timeline")).json()["items"]
    assert any(e["what"].startswith("Failing test on wa/inv-") for e in timeline)

    linked = (await client.post(f"{base}/fix-task")).json()
    task = (await client.get(f"/api/v1/tasks/{linked['fix_task_id']}")).json()
    assert "## Failing test" in task["description_md"]
    assert f"`{run['branch']}`" in task["description_md"]
