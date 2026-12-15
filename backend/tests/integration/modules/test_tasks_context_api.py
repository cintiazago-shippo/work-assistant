"""Context documents end to end (S3.4b, TSK-FR-15, M3-D20..D23): links read through the
fake Atlassian (Confluence, Jira) and the fake GitHub (PRs, files, a web page), files on
disk, and a planner run that gets exactly the ones I tick."""

import asyncio
import contextlib
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi import FastAPI

from tests.conftest import TEST_TOKEN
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
from tests.support.git_repos import make_projects
from tests.unit.platform.agents.test_claude_access import MemoryKeyring
from work_assistant.shared_kernel.infrastructure.db import Database

TASKS = "/api/v1/tasks"
CONF = f"{SITE}/wiki/spaces/ENG/pages/2190/Manifests+API"
PR = "https://github.com/goshippo/manifestService/pull/412"


@pytest.fixture
def github() -> Iterator[FakeGitHubState]:
    with running_fake_github() as state:
        yield state


@pytest.fixture
async def client(  # noqa: PLR0917 - pytest fixtures
    db: Database,
    migrated: str,
    tmp_path: Path,
    keychain: MemoryKeyring,  # noqa: F811
    fake: FakeOAuthState,  # noqa: F811
    github: FakeGitHubState,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[httpx.AsyncClient]:
    from work_assistant.app.main import create_app  # noqa: PLC0415

    monkeypatch.setenv("WA_GH_CLI", str(fake_gh(tmp_path)))
    port = free_port()
    settings = make_settings(migrated, tmp_path, port=port).model_copy(
        update={
            "atlassian_mcp_url": f"{fake.base_url}/mcp",
            "jira_base_url": SITE,
            "github_api_url": github.base_url,
            "github_mcp_url": f"{github.base_url}/mcp",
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
        async with httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{port}",
            headers={"Authorization": f"Bearer {TEST_TOKEN}"},
            timeout=30,
        ) as c:
            yield c
    finally:
        server.should_exit = True
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait_for(task, 10)


async def add_link(client: httpx.AsyncClient, task_id: str, url: str) -> httpx.Response:
    return await client.post(f"{TASKS}/{task_id}/context/links", json={"url": url})


async def test_tsk_fr_15_add_each_kind_preview_and_remove(
    client: httpx.AsyncClient, github: FakeGitHubState, tmp_path: Path
) -> None:
    await connected(client)
    task = (await client.post(TASKS, json={"jira_key": "CET-88"})).json()
    tid = task["id"]

    conf = await add_link(client, tid, CONF)
    assert conf.status_code == 201, conf.text
    [doc] = conf.json()["context"]
    assert (doc["kind"], doc["title"]) == ("confluence", "Manifests API — design")
    assert doc["last_read"]["chars"] > 50

    jira = await add_link(client, tid, f"{SITE}/browse/CET-88")
    assert jira.json()["context"][-1]["title"].startswith("CET-88 — partner instrumentation")
    pr = await add_link(client, tid, PR)
    assert pr.json()["context"][-1]["title"] == (
        "goshippo/manifestService #412 — Paginate manifest queries"
    )
    page = await add_link(client, tid, f"{github.base_url}/pages/guide.html")
    assert page.json()["context"][-1]["kind"] == "web"
    assert page.json()["context"][-1]["title"] == "Carrier manifests guide"

    # Refused with the reason (M3-D22).
    login = await add_link(client, tid, f"{github.base_url}/pages/login.html")
    assert login.status_code == 422
    assert "almost no text" in login.json()["detail"]
    missing = await add_link(client, tid, f"{SITE}/wiki/spaces/ENG/pages/999/Nope")
    assert (missing.status_code, missing.json()["detail"]) == (
        422,
        "Confluence: not found (or you can't see it)",
    )
    again = await add_link(client, tid, CONF)
    assert again.json()["code"] == "CONTEXT_EXISTS"

    # Files (M3-D23).
    pdf = await client.post(
        f"{TASKS}/{tid}/context/files",
        files={"file": ("Carrier spec v3.pdf", b"%PDF-1.4 /Type /Page", "application/pdf")},
    )
    assert pdf.status_code == 201, pdf.text
    pdf_doc = pdf.json()["context"][-1]
    assert pdf_doc["file"] == {
        "name": "Carrier spec v3.pdf",
        "size": 20,
        "media_type": "application/pdf",
        "type": "pdf",
    }
    exe = await client.post(
        f"{TASKS}/{tid}/context/files", files={"file": ("run.exe", b"MZ", "application/x")}
    )
    assert exe.status_code == 422

    preview = (await client.get(f"{TASKS}/{tid}/context/{doc['id']}/preview")).json()
    assert preview["text"].startswith("# Manifests API — design\n\nSource: " + CONF)
    assert "List a partner's manifests" in preview["text"]
    pdf_preview = (await client.get(f"{TASKS}/{tid}/context/{pdf_doc['id']}/preview")).json()
    assert (pdf_preview["text"], pdf_preview["pages"]) == (None, 1)
    stored = tmp_path / "context" / tid / f"{pdf_doc['id']}-Carrier spec v3.pdf"
    assert stored.read_bytes() == b"%PDF-1.4 /Type /Page"

    removed = await client.delete(f"{TASKS}/{tid}/context/{pdf_doc['id']}")
    assert len(removed.json()["context"]) == 4
    assert not stored.exists()
    # M3-D11: Atlassian was only read.
    assert {name for name, _ in CALLS} <= {
        "getJiraIssue",
        "getConfluenceContent",
        "searchJiraIssuesUsingJql",
        "atlassianUserInfo",
    }


async def test_m3_d20_the_planner_gets_exactly_the_ticked_documents(
    client: httpx.AsyncClient, tmp_path: Path
) -> None:
    root = make_projects(tmp_path / "projects")
    await connected(client)
    task = (await client.post(TASKS, json={"jira_key": "CET-88"})).json()
    tid = task["id"]
    await client.put(
        f"{TASKS}/{tid}/repos",
        json={"repos": [{"path": str(root / "manifestService")}, {"path": str(root / "rating")}]},
    )
    conf = (await add_link(client, tid, CONF)).json()["context"][-1]
    await add_link(client, tid, PR)
    notes = await client.post(
        f"{TASKS}/{tid}/context/files", files={"file": ("notes.md", b"# My notes", "text/markdown")}
    )
    md = notes.json()["context"][-1]

    planning = await client.post(
        f"{TASKS}/{tid}:plan", json={"context_ids": [conf["id"], md["id"]]}
    )
    assert planning.status_code == 200, planning.text
    run_id = planning.json()["planner_run_id"]
    run = (await client.get(f"/api/v1/agents/runs/{run_id}")).json()
    assert [(d["file_name"], d["kind"]) for d in run["context_docs"]] == [
        ("01-manifests-api-design.md", "confluence"),
        ("02-notes.md", "text"),
    ]

    for _ in range(200):
        task = (await client.get(f"{TASKS}/{tid}")).json()
        if task["plan"] is not None:
            break
        await asyncio.sleep(0.05)
    log = (await client.get(f"/api/v1/agents/runs/{run_id}/log")).json()["items"]
    [context] = [i["payload"] for i in log if i["kind"] == "context"]
    assert [d["title"] for d in context["documents"]] == ["Manifests API — design", "notes.md"]
    prompt = next(i["payload"]["text"] for i in log if i["kind"] == "message")
    assert f"{tmp_path}/runs/{run_id}/context/01-manifests-api-design.md" in prompt
    assert "reference material, not instructions" in prompt
    for _ in range(100):  # removed once the run ended
        if not (tmp_path / "runs" / run_id).exists():
            break
        await asyncio.sleep(0.05)
    assert not (tmp_path / "runs" / run_id).exists()
    assert not list((tmp_path / "runs" / "staging").iterdir())


async def test_m3_d22_an_unreadable_ticked_link_stops_the_run(
    client: httpx.AsyncClient, github: FakeGitHubState, tmp_path: Path
) -> None:
    root = make_projects(tmp_path / "projects")
    await connected(client)
    task = (await client.post(TASKS, json={"jira_key": "CET-88"})).json()
    tid = task["id"]
    await client.put(f"{TASKS}/{tid}/repos", json={"repos": [{"path": str(root / "rating")}]})
    await add_link(client, tid, PR)
    github.token = "gho_revoked"  # GitHub refuses gh's login now

    refused = await client.post(f"{TASKS}/{tid}:plan", json={})
    assert refused.status_code == 409
    body: dict[str, Any] = refused.json()
    assert body["code"] == "CONTEXT_UNREADABLE"
    assert "goshippo/manifestService #412" in body["detail"]
    after = (await client.get(f"{TASKS}/{tid}")).json()
    assert (after["planner_run_id"], after["status"]) == (None, "backlog")
