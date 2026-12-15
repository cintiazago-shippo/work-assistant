"""Plan steps end to end (S3.5, TSK-FR-04, 05, 08; M3-D1, D2, D24, D25): HTTP -> tasks ->
agents platform (scripted implementer that really commits) -> git -> events -> step status."""

import asyncio
import subprocess
from pathlib import Path
from typing import Any

import httpx

from tests.integration.modules.test_tasks_api import TASKS, activity, wait_for_plan
from tests.integration.platform.test_atlassian import (  # noqa: F401 - fixtures
    client,
    connected,
    fake,
    keychain,
    served,
)
from tests.support.git_repos import make_projects

RUNS = "/api/v1/agents/runs"


def git_log(repo: Path, branch: str) -> list[str]:
    done = subprocess.run(  # noqa: S603 - test helper
        ["git", "log", "--format=%s", branch],  # noqa: S607
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.split()


async def wait_steps(api: httpx.AsyncClient, url: str, statuses: list[str]) -> dict[str, Any]:
    task: dict[str, Any] = {}
    for _ in range(300):
        task = (await api.get(url)).json()
        if [s["status"] for s in task["steps"]] == statuses and not task["active_run_ids"]:
            return task
        await asyncio.sleep(0.05)
    entries = (await api.get("/api/v1/activity")).json()["items"]
    raise AssertionError(
        f"steps never reached {statuses}: {task.get('steps')} queue={task.get('step_queue')}"
        f" activity={[e['summary'] for e in entries]}"
    )


async def approved_two_steps_in_one_repo(
    api: httpx.AsyncClient, tmp_path: Path
) -> tuple[str, Path]:
    root = make_projects(tmp_path / "projects")
    await connected(api)
    task = (await api.post(TASKS, json={"jira_key": "CET-88"})).json()
    url = f"{TASKS}/{task['id']}"
    repo = root / "manifestService"
    both = [{"path": str(repo)}, {"path": str(root / "rating")}]  # the scripted planner's
    await api.put(f"{url}/repos", json={"repos": both})
    await api.post(f"{url}:plan")
    planned = await wait_for_plan(api, task["id"])
    # Both steps in the same repo: step 2 stacks on step 1 (M3-D2).
    edit = {
        "summary": "Two steps",
        "acceptance_criteria": ["Manifests show", "Rated"],
        "steps": [
            {"title": "Add the manifests endpoint", "repo_path": str(repo)},
            {"title": "Rate it", "repo_path": str(repo)},
        ],
    }
    edited = await api.put(f"{url}/plan", json=edit, headers={"If-Match": str(planned["version"])})
    assert edited.status_code == 200, edited.text
    approved = await api.post(f"{url}/plan:approve")
    assert approved.status_code == 200, approved.text
    return url, repo


async def test_exit_criterion_step_1_runs_on_its_branch_and_step_2_starts_from_it(
    client: httpx.AsyncClient,  # noqa: F811
    tmp_path: Path,
) -> None:
    url, repo = await approved_two_steps_in_one_repo(client, tmp_path)
    early = await client.post(f"{url}/steps/2:start")
    assert (early.status_code, early.json()["code"]) == (409, "STEP_NOT_READY")

    started = await client.post(f"{url}/steps:start-all", json={"context_ids": []})
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "in_progress"

    done = await wait_steps(client, url, ["done", "done"])
    one, two = done["steps"]
    assert one["branch"] == "wa/CET-88-1-add-the-manifests-endpoint"
    assert (one["start_point"], two["start_point"]) == (None, one["branch"])
    assert two["branch"] == "wa/CET-88-2-rate-it"
    assert one["summary"] == "Committed the step"
    assert done["cost_usd"] == 0.4
    assert done["step_queue"] == []
    assert await asyncio.to_thread(git_log, repo, two["branch"]) == ["step", "step", "init"]
    run = (await client.get(f"{RUNS}/{two['run_id']}")).json()
    assert run["profile"] == "implementer"
    assert "## Your step: 2. Rate it" in run["instructions"]
    started_lines = {e["summary"] for e in await activity(client, "tasks.step_started")}
    assert "Step 2 started: CET-88 — Rate it" in started_lines

    # The plan is locked now.
    locked = await client.post(f"{url}:plan", json={"notes": "redo"})
    assert (locked.status_code, locked.json()["code"]) == (409, "PLAN_LOCKED")

    # TSK-FR-08 / M3-D25: a follow-up on a finished step continues it on its branch.
    follow = await client.post(f"{url}/steps/1:follow-up", json={"text": "Also the null case"})
    assert follow.status_code == 200, follow.text
    again = await wait_steps(client, url, ["done", "done"])
    assert len(again["steps"][0]["run_ids"]) == 2
    continued = (await client.get(f"{RUNS}/{again['steps'][0]['run_id']}")).json()
    assert (continued["resumed"], continued["continues_id"]) == (True, one["run_id"])
    assert continued["workspace"]["branch"] == one["branch"]
    assert await asyncio.to_thread(git_log, repo, one["branch"]) == ["step", "step", "init"]

    # TSK-FR-05: the checklist.
    ticked = await client.put(f"{url}/plan/criteria/1", json={"checked": True})
    assert ticked.json()["plan"]["checked"] == [1]


async def test_steps_need_an_approved_plan(
    client: httpx.AsyncClient,  # noqa: F811
    tmp_path: Path,
) -> None:
    root = make_projects(tmp_path / "projects")
    await connected(client)
    task = (await client.post(TASKS, json={"jira_key": "CET-88"})).json()
    url = f"{TASKS}/{task['id']}"
    both = [{"path": str(root / "manifestService")}, {"path": str(root / "rating")}]
    await client.put(f"{url}/repos", json={"repos": both})
    await client.post(f"{url}:plan")
    await wait_for_plan(client, task["id"])

    response = await client.post(f"{url}/steps/1:start")
    assert (response.status_code, response.json()["code"]) == (409, "PLAN_NOT_APPROVED")
    follow = await client.post(f"{url}/steps/1:follow-up", json={"text": "x"})
    assert (follow.status_code, follow.json()["code"]) == (409, "STEP_NOT_STARTED")
