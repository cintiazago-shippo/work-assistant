"""The review queue end to end (S5.1): a fake GitHub → ``POST /reviews/queue:refresh`` →
Postgres → ``GET /reviews/queue``; snooze, move, a PR leaving, GitHub signed out
(REV-FR-01, 02, M5-D1, P1, P2)."""

import asyncio
import subprocess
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
from tests.support.git_repos import git, make_repo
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


#: Replaces the built-in pr-reviewer (same id wins): no model, a fixed review (S5.3).
PR_REVIEWER = """
id: pr-reviewer
name: PR reviewer (scripted)
runtime: scripted
workspace: git_worktree_readonly
repo_optional: true
read_only: true
prompt: "Review: {{ instructions }} {% for d in context %}{{ d.path }} {% endfor %}"
script:
  - delay: 0.05
  - say: "Reading the diff"
  - cost: 0.84
  - summary: "Reviewed"
  - output:
      summary: "Verifies both signature headers."
      risk: {level: medium, reason: "Touches request authentication."}
      findings:
        - file: webhooks/signing.py
          line: 1
          side: new
          severity: major
          category: security
          message: "== on secrets can leak timing."
          suggested_comment: "Could we use hmac.compare_digest here?"
        - file: webhooks/signing.py
          line: 90
          side: new
          severity: nit
          category: style
          message: "Long function."
          suggested_comment: "Maybe split this?"
"""


@pytest.fixture
async def app(
    db: Database,
    migrated: str,
    fake: FakeGitHubState,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[FastAPI]:
    monkeypatch.setenv("WA_GH_CLI", str(fake_gh(tmp_path)))
    data = tmp_path / "data"
    (data / "agents").mkdir(parents=True)
    (data / "agents" / "pr-reviewer.yaml").write_text(PR_REVIEWER)
    (tmp_path / "projects").mkdir()
    application = create_app(
        Settings(
            session_token=SecretStr(TEST_TOKEN),
            database_url=migrated,
            log_json=False,
            timezone="UTC",
            data_dir=data,
            repos_root=tmp_path / "projects",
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
    # Waiting counts weekday hours only, so it depends on when the test runs
    waited = int(refunds["waiting_hours"])
    assert waited in (0, 1, 2)
    assert [r["label"] for r in refunds["reasons"]] == [
        f"Waiting {round(refunds['waiting_hours'])} h",
        "Label urgent",
        "1 open PR stacked on it",
        "CI passing",
        "Size +90 / \u22124",
    ]
    assert refunds["score"] == sum(r["points"] for r in refunds["reasons"])
    assert refunds["score"] - refunds["reasons"][0]["points"] == 30 + 12 + 10 + 10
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
    # Same wait; sizes set the order (+10, +7, 0): waiting hours skip weekends, so hours
    # alone would depend on the day the test runs.
    for n, lines in ((1, 50), (2, 300), (3, 700)):
        fake.pulls[n] = {"draft": False, "additions": lines, "requested_at": hours_ago(1)}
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


def git_out(cwd: Path, *args: str) -> str:
    done = subprocess.run(  # noqa: S603 - test helper
        ["git", *args],  # noqa: S607
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def clone_with_pr(projects: Path, origin: Path, number: int) -> str:
    """``projects/webhooks``, whose origin looks like GitHub but is a local bare repo holding
    ``refs/pull/<number>/head`` (as GitHub does). The PR head commit."""
    clone = make_repo(projects / "webhooks", origin="https://github.com/goshippo/webhooks.git")
    git(clone, "init", "-q", "--bare", str(origin))
    git(clone, "config", f"url.{origin}.insteadOf", "https://github.com/goshippo/webhooks.git")
    git(clone, "checkout", "-q", "-b", "pr")
    (clone / "signing.py").write_text("if header == expected:\n")
    git(clone, "add", "signing.py")
    git(clone, "commit", "-q", "-m", "pr")
    head = git_out(clone, "rev-parse", "HEAD")
    git(clone, "push", "-q", "origin", f"HEAD:refs/pull/{number}/head")
    git(clone, "checkout", "-q", "main")
    git(clone, "branch", "-q", "-D", "pr")
    return head


async def wait_ai(client: httpx.AsyncClient, item_id: str, state: str) -> dict[str, Any]:
    for _ in range(200):
        answer = (await client.get(f"{API}/{item_id}/ai-review")).json()
        if answer.get("state") == state:
            review: dict[str, Any] = answer
            return review
        await asyncio.sleep(0.05)
    raise AssertionError(f"the AI review never got to {state}: {answer}")


async def test_rev_fr_03_ai_review_reads_a_checkout_of_the_pr_and_keeps_its_findings(
    client: httpx.AsyncClient, fake: FakeGitHubState, tmp_path: Path
) -> None:
    head = clone_with_pr(tmp_path / "projects", tmp_path / "origin.git", 418)
    fake.search = {"review": [found(418)]}
    fake.pulls[418] = {
        "draft": False,
        "files": ["webhooks/signing.py"],
        "patches": {"webhooks/signing.py": "@@ -0,0 +1,3 @@\n+a\n+b\n+c"},
    }
    [item] = (await refresh(client))["items"]
    assert item["ai"] is None
    assert (await client.get(f"{API}/{item['id']}/ai-review")).status_code == 404

    started = await client.post(f"{API}/{item['id']}/ai-review")
    assert started.status_code == 201, started.text
    again = await client.post(f"{API}/{item['id']}/ai-review")
    assert again.status_code in (201, 409)  # 409 while the first one runs

    review = await wait_ai(client, item["id"], "done")
    assert review["checkout"] is True
    assert review["checkout_note"] is None
    assert (review["summary"], review["risk"], review["cost_usd"]) == (
        "Verifies both signature headers.",
        "medium",
        0.84,
    )
    assert [(f["line"], f["on_diff"]) for f in review["findings"]] == [(1, True), (90, False)]
    assert review["stale"] is False
    queued = (await client.get(f"{API}/queue")).json()["items"][0]["ai"]
    assert (queued["state"], queued["findings"], queued["risk"]) == ("done", 2, "medium")
    # The PR head was fetched (objects only): no branch or ref of ours is left in the clone
    clone = tmp_path / "projects" / "webhooks"
    assert git_out(clone, "cat-file", "-t", head) == "commit"
    assert git_out(clone, "for-each-ref", "--format=%(refname)", "refs/heads") == "refs/heads/main"


async def test_without_a_clone_the_review_reads_the_diff_and_says_why(
    client: httpx.AsyncClient, fake: FakeGitHubState
) -> None:
    fake.search = {"review": [found(9, "api")]}
    fake.pulls[9] = {"draft": False, "files": ["webhooks/signing.py"]}
    [item] = (await refresh(client))["items"]

    assert (await client.post(f"{API}/{item['id']}/ai-review")).status_code == 201
    review = await wait_ai(client, item["id"], "done")

    assert review["checkout"] is False
    assert review["checkout_note"].startswith("no clone of goshippo/api under ")


async def test_rev_fr_04_workspace_diff_drafts_and_findings(
    client: httpx.AsyncClient, fake: FakeGitHubState
) -> None:
    fake.search = {"review": [found(9, "api")]}
    fake.pulls[9] = {
        "draft": False,
        "body": "Verifies both headers.",
        "files": ["webhooks/signing.py", "logo.png"],
        "patches": {
            "webhooks/signing.py": "@@ -1,2 +1,2 @@\n a\n-b\n+B",
            "logo.png": None,
        },
    }
    [item] = (await refresh(client))["items"]
    base = f"{API}/{item['id']}"

    diff = (await client.get(f"{base}/diff")).json()
    signing, logo = diff["files"]
    assert signing["hunks"][0]["lines"] == [
        {"kind": "ctx", "old": 1, "new": 1, "text": "a"},
        {"kind": "del", "old": 2, "new": None, "text": "b"},
        {"kind": "add", "old": None, "new": 2, "text": "B"},
    ]
    assert (signing["shown_to_ai"], logo["binary"], logo["hunks"]) == (True, True, [])

    # My own comment on a line, then edited; nothing goes to GitHub
    mine = await client.post(
        f"{base}/drafts", json={"file": "webhooks/signing.py", "line": 2, "body": " Why B? "}
    )
    assert mine.status_code == 201, mine.text
    draft = mine.json()
    assert (draft["body"], draft["side"], draft["head_sha"]) == ("Why B?", "new", "sha9")
    edited = await client.patch(f"{base}/drafts/{draft['id']}", json={"body": "Why uppercase B?"})
    assert edited.json()["body"] == "Why uppercase B?"
    queue = (await client.get(f"{API}/queue")).json()["items"][0]
    assert (queue["drafts"], queue["status"]) == (1, "in_progress")
    blank = await client.post(f"{base}/drafts", json={"file": "x", "line": 1, "body": "   "})
    assert blank.status_code == 422

    # The AI's findings: accept one (a draft from its suggested comment), dismiss one
    assert (await client.post(f"{base}/ai-review")).status_code == 201
    review = await wait_ai(client, item["id"], "done")
    assert [f["outcome"] for f in review["findings"]] == [None, None]
    accepted = await client.post(f"{base}/ai-review/findings/f1:accept")
    assert accepted.status_code == 200, accepted.text
    body = accepted.json()
    assert body["draft"]["body"] == "Could we use hmac.compare_digest here?"
    assert body["draft"]["finding_id"] == "f1"
    assert body["review"]["findings"][0]["outcome"] == "accepted"
    file_note = (await client.post(f"{base}/ai-review/findings/f2:accept")).json()["draft"]
    assert file_note["line"] is None  # line 90 isn't in the diff: a comment on the file
    again = await client.post(f"{base}/ai-review/findings/f1:dismiss")
    assert again.status_code == 409
    summary = (await client.get(f"{API}/queue")).json()["items"][0]
    assert (summary["drafts"], summary["ai"]["open_findings"]) == (3, 0)

    # Discarding a finding's draft reopens it; reopening an accepted one discards its draft
    await client.delete(f"{base}/drafts/{file_note['id']}")
    reopened = (await client.post(f"{base}/ai-review/findings/f1:reopen")).json()
    assert [f["outcome"] for f in reopened["findings"]] == [None, None]
    drafts = (await client.get(f"{base}/drafts")).json()["items"]
    assert [d["body"] for d in drafts] == ["Why uppercase B?"]

    # Drafts survive the PR leaving and coming back
    fake.search = {"review": []}
    await refresh(client)
    fake.search = {"review": [found(9, "api")]}
    await refresh(client)
    assert len((await client.get(f"{base}/drafts")).json()["items"]) == 1
    assert (await client.delete(f"{base}/drafts/{drafts[0]['id']}")).status_code == 204
    final = (await client.get(f"{API}/queue")).json()["items"][0]
    assert (final["drafts"], final["status"]) == (0, "pending")


async def test_rev_fr_05_preview_then_post_exactly_the_ticked_comments(
    client: httpx.AsyncClient, fake: FakeGitHubState
) -> None:
    """SEC-NFR-16: the preview posts nothing; *Post review* sends one review with the ticked
    line comments and the ticked file comment, on the preview's head commit."""
    fake.search = {"review": [found(11)]}
    fake.pulls[11] = {
        "draft": False,
        "files": ["webhooks/signing.py"],
        "patches": {"webhooks/signing.py": "@@ -1,2 +1,2 @@\n a\n-b\n+B"},
    }
    [item] = (await refresh(client))["items"]
    base = f"{API}/{item['id']}"
    ids = []
    for line, body in ((2, "Why B?"), (None, "Add a test?"), (1, "Keep me")):
        made = await client.post(
            f"{base}/drafts",
            json={"file": "webhooks/signing.py", "line": line, "body": body, "line_text": "B"},
        )
        ids.append(made.json()["id"])

    request = {"event": "REQUEST_CHANGES", "body": "Two things", "draft_ids": ids[:2]}
    preview = await client.post(f"{base}/submission:preview", json=request)
    assert preview.status_code == 200, preview.text
    shown = preview.json()
    assert (shown["login"], shown["head_sha"], shown["kept"]) == ("cintiazago-shippo", "sha11", 1)
    assert [(c["line"], c["flagged"]) for c in shown["comments"]] == [(None, False), (2, False)]
    assert fake.posted == []
    no_summary = await client.post(f"{base}/submission:preview", json={**request, "body": ""})
    assert no_summary.status_code == 422

    stale = await client.post(f"{base}/submission", json={**request, "head_sha": "old"})
    assert stale.status_code == 409
    posted = await client.post(f"{base}/submission", json={**request, "head_sha": "sha11"})
    assert posted.status_code == 200, posted.text
    assert posted.json() == {
        "url": "https://github.com/goshippo/webhooks/pull/11#pullrequestreview-1",
        "posted": 2,
        "kept": 1,
        "failed": [],
    }
    review, file_comment = fake.posted
    assert review["body"] == {
        "commit_id": "sha11",
        "event": "REQUEST_CHANGES",
        "body": "Two things",
        "comments": [{"path": "webhooks/signing.py", "line": 2, "side": "RIGHT", "body": "Why B?"}],
    }
    assert file_comment["body"] == {
        "commit_id": "sha11",
        "path": "webhooks/signing.py",
        "body": "Add a test?",
        "subject_type": "file",
    }
    assert [d["body"] for d in (await client.get(f"{base}/drafts")).json()["items"]] == ["Keep me"]
    assert (await client.get(f"{API}/queue")).json()["items"] == []  # left at once
    await refresh(client)  # GitHub still lists the request I answered
    assert (await client.get(f"{API}/queue")).json()["items"] == []
    entries = (await client.get("/api/v1/activity")).json()["items"]
    assert any(
        e["summary"] == "Reviewed goshippo/webhooks#11 · Changes requested · 2 comments"
        for e in entries
    )


async def test_rev_fr_05_github_refusing_the_review_loses_nothing(
    client: httpx.AsyncClient, fake: FakeGitHubState
) -> None:
    fake.search = {"review": [found(12)]}
    fake.pulls[12] = {"draft": False, "refuse_review": "Can not approve your own pull request"}
    [item] = (await refresh(client))["items"]
    base = f"{API}/{item['id']}"
    refused = await client.post(
        f"{base}/submission", json={"event": "APPROVE", "head_sha": "sha12", "draft_ids": []}
    )
    assert refused.status_code == 409
    assert "Can not approve your own pull request" in refused.json()["detail"]
    assert len((await client.get(f"{API}/queue")).json()["items"]) == 1
