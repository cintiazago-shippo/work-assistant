"""Plan steps end to end (S3.5, TSK-FR-04, 05, 08; M3-D1, D2, D24, D25): HTTP -> tasks ->
agents platform (scripted implementer that really commits) -> git -> events -> step status."""

import asyncio
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.integration.modules.test_tasks_api import TASKS, activity, wait_for_plan
from tests.integration.platform.test_atlassian import (  # noqa: F401 - fixtures
    client,
    connected,
    fake,
    keychain,
    served,
)
from tests.support.git_repos import make_fake_gh, make_projects, with_bare_origin

RUNS = "/api/v1/agents/runs"


@pytest.fixture(autouse=True)
def fake_gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Draft PRs (S3.6) go through this gh; set before the app starts."""
    gh = make_fake_gh(tmp_path / "bin")
    monkeypatch.setenv("WA_GH_CLI", str(gh))
    return gh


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
    await asyncio.to_thread(with_bare_origin, repo, tmp_path / "origin.git")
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


async def test_exit_criterion_ticket_plan_step_run_approved_draft_pr_under_outcomes(
    client: httpx.AsyncClient,  # noqa: F811
    tmp_path: Path,
    fake_gh: Path,
) -> None:
    url, _ = await approved_two_steps_in_one_repo(client, tmp_path)
    await client.post(f"{url}/steps:start-all")
    done = await wait_steps(client, url, ["done", "done"])
    for _ in range(100):  # the card comes right after the step is saved as done
        if all(s["pr"] for s in done["steps"]):
            break
        await asyncio.sleep(0.05)
        done = (await client.get(url)).json()
    one, two = done["steps"]
    assert one["pr"]["status"] == "proposed"
    assert one["pr"]["title"] == "feat: the step (CET-88)"
    assert (one["pr"]["head"], one["pr"]["base"]) == (one["branch"], "main")
    assert [c["subject"] for c in one["pr"]["commits"]] == ["step"]
    assert two["pr"]["base"] == one["branch"]
    summaries = [o for o in done["outcomes"] if o["kind"] == "summary"]
    assert [(o["step"], o["content_md"]) for o in summaries] == [
        (1, "Committed the step"),
        (2, "Committed the step"),
    ]

    early = await client.post(f"{url}/steps/2/pr:open", json={"title": "two", "body": ""})
    assert (early.status_code, early.json()["code"]) == (409, "BASE_NOT_PUSHED")

    opened = await client.post(
        f"{url}/steps/1/pr:open", json={"title": "feat: endpoint (CET-88)", "body": "Body"}
    )
    assert opened.status_code == 200, opened.text
    task = opened.json()
    assert task["status"] == "in_review"
    assert task["steps"][0]["pr"]["status"] == "open"
    assert task["steps"][0]["pr"]["number"] == 41
    [pr] = [o for o in task["outcomes"] if o["kind"] == "pull_request"]
    assert (pr["title"], pr["step"], pr["source"]) == ("#41 feat: endpoint (CET-88)", 1, "agent")
    log = (fake_gh.parent / "gh.log").read_text()
    assert f"pr create --draft --base main --head {one['branch']}" in log
    [line] = await activity(client, "tasks.pull_request_opened")
    assert line["summary"] == "Draft PR #41 opened: CET-88 step 1"

    second = await client.post(f"{url}/steps/2/pr:open", json={"title": "two", "body": ""})
    assert second.json()["steps"][1]["pr"]["number"] == 42
    assert (
        f"--base {one['branch']} --head {two['branch']}" in (fake_gh.parent / "gh.log").read_text()
    )

    # Not now, and Open PR again on a step whose PR is open: the card offers its new pushes.
    dismissed = await client.post(f"{url}/steps/1/pr:dismiss")
    assert dismissed.json()["steps"][0]["pr"]["status"] == "open"  # nothing to dismiss

    # S3.7: Refresh without GitHub connected keeps the PRs and says why.
    refreshed = await client.post(f"{url}/prs:sync")
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["prs_synced_at"] is not None
    assert refreshed.json()["prs_sync_error"]
    assert refreshed.json()["done_suggested"] is False

    # TSK-FR-14: done, then cleanup after I confirm: the worktrees go.
    moved = await client.patch(url, json={"status": "done"})
    assert moved.status_code == 200, moved.text
    cleaned = await client.post(f"{url}:cleanup")
    assert cleaned.status_code == 200, cleaned.text
    assert cleaned.json()["cleaned_up_at"] is not None
    for step in cleaned.json()["steps"]:
        for run_id in step["run_ids"]:
            run = (await client.get(f"{RUNS}/{run_id}")).json()
            assert run["workspace"]["path"] is None
    [line] = await activity(client, "tasks.cleaned_up")
    assert line["summary"] == "Cleaned up CET-88: 2 worktrees, 0 branches"
