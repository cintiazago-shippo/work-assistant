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


async def wait_for_plan(api: httpx.AsyncClient, task_id: str) -> dict[str, Any]:
    for _ in range(200):
        task = (await api.get(f"{TASKS}/{task_id}")).json()
        if task["plan"] is not None and task["planner_run_id"] is None:
            return dict(task)
        await asyncio.sleep(0.05)
    raise AssertionError(f"no plan: {task}")


async def test_tsk_fr_03_plan_edit_and_approve_with_the_scripted_planner(
    client: httpx.AsyncClient,  # noqa: F811
    tmp_path: Path,
) -> None:
    root = make_projects(tmp_path / "projects")
    await connected(client)
    task = (await client.post(TASKS, json={"jira_key": "CET-88"})).json()
    url = f"{TASKS}/{task['id']}"
    no_repo = await client.post(f"{url}:plan")
    assert (no_repo.status_code, no_repo.json()["code"]) == (409, "TASK_NO_REPOS")
    repos = [str(root / "manifestService"), str(root / "rating")]
    await client.put(f"{url}/repos", json={"repos": [{"path": p} for p in repos]})

    planning = await client.post(f"{url}:plan")
    assert planning.status_code == 200, planning.text
    assert planning.json()["status"] == "planning"
    run_id = planning.json()["planner_run_id"]
    assert run_id in planning.json()["active_run_ids"]

    planned = await wait_for_plan(client, task["id"])
    plan = planned["plan"]
    assert [(s["n"], s["title"], s["repo_path"]) for s in plan["steps"]] == [
        (1, "Add the manifests endpoint", repos[0]),
        (2, "Show it on the dashboard", repos[1]),
    ]
    assert (plan["version"], plan["source"], plan["approved_at"]) == (1, run_id, None)
    assert planned["active_run_ids"] == []
    run = (await client.get(f"/api/v1/agents/runs/{run_id}")).json()
    # rating's base is origin's default (develop), found without a local branch.
    assert run["workspace"]["extra_repos"] == [{"path": repos[1], "base_branch": "develop"}]
    [ready] = await activity(client, "tasks.plan_proposed")
    assert ready["summary"] == "Plan ready for CET-88 (2 steps)"

    edit = {
        "summary": plan["summary"],
        "steps": [
            {"title": "Add the manifests endpoint", "repo_path": repos[0]},
            {"title": "Show it", "repo_path": "rating", "acceptance_criteria": ["Visible"]},
        ],
    }
    stale = await client.put(f"{url}/plan", json=edit, headers={"If-Match": "1"})
    assert stale.status_code == 412
    version = planned["version"]
    edited = await client.put(f"{url}/plan", json=edit, headers={"If-Match": str(version)})
    assert edited.status_code == 200, edited.text
    assert edited.json()["plan"]["version"] == 2
    assert edited.json()["plan"]["steps"][1]["repo_path"] == repos[1]

    approved = await client.post(
        f"{url}/plan:approve", headers={"If-Match": str(edited.json()["version"])}
    )
    assert approved.json()["plan"]["approved_at"] is not None
    assert approved.json()["status"] == "planning"  # M3-D19
    [logged] = await activity(client, "tasks.plan_approved")
    assert logged["summary"] == "Plan approved: CET-88"
    # M3-D11: the planner only read Jira.
    assert {name for name, _ in CALLS} <= READ_TOOLS
