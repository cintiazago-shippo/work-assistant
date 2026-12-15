"""Tasks end to end (S3.1-S3.2, TSK-FR-01, 02, 07): HTTP -> use case -> Postgres -> outbox ->
activity, with Jira read through a fake Atlassian MCP server and the app's sign-in. Nothing is ever
written to Jira (M3-D11)."""

import asyncio
import uuid
from pathlib import Path
from typing import Any

import httpx

from tests.integration.platform.test_atlassian import (  # noqa: F401 - fixtures
    client,
    connected,
    fake,
    keychain,
    served,
)
from tests.support.fake_atlassian import CALLS
from tests.support.git_repos import make_projects, make_repo

TASKS = "/api/v1/tasks"
# Ordered so gitleaks' atlassian-api-token rule doesn't read a tool name as a token.
READ_TOOLS = {"searchJiraIssuesUsingJql", "getJiraIssue", "atlassianUserInfo"}


async def activity(api: httpx.AsyncClient, kind: str) -> list[dict[str, Any]]:
    for _ in range(100):
        entries = (await api.get("/api/v1/activity")).json()["items"]
        found = [e for e in entries if e["kind"] == kind]
        if found:
            return found
        await asyncio.sleep(0.05)
    raise AssertionError(f"no {kind} in the activity log")


async def test_tsk_fr_01_create_a_task_from_a_jira_key(
    client: httpx.AsyncClient,  # noqa: F811
) -> None:
    not_yet = await client.post(TASKS, json={"jira_key": "CET-88"})
    assert not_yet.status_code == 409  # Atlassian isn't connected yet
    assert not_yet.json()["code"] == "JIRA_NOT_CONNECTED"
    await connected(client)

    created = await client.post(TASKS, json={"jira_key": "cet-88"})
    assert created.status_code == 201
    task = created.json()
    assert task["title"] == "partner instrumentation for `/manifests` requests"
    assert task["description_md"].startswith("Ensure instrumentation")
    assert task["status"] == "backlog"
    assert task["jira"] == {
        "key": "CET-88",
        "url": "https://shippo.atlassian.net/browse/CET-88",
        "status": "Won't Do",
        "issue_type": "Task",
        "priority": "Medium",
        "project": "CET",
        "parent_key": "CET-1",
        "labels": ["whatnot"],
        "components": ["manifests"],
    }
    [logged] = await activity(client, "tasks.task_created")
    assert logged["summary"] == f"New task CET-88 {task['title']}"

    duplicate = await client.post(TASKS, json={"jira_key": "CET-88"})
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "TASK_EXISTS"
    assert (await client.post(TASKS, json={"jira_key": "NOPE-1"})).status_code == 404
    assert (await client.post(TASKS, json={"jira_key": "not a key"})).status_code == 422

    # M3-D11: Tasks only read Jira.
    assert {name for name, _ in CALLS} <= READ_TOOLS


async def test_manual_task_status_outcomes_and_versions(
    client: httpx.AsyncClient,  # noqa: F811
) -> None:
    task = (await client.post(TASKS, json={"title": "Spike: caching"})).json()
    url = f"{TASKS}/{task['id']}"
    assert task["jira"] is None
    assert (await client.post(TASKS, json={})).status_code == 422

    edited = await client.patch(url, json={"notes_md": "ask Ana"}, headers={"If-Match": "1"})
    assert edited.json()["notes_md"] == "ask Ana"
    stale = await client.patch(url, json={"title": "x"}, headers={"If-Match": "1"})
    assert stale.status_code == 412

    moved = await client.post(f"{url}:status", json={"status": "in_progress"})
    assert moved.json()["status"] == "in_progress"
    assert [
        t["id"] for t in (await client.get(TASKS, params={"status": "in_progress"})).json()
    ] == [task["id"]]
    assert (await client.get(TASKS, params={"status": "done"})).json() == []
    [changed] = await activity(client, "tasks.status_changed")
    assert changed["metadata"] == {"previous": "backlog", "status": "in_progress"}

    pr = "https://github.com/goshippo/api/pull/7"
    with_pr = await client.post(f"{url}/outcomes", json={"kind": "pull_request", "url": pr})
    assert with_pr.status_code == 201
    [outcome] = with_pr.json()["outcomes"]
    assert (outcome["url"], outcome["source"], outcome["title"]) == (pr, "me", pr)
    again = await client.post(f"{url}/outcomes", json={"kind": "pull_request", "url": pr})
    assert again.status_code == 409
    [added] = await activity(client, "tasks.outcome_added")
    assert added["metadata"]["url"] == pr

    removed = await client.delete(f"{url}/outcomes/{outcome['id']}")
    assert removed.json()["outcomes"] == []
    assert (await client.get(url)).json()["version"] == removed.json()["version"]
    assert (await client.get(f"{TASKS}/{uuid.uuid4()}")).status_code == 404


async def test_tsk_fr_02_pick_repos_and_get_them_suggested_next_time(
    client: httpx.AsyncClient,  # noqa: F811
    tmp_path: Path,
) -> None:
    root = make_projects(tmp_path / "projects")  # the served app's repos root
    await connected(client)
    first = (await client.post(TASKS, json={"jira_key": "CET-88"})).json()

    listed = (await client.get(f"{TASKS}/repos", params={"suggest_for": first["id"]})).json()
    assert listed["root"] == str(root)
    assert listed["root_exists"] is True
    names = [r["name"] for r in listed["repos"]]
    assert sorted(names) == ["label-service", "manifestService", "rating"]
    assert names[0] == "manifestService"  # the ticket's "manifests" component
    assert listed["repos"][0]["reasons"] == ["Matches component manifests"]

    rating = str(root / "rating")
    chosen = await client.put(
        f"{TASKS}/{first['id']}/repos",
        json={"repos": [{"path": rating}]},
        headers={"If-Match": "1"},
    )
    assert chosen.status_code == 200
    assert chosen.json()["repos"] == [{"path": rating, "name": "rating", "base_branch": "develop"}]
    assert chosen.json()["version"] == 2
    stale = await client.put(
        f"{TASKS}/{first['id']}/repos", json={"repos": []}, headers={"If-Match": "1"}
    )
    assert stale.status_code == 412
    missing = await client.put(
        f"{TASKS}/{first['id']}/repos", json={"repos": [{"path": str(tmp_path)}]}
    )
    assert missing.status_code == 422

    # A repo cloned after the first scan is found without a manual refresh.
    make_repo(root / "address")
    added = await client.put(
        f"{TASKS}/{first['id']}/repos",
        json={"repos": [{"path": rating}, {"path": str(root / "address"), "base_branch": "v2"}]},
    )
    assert [r["base_branch"] for r in added.json()["repos"]] == ["develop", "v2"]

    # The next CET task gets them first (M3-D9).
    await client.post(f"{TASKS}/{first['id']}:status", json={"status": "cancelled"})
    second = (await client.post(TASKS, json={"jira_key": "CET-88"})).json()
    ranked = (await client.get(f"{TASKS}/repos", params={"suggest_for": second["id"]})).json()
    top = ranked["repos"][:3]
    assert [r["name"] for r in top] == ["address", "rating", "manifestService"]
    assert top[1]["reasons"][0] == "Used once for CET"
    assert not any(r["chosen"] for r in ranked["repos"])
    assert (await client.get(f"{TASKS}/repos", params={"refresh": True})).status_code == 200

    # M3-D11: still only reads.
    assert {name for name, _ in CALLS} <= READ_TOOLS
