"""GitHub (S2.6): the gh adapter, the REST gateway, and GitHub's read-only MCP server for runs
through the proxy (M2-D2, M2-D15, M2-D16)."""

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import httpx2
import pytest
import uvicorn
from fastapi import FastAPI
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tests.conftest import TEST_TOKEN
from tests.integration.platform.test_agent_runs import make_settings
from tests.support.fake_github import TOKEN, FakeGitHubState, fake_gh, running_fake_github
from tests.support.fake_oauth_mcp import free_port
from work_assistant.modules.tasks.domain.steps import CiState, PrState, ReviewState
from work_assistant.modules.tasks.infrastructure.pr_status import GitHubPullRequestStatus
from work_assistant.platform.integrations.api import GITHUB, MCP_SERVERS, McpServers
from work_assistant.platform.integrations.application.ports import (
    GitHubNotConnected,
    GitHubRateLimited,
)
from work_assistant.platform.integrations.infrastructure.github_cli import InstalledGhCli
from work_assistant.platform.integrations.infrastructure.github_gateway import RestGitHubGateway
from work_assistant.platform.integrations.infrastructure.web_pages import HttpWebPages
from work_assistant.shared_kernel.application.facades import FacadeRegistry
from work_assistant.shared_kernel.domain.errors import InvalidValue, NotFound
from work_assistant.shared_kernel.infrastructure.db import Database

# ----------------------------------------------------------------------------- gh


async def test_m2_d2_the_token_comes_from_gh(tmp_path: Path) -> None:
    gh = InstalledGhCli({"WA_GH_CLI": str(fake_gh(tmp_path)), "GH_TOKEN": "ignored"})
    assert await gh.token() == TOKEN
    assert gh.locate() == str(tmp_path / "gh")


async def test_gh_not_logged_in_or_missing_says_what_to_run(tmp_path: Path) -> None:
    logged_out = InstalledGhCli({"WA_GH_CLI": str(fake_gh(tmp_path, token=None))})
    with pytest.raises(GitHubNotConnected, match="gh auth login"):
        await logged_out.token()
    missing = InstalledGhCli({"WA_GH_CLI": str(tmp_path / "nope")})
    with pytest.raises(GitHubNotConnected, match="brew install gh"):
        await missing.token()


async def test_the_token_is_cached_until_asked_fresh(tmp_path: Path) -> None:
    gh = InstalledGhCli({"WA_GH_CLI": str(fake_gh(tmp_path, token="first"))})
    assert await gh.token() == "first"
    fake_gh(tmp_path, token="second")
    assert await gh.token() == "first"
    assert await gh.token(fresh=True) == "second"


# ----------------------------------------------------------------------------- gateway


class StaticGh:
    def __init__(self, tokens: list[str]) -> None:
        self.tokens = tokens
        self.fresh_calls = 0

    def locate(self) -> str | None:
        return "/usr/local/bin/gh"

    async def token(self, *, fresh: bool = False) -> str:
        if fresh:
            self.fresh_calls += 1
            self.tokens = self.tokens[1:] or self.tokens
        return self.tokens[0]


PR = {
    "number": 35,
    "title": "OAuth sign-in",
    "state": "closed",
    "merged_at": "2026-12-11T12:00:00Z",
    "draft": False,
    "user": {"login": "cintiazago-shippo"},
    "html_url": "https://github.com/cintiazago-shippo/work-assistant/pull/35",
    "base": {"ref": "main"},
    "head": {"ref": "feat/s2.5-mcp-oauth", "sha": "abc123"},
    "mergeable_state": "clean",
    "requested_reviewers": [{"login": "reviewer1"}],
    "requested_teams": [{"slug": "platform"}],
    "additions": 900,
    "deletions": 40,
    "updated_at": "2026-12-11T12:00:00Z",
}


def github_api(seen: list[httpx2.Request], *, valid: str = TOKEN) -> httpx2.MockTransport:
    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.headers.get("authorization") != f"Bearer {valid}":
            return httpx2.Response(401, json={"message": "Bad credentials"})
        path = request.url.path
        routes: dict[str, Any] = {
            "/user": {"login": "cintiazago-shippo", "name": "Cintia"},
            "/repos/cintiazago-shippo/work-assistant/pulls/35": PR,
            "/search/issues": {
                "items": [
                    {
                        "number": 7,
                        "title": "Fix label rates",
                        "repository_url": "https://api.github.com/repos/goshippo/rates",
                        "user": {"login": "alice"},
                        "html_url": "https://github.com/goshippo/rates/pull/7",
                        "draft": True,
                        "updated_at": "2026-12-10T09:00:00Z",
                    }
                ]
            },
            "/repos/cintiazago-shippo/work-assistant/commits/abc123/check-runs": {
                "check_runs": [
                    {
                        "name": "backend",
                        "status": "completed",
                        "conclusion": "success",
                        "html_url": "https://github.com/x/runs/1",
                    },
                    {"name": "e2e", "status": "in_progress", "conclusion": None},
                ]
            },
            "/repos/cintiazago-shippo/work-assistant/commits/abc123/status": {
                "statuses": [{"context": "ci/legacy", "state": "pending", "target_url": None}]
            },
        }
        if path == "/repos/cintiazago-shippo/limited/pulls/1":
            return httpx2.Response(
                403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1765454400"}
            )
        if path in routes:
            return httpx2.Response(200, json=routes[path])
        return httpx2.Response(404, json={"message": "Not Found"})

    return httpx2.MockTransport(handle)


async def test_gateway_reads_prs_review_requests_and_checks() -> None:
    seen: list[httpx2.Request] = []
    gateway = RestGitHubGateway(StaticGh([TOKEN]), transport=github_api(seen))

    assert (await gateway.whoami()).login == "cintiazago-shippo"
    pr = await gateway.pull_request("cintiazago-shippo", "work-assistant", 35)
    assert (pr.state, pr.head, pr.head_sha) == ("merged", "feat/s2.5-mcp-oauth", "abc123")
    assert pr.requested_reviewers == ("reviewer1", "@platform")
    assert pr.updated_at == datetime(2026, 12, 11, 12, 0, tzinfo=UTC)

    (request,) = await gateway.review_requests()
    assert (request.owner, request.repo, request.number, request.draft) == (
        "goshippo",
        "rates",
        7,
        True,
    )
    search = next(r for r in seen if r.url.path == "/search/issues")
    assert search.url.params["q"] == "is:pr is:open review-requested:@me archived:false"

    checks = await gateway.checks("cintiazago-shippo", "work-assistant", 35)
    assert [(c.name, c.status, c.conclusion) for c in checks] == [
        ("backend", "completed", "success"),
        ("e2e", "in_progress", None),
        ("ci/legacy", "pending", None),
    ]
    assert all(r.headers["x-github-api-version"] == "2022-11-28" for r in seen)


async def test_s4_1_search_pages_and_reads_created_and_merged_times() -> None:
    seen: list[httpx2.Request] = []

    def item(n: int) -> dict[str, Any]:
        return {
            "number": n,
            "title": f"PR {n}",
            "repository_url": "https://api.github.com/repos/goshippo/rating",
            "user": {"login": "cintia"},
            "html_url": f"https://github.com/goshippo/rating/pull/{n}",
            "updated_at": "2026-12-16T15:00:00Z",
            "created_at": "2026-12-16T10:00:00Z",
            "pull_request": {"merged_at": "2026-12-16T14:00:00Z" if n % 2 else None},
        }

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        page = int(request.url.params["page"])
        numbers = range(1, 101) if page == 1 else range(101, 131)
        return httpx2.Response(200, json={"total_count": 130, "items": [item(n) for n in numbers]})

    gateway = RestGitHubGateway(StaticGh([TOKEN]), transport=httpx2.MockTransport(handle))
    found = await gateway.search_pull_requests("author:@me merged:2026-12-16..2026-12-17", 120)

    assert [r.url.params["page"] for r in seen] == ["1", "2"]
    assert seen[0].url.params["q"] == "is:pr author:@me merged:2026-12-16..2026-12-17"
    assert len(found) == 120
    assert found[0].created_at == datetime(2026, 12, 16, 10, 0, tzinfo=UTC)
    assert found[0].merged_at == datetime(2026, 12, 16, 14, 0, tzinfo=UTC)
    assert found[1].merged_at is None


async def test_s3_5_1_gateway_reads_commits_comments_and_pr_details() -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        path, page = request.url.path, request.url.params.get("page", "1")
        if path.endswith("/pulls/7"):
            return httpx2.Response(
                200,
                json={
                    "number": 7,
                    "title": "t",
                    "state": "closed",
                    "user": {"login": "dependabot[bot]", "type": "Bot"},
                    "html_url": "u",
                    "base": {"ref": "wa/x", "repo": {"default_branch": "main"}},
                    "head": {"ref": "h", "sha": "s"},
                    "created_at": "2026-12-01T10:00:00Z",
                    "merged_at": "2026-12-02T10:00:00Z",
                    "changed_files": 4,
                    "updated_at": "2026-12-02T10:00:00Z",
                },
            )
        if path.endswith("/commits"):
            n = 100 if page in ("1", "2") else 50  # 250 at most: three pages
            return httpx2.Response(
                200,
                json=[
                    {
                        "sha": f"{page}-{i}",
                        "commit": {
                            "author": {"date": "2026-11-30T09:00:00Z"},
                            "committer": {"date": "2026-12-01T09:00:00Z"},
                        },
                    }
                    for i in range(n)
                ],
            )
        kind_user = {"login": "ana"} if path.endswith("/pulls/7/comments") else {"login": "ci[bot]"}
        return httpx2.Response(
            200, json=[{"user": kind_user, "created_at": "2026-12-01T12:00:00Z"}]
        )

    gateway = RestGitHubGateway(StaticGh([TOKEN]), transport=httpx2.MockTransport(handle))
    pr = await gateway.pull_request("goshippo", "rating", 7)
    assert (pr.default_branch, pr.changed_files, pr.author_is_bot) == ("main", 4, True)
    assert pr.merged_at == datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
    commits = await gateway.pull_request_commits("goshippo", "rating", 7)
    assert len(commits) == 250
    assert commits[0].authored_at == datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
    assert commits[0].committed_at == datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    comments = await gateway.pull_request_comments("goshippo", "rating", 7)
    assert [(c.author, c.author_is_bot, c.kind) for c in comments] == [
        ("ana", False, "review"),
        ("ci[bot]", True, "conversation"),
    ]


async def test_gateway_asks_gh_again_after_a_401() -> None:
    gh = StaticGh(["gho_expired", TOKEN])
    gateway = RestGitHubGateway(gh, transport=github_api([]))
    assert (await gateway.whoami()).login == "cintiazago-shippo"
    assert gh.fresh_calls == 1


async def test_gateway_errors() -> None:
    gateway = RestGitHubGateway(StaticGh([TOKEN]), transport=github_api([]))
    with pytest.raises(NotFound):
        await gateway.pull_request("cintiazago-shippo", "work-assistant", 999)
    with pytest.raises(GitHubRateLimited, match="until"):
        await gateway.pull_request("cintiazago-shippo", "limited", 1)
    refused = RestGitHubGateway(StaticGh(["gho_bad"]), transport=github_api([]))
    with pytest.raises(GitHubNotConnected, match="gh auth refresh"):
        await refused.whoami()


# ----------------------------------------------------------------------------- app + MCP


@pytest.fixture
def fake() -> Iterator[FakeGitHubState]:
    with running_fake_github() as state:
        yield state


@pytest.fixture
async def served(
    db: Database,
    migrated: str,
    tmp_path: Path,
    fake: FakeGitHubState,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[tuple[FastAPI, str]]:
    monkeypatch.setenv("WA_GH_CLI", str(fake_gh(tmp_path)))
    port = free_port()
    settings = make_settings(migrated, tmp_path, port=port).model_copy(
        update={"github_api_url": fake.base_url, "github_mcp_url": f"{fake.base_url}/mcp"}
    )
    application = create_app_for(settings)
    server = uvicorn.Server(
        uvicorn.Config(application, host="127.0.0.1", port=port, log_level="warning")
    )
    task = asyncio.create_task(server.serve())
    while not server.started:
        if task.done():
            task.result()
        await asyncio.sleep(0.02)
    try:
        yield application, f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait_for(task, 10)


def create_app_for(settings: Any) -> FastAPI:
    from work_assistant.app.main import create_app  # noqa: PLC0415

    return create_app(settings)


@pytest.fixture
async def client(served: tuple[FastAPI, str]) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        base_url=served[1], headers={"Authorization": f"Bearer {TEST_TOKEN}"}, timeout=30
    ) as c:
        yield c


async def connected_github(client: httpx.AsyncClient) -> dict[str, Any]:
    status = (await client.get("/api/v1/integrations/github")).json()
    assert status["login"] == "cintiazago-shippo"
    assert status["server"] is None
    connected = await client.post("/api/v1/integrations/github:connect")
    assert connected.status_code == 200, connected.text
    server_id = connected.json()["server"]["id"]
    for _ in range(200):
        status = (await client.get("/api/v1/integrations/github")).json()
        if status["server"]["status"] == "connected":
            done: dict[str, Any] = status
            return done
        await asyncio.sleep(0.05)
    raise AssertionError(f"github {server_id} never connected: {status}")


async def test_connect_github_shows_who_and_the_tools(
    client: httpx.AsyncClient, fake: FakeGitHubState
) -> None:
    status = await connected_github(client)
    server = status["server"]
    assert server["name"] == "github"
    assert server["token_source"] == "gh"
    assert server["header_names"] == []  # the token is never stored
    assert {t["name"]: t["read_only"] for t in server["tools"]} == {
        "get_pull_request": True,
        "list_pull_requests": True,
    }
    assert fake.mcp_headers[-1]["x-mcp-readonly"] == "true"

    again = (await client.post("/api/v1/integrations/github:connect")).json()
    assert again["server"]["id"] == server["id"]  # connecting twice keeps one server


async def test_a_server_already_called_github_is_not_replaced(client: httpx.AsyncClient) -> None:
    await client.post(
        "/api/v1/integrations/mcp-servers",
        json={"name": "github", "transport": "http", "url": "http://127.0.0.1:1/mcp"},
    )
    refused = await client.post("/api/v1/integrations/github:connect")
    assert refused.status_code == 409
    assert "already exists" in refused.json()["detail"]


async def test_gh_logged_out_is_shown(
    client: httpx.AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_gh(tmp_path, token=None)  # same path as WA_GH_CLI: now logged out
    status = (await client.get("/api/v1/integrations/github")).json()
    assert status["login"] is None
    assert "gh auth login" in status["error"]
    refused = await client.post("/api/v1/integrations/github:connect")
    assert refused.status_code == 409


async def test_m2_d16_runs_read_github_through_the_proxy_read_only(
    client: httpx.AsyncClient, fake: FakeGitHubState, served: tuple[FastAPI, str]
) -> None:
    await connected_github(client)
    servers: McpServers = served[0].state.application.core.facades().get(MCP_SERVERS)
    resolved = await servers.resolve(["github"], "run-gh")
    (github,) = resolved.servers
    assert github.url is not None
    assert "/mcp-proxy/" in github.url
    assert github.headers == {}
    assert resolved.read_only_tools == frozenset(
        {"mcp__github__get_pull_request", "mcp__github__list_pull_requests"}
    )

    fake.mcp_headers.clear()
    async with (
        # The run tries to turn read-only off and to use its own token: both ignored.
        httpx2.AsyncClient(
            headers={"X-MCP-Readonly": "false", "Authorization": "Bearer stolen"}, timeout=30
        ) as http,
        Client(streamable_http_client(github.url, http_client=http)) as agent,
    ):
        result = await agent.call_tool(
            "get_pull_request",
            {"owner": "cintiazago-shippo", "repo": "work-assistant", "pull_number": 35},
        )
    assert "Add the MCP hub" in str(result.content)
    assert all(h["x-mcp-readonly"] == "true" for h in fake.mcp_headers)
    assert all(h["authorization"] == f"Bearer {TOKEN}" for h in fake.mcp_headers)
    await servers.release("run-gh")


async def test_the_github_facade(served: tuple[FastAPI, str]) -> None:
    gateway = served[0].state.application.core.facades().get(GITHUB)
    assert (await gateway.whoami()).login == "cintiazago-shippo"


def test_fixture_json_is_valid() -> None:
    assert json.loads(json.dumps(PR))["number"] == 35


async def test_s3_4b_the_gateway_reads_files_issues_and_pr_files() -> None:
    with running_fake_github() as fake:
        gateway = RestGitHubGateway(StaticGh([TOKEN]), api_url=fake.base_url)

        file = await gateway.file("goshippo", "manifestService", "docs/manifests.md", "main")
        assert file.text.startswith("# Manifests")
        with pytest.raises(NotFound):
            await gateway.file("goshippo", "manifestService", "nope.md")

        pr = await gateway.issue("goshippo", "manifestService", 412)
        assert (pr.title, pr.is_pull_request, pr.state) == (
            "Paginate manifest queries",
            True,
            "open",
        )
        assert pr.comments == ("bob: Looks good, one nit.",)
        [changed] = await gateway.pull_request_files("goshippo", "manifestService", 412)
        assert (changed.path, changed.additions, changed.deletions) == (
            "src/manifests/api.py",
            40,
            3,
        )


async def test_s3_4b_web_pages_become_text() -> None:
    with running_fake_github() as fake:
        page = await HttpWebPages().fetch(f"{fake.base_url}/pages/guide.html")
        assert page.title == "Carrier manifests guide"
        assert page.text.startswith("# Carrier manifests")
        assert "- USPS: SCAN form" in page.text
        assert "Menu" not in page.text  # navigation dropped
        assert "x()" not in page.text  # scripts dropped
        with pytest.raises(InvalidValue, match="answered 401"):  # needs a sign-in
            await HttpWebPages().fetch(f"{fake.base_url}/repos/x/y/issues/1")
    with pytest.raises(InvalidValue, match="http"):
        await HttpWebPages().fetch("file:///etc/passwd")


NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


async def test_s3_7_a_step_pr_is_read_with_ci_and_review() -> None:
    with running_fake_github() as fake:
        gateway = RestGitHubGateway(StaticGh([TOKEN]), api_url=fake.base_url)
        facades = FacadeRegistry()
        facades.register(GITHUB, gateway)
        status = GitHubPullRequestStatus(facades)
        url = "https://github.com/goshippo/rating/pull/124"
        fake.pulls[124] = {
            "base": "wa/CET-88-1-keys",
            "ci": "failure",
            "reviews": ["CHANGES_REQUESTED", "APPROVED"],
        }

        sync = await status.read(url, NOW)
        assert (sync.state, sync.ci, sync.review, sync.base) == (
            PrState.OPEN,
            CiState.FAILING,
            ReviewState.CHANGES_REQUESTED,  # two reviewers: one still asks for changes
            "wa/CET-88-1-keys",
        )
        [review, *_] = await gateway.reviews("goshippo", "rating", 124)
        assert review.state == "CHANGES_REQUESTED"

        fake.pulls[124] = {"state": "merged", "base": "main"}
        merged = await status.read(url, NOW)
        assert (merged.state, merged.merged_at, merged.ci) == (PrState.MERGED, NOW, CiState.NONE)
        with pytest.raises(InvalidValue):
            await status.read("https://example.com/x", NOW)


async def test_s5_1_teams_request_time_stacked_prs_and_labels() -> None:
    seen: list[str] = []

    def event(kind: str, at: str, user: str | None = None, team: str | None = None) -> Any:
        return {
            "event": kind,
            "created_at": at,
            **({"requested_reviewer": {"login": user}} if user else {}),
            **({"requested_team": {"slug": team}} if team else {}),
        }

    def handle(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        seen.append(f"{path}?{request.url.query.decode()}")
        if path == "/user/teams":
            return httpx2.Response(
                200, json=[{"slug": "payments", "organization": {"login": "goshippo"}}]
            )
        if path.endswith("/timeline"):
            if request.url.params["page"] == "1":
                return httpx2.Response(
                    200,
                    json=[event("commented", "2026-12-15T09:00:00Z")] * 99
                    + [event("review_requested", "2026-12-15T10:00:00Z", user="Cintia")],
                )
            return httpx2.Response(
                200,
                json=[
                    event("review_requested", "2026-12-16T11:00:00Z", team="payments"),
                    event("review_requested", "2026-12-17T08:00:00Z", user="someone-else"),
                ],
            )
        if path == "/repos/goshippo/billing/pulls":
            return httpx2.Response(200, json=[{"number": 2}, {"number": 3}])
        assert path == "/repos/goshippo/billing/pulls/7"
        return httpx2.Response(200, json=_pr_json(labels=[{"name": "urgent"}, {"name": "api"}]))

    gateway = RestGitHubGateway(StaticGh([TOKEN]), transport=httpx2.MockTransport(handle))

    assert await gateway.my_teams() == ["goshippo/payments"]
    at = await gateway.review_requested_at(
        "goshippo", "billing", 7, users=["cintia"], teams=["payments"]
    )
    assert at == datetime(2026, 12, 16, 11, 0, tzinfo=UTC)
    assert await gateway.open_pulls_on_base("goshippo", "billing", "feat/x") == 2
    assert "base=feat%2Fx" in seen[-1]
    assert "state=open" in seen[-1]
    assert (await gateway.pull_request("goshippo", "billing", 7)).labels == ("urgent", "api")


def _pr_json(**extra: Any) -> dict[str, Any]:
    return {
        "number": 7,
        "title": "Refunds",
        "state": "open",
        "html_url": "https://github.com/goshippo/billing/pull/7",
        "user": {"login": "lia"},
        "base": {"ref": "main", "repo": {"default_branch": "main"}},
        "head": {"ref": "feat/x", "sha": "abc"},
        "updated_at": "2026-12-16T15:00:00Z",
        "created_at": "2026-12-16T10:00:00Z",
        **extra,
    }


async def test_s5_1_a_failed_fresh_read_drops_the_cached_token(tmp_path: Path) -> None:
    gh = InstalledGhCli({"WA_GH_CLI": str(fake_gh(tmp_path))})
    assert await gh.token() == TOKEN
    fake_gh(tmp_path, token=None)
    with pytest.raises(GitHubNotConnected):
        await gh.token(fresh=True)
    with pytest.raises(GitHubNotConnected):
        await gh.token()  # not the stale cached one
