"""A fake GitHub for tests: the REST endpoints the gateway uses and an MCP server like
GitHub's hosted one. Both require ``Authorization: Bearer <TOKEN>``; the MCP side records
the headers it got (to check ``X-MCP-Readonly``)."""

import base64
import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from tests.support.fake_oauth_mcp import free_port

TOKEN = "gho_fake_token_123"
ME_LOGIN = "cintiazago-shippo"


@dataclass
class FakeGitHubState:
    base_url: str = ""
    #: The token the fake accepts (change it to make gh's token "expire").
    token: str = TOKEN
    mcp_headers: list[dict[str, str]] = field(default_factory=list)
    #: Pull requests the REST API serves (S3.7 sync), by number: state (open | closed |
    #: merged), base, head, ci (success | failure | pending | none), reviews [states].
    #: Unknown numbers get an open draft PR with passing CI. ``POST /_test/pulls/{number}``
    #: changes one (no token needed), e.g. ``{"state": "merged"}``. Impact (S3.5.1) also
    #: reads ``author``, ``author_type``, ``created_at``, ``merged_at``, ``additions``,
    #: ``deletions``, ``files`` [paths], ``default_branch``, ``commits`` [[authored,
    #: committed]], ``review_comments`` and ``conversation`` [logins]; S3.5.3 ``patches``
    #: {path: diff} (else a one-line diff per file). Reviews (S5.1): ``draft`` (default
    #: True), ``requested`` [logins] (default [me]), ``teams`` [slugs], ``labels`` [names],
    #: ``requested_at`` (the timeline's ``review_requested`` time, for me or the first team).
    pulls: dict[int, dict[str, Any]] = field(default_factory=dict)
    #: What ``/search/issues`` answers (S4.1), by the query's kind: ``merged`` (is:merged),
    #: ``reviewed`` (reviewed-by), ``authored`` (anything else); items as GitHub sends them,
    #: kept to the query's ``merged:`` / ``updated:`` / ``created:`` days. ``POST
    #: /_test/search/{kind}`` sets them (S3.5.1).
    search: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    queries: list[str] = field(default_factory=list)
    #: ``/user/teams`` (S5.1), as ``org/slug``; None answers 403 (a token without read:org).
    teams: list[str] | None = field(default_factory=lambda: ["goshippo/payments"])
    #: What was posted (S5.5): ``{"kind": "review" | "file_comment", "number", "body": <the
    #: request's JSON>}``; ``GET /_test/posted`` answers it. A PR with ``refuse_review``
    #: answers 422 with that message.
    posted: list[dict[str, Any]] = field(default_factory=list)


def build_app(state: FakeGitHubState) -> Any:  # noqa: PLR0915 - one route per endpoint
    mcp = MCPServer("fake-github")

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def get_pull_request(owner: str, repo: str, pull_number: int) -> str:
        """Get a pull request."""
        return f"{owner}/{repo}#{pull_number}: Add the MCP hub"

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def list_pull_requests(owner: str, repo: str) -> str:
        """List pull requests."""
        return "#34, #35"

    app = mcp.streamable_http_app(host="127.0.0.1")

    async def user(request: Request) -> Response:
        return JSONResponse({"login": ME_LOGIN, "name": "Cintia Zago"})

    # S3.4b: what context links read (a PR's conversation and files, a file, a web page).
    async def issue(request: Request) -> Response:
        if request.path_params["number"] != "412":
            return JSONResponse({"message": "Not Found"}, status_code=404)
        return JSONResponse(
            {
                "number": 412,
                "title": "Paginate manifest queries",
                "state": "open",
                "user": {"login": "ana"},
                "html_url": "https://github.com/goshippo/manifestService/pull/412",
                "body": "Adds cursor paging to `GET /manifests`.",
                "pull_request": {"merged_at": None},
            }
        )

    async def comments(request: Request) -> Response:
        p = state.pulls.get(int(request.path_params["number"]), {})
        if "conversation" in p:
            return JSONResponse(_comments(p["conversation"]) if _first_page(request) else [])
        return JSONResponse([{"user": {"login": "bob"}, "body": "Looks good, one nit."}])

    async def review_comments(request: Request) -> Response:
        p = state.pulls.get(int(request.path_params["number"]), {})
        return JSONResponse(_comments(p.get("review_comments", [])) if _first_page(request) else [])

    async def commits(request: Request) -> Response:
        p = state.pulls.get(int(request.path_params["number"]), {})
        return JSONResponse(
            [
                {
                    "sha": f"c{i}",
                    "commit": {"author": {"date": a}, "committer": {"date": c}},
                }
                for i, (a, c) in enumerate(p.get("commits", []))
            ]
            if _first_page(request)
            else []
        )

    async def pull_files(request: Request) -> Response:
        p = state.pulls.get(int(request.path_params["number"]), {})
        if "files" in p:
            return JSONResponse(
                [
                    {
                        "filename": f,
                        "status": "modified",
                        "additions": 1,
                        "deletions": 0,
                        "patch": p.get("patches", {}).get(f, f"@@ -0,0 +1 @@\n+change in {f}"),
                    }
                    for f in p["files"]
                ]
                if _first_page(request)
                else []
            )
        return JSONResponse(
            [
                {
                    "filename": "src/manifests/api.py",
                    "status": "modified",
                    "additions": 40,
                    "deletions": 3,
                }
            ]
        )

    async def contents(request: Request) -> Response:
        path = request.path_params["path"]
        if path != "docs/manifests.md":
            return JSONResponse({"message": "Not Found"}, status_code=404)
        text = base64.b64encode(b"# Manifests\n\nHow paging works.\n").decode()
        return JSONResponse(
            {
                "type": "file",
                "size": 30,
                "content": text,
                "html_url": "https://github.com/goshippo/manifestService/blob/main/docs/manifests.md",
            }
        )

    async def page(request: Request) -> Response:
        name = request.path_params["name"]
        if name == "login.html":
            return HTMLResponse("<html><body><form>Sign in</form></body></html>")
        return HTMLResponse(
            "<html><head><title>Carrier manifests guide</title><script>x()</script></head>"
            "<body><nav>Menu</nav><h1>Carrier manifests</h1><p>"
            + "A manifest lists the shipments a carrier picks up. " * 10
            + "</p><ul><li>USPS: SCAN form</li><li>UPS: end of day</li></ul></body></html>"
        )

    def pull(number: int) -> dict[str, Any]:
        return {
            "state": "open",
            "base": "main",
            "head": f"wa/branch-{number}",
            "ci": "success",
            "reviews": [],
            **state.pulls.get(number, {}),
        }

    async def pull_request(request: Request) -> Response:
        number = int(request.path_params["number"])
        p = pull(number)
        merged = p["state"] == "merged"
        return JSONResponse(
            {
                "number": number,
                "title": p.get("title", f"PR {number}"),
                "state": "closed" if merged else p["state"],
                "merged_at": p.get("merged_at", "2026-12-16T12:00:00Z") if merged else None,
                "created_at": p.get("created_at", "2026-12-14T12:00:00Z"),
                "draft": p.get("draft", True),
                "user": {"login": p.get("author", "cintia"), "type": p.get("author_type", "User")},
                "requested_reviewers": [{"login": x} for x in p.get("requested", [ME_LOGIN])],
                "requested_teams": [{"slug": x} for x in p.get("teams", [])],
                "labels": [{"name": x} for x in p.get("labels", [])],
                "additions": p.get("additions", 0),
                "deletions": p.get("deletions", 0),
                "changed_files": len(p.get("files", [])),
                "html_url": f"https://github.com/{request.path_params['owner']}/"
                f"{request.path_params['repo']}/pull/{number}",
                "base": {
                    "ref": p["base"],
                    "repo": {"default_branch": p.get("default_branch", "main")},
                },
                "head": {"ref": p["head"], "sha": f"sha{number}"},
                "body": p.get("body", ""),
                "updated_at": "2026-12-16T12:00:00Z",
            }
        )

    async def check_runs(request: Request) -> Response:
        number = int(request.path_params["sha"].removeprefix("sha") or 0)
        ci = pull(number)["ci"]
        if ci == "none":
            return JSONResponse({"check_runs": []})
        status, conclusion = ("in_progress", None) if ci == "pending" else ("completed", ci)
        return JSONResponse(
            {"check_runs": [{"name": "ci", "status": status, "conclusion": conclusion}]}
        )

    async def commit_status(request: Request) -> Response:
        return JSONResponse({"statuses": []})

    async def reviews(request: Request) -> Response:
        states = pull(int(request.path_params["number"]))["reviews"]
        return JSONResponse(
            [
                st
                if isinstance(st, dict)  # a whole review: {"user", "state", "submitted_at"}
                else {
                    "user": {"login": f"r{i}"},
                    "state": st,
                    "submitted_at": "2026-12-16T11:00:00Z",
                }
                for i, st in enumerate(states)
            ]
        )

    async def search(request: Request) -> Response:
        q = request.query_params.get("q", "")
        state.queries.append(q)
        kind = (
            "merged"
            if "is:merged" in q
            else "reviewed"
            if "reviewed-by" in q
            else "review"
            if "review-requested" in q
            else "authored"
        )
        items = [i for i in state.search.get(kind, []) if _in_range(q, i)]
        return JSONResponse({"total_count": len(items), "items": items})

    async def timeline(request: Request) -> Response:
        p = pull(int(request.path_params["number"]))
        if "requested_at" not in p or not _first_page(request):
            return JSONResponse([])
        who = (
            {"requested_reviewer": {"login": ME_LOGIN}}
            if ME_LOGIN in p.get("requested", [ME_LOGIN])
            else {"requested_team": {"slug": p.get("teams", ["?"])[0]}}
        )
        return JSONResponse([{"event": "review_requested", "created_at": p["requested_at"], **who}])

    async def pulls_on_base(request: Request) -> Response:
        base = request.query_params.get("base")
        return JSONResponse(
            [
                {"number": n}
                for n in state.pulls
                if pull(n)["base"] == base and pull(n)["state"] == "open"
            ]
        )

    async def my_teams(request: Request) -> Response:
        if state.teams is None:
            return JSONResponse({"message": "Resource not accessible"}, status_code=403)
        return JSONResponse(
            [
                {"slug": t.split("/", 1)[1], "organization": {"login": t.split("/", 1)[0]}}
                for t in state.teams
            ]
        )

    async def set_search(request: Request) -> Response:
        state.search[request.path_params["kind"]] = await request.json()
        return JSONResponse({"items": len(state.search[request.path_params["kind"]])})

    async def set_pull(request: Request) -> Response:
        number = int(request.path_params["number"])
        state.pulls[number] = {**state.pulls.get(number, {}), **(await request.json())}
        return JSONResponse(pull(number))

    async def post_review(request: Request) -> Response:
        number = int(request.path_params["number"])
        body = await request.json()
        refused = state.pulls.get(number, {}).get("refuse_review")
        if refused or body.get("event") not in ("COMMENT", "APPROVE", "REQUEST_CHANGES"):
            return JSONResponse({"message": refused or "bad event"}, status_code=422)
        state.posted.append({"kind": "review", "number": number, "body": body})
        owner, repo = request.path_params["owner"], request.path_params["repo"]
        return JSONResponse({
            "id": len(state.posted),
            "html_url": f"https://github.com/{owner}/{repo}/pull/{number}"
            f"#pullrequestreview-{len(state.posted)}",
        })  # fmt: skip

    async def post_file_comment(request: Request) -> Response:
        number = int(request.path_params["number"])
        body = await request.json()
        if body.get("subject_type") != "file":
            return JSONResponse({"message": "only file comments here"}, status_code=422)
        state.posted.append({"kind": "file_comment", "number": number, "body": body})
        return JSONResponse({"id": len(state.posted)}, status_code=201)

    async def get_posted(request: Request) -> Response:
        return JSONResponse(state.posted)

    class RequireToken(BaseHTTPMiddleware):
        async def dispatch(self, request: Request, call_next: Any) -> Response:
            if request.url.path.startswith("/mcp"):
                state.mcp_headers.append(dict(request.headers))
            if request.url.path.startswith(("/pages/", "/_test/")):  # public page, test control
                return await call_next(request)  # type: ignore[no-any-return]
            if request.headers.get("authorization") != f"Bearer {state.token}":
                return JSONResponse({"message": "Bad credentials"}, status_code=401)
            return await call_next(request)  # type: ignore[no-any-return]

    app.router.routes.append(
        Route("/repos/{owner}/{repo}/pulls/{number}/reviews", post_review, methods=["POST"])
    )
    app.router.routes.append(
        Route("/repos/{owner}/{repo}/pulls/{number}/comments", post_file_comment, methods=["POST"])
    )
    app.router.routes.append(Route("/_test/posted", get_posted))
    app.router.routes.append(Route("/user", user))
    app.router.routes.append(Route("/user/teams", my_teams))
    app.router.routes.append(Route("/repos/{owner}/{repo}/pulls", pulls_on_base))
    app.router.routes.append(Route("/repos/{owner}/{repo}/issues/{number}/timeline", timeline))
    app.router.routes.append(Route("/search/issues", search))
    app.router.routes.append(Route("/repos/{owner}/{repo}/issues/{number}", issue))
    app.router.routes.append(Route("/repos/{owner}/{repo}/issues/{number}/comments", comments))
    app.router.routes.append(Route("/repos/{owner}/{repo}/pulls/{number}/files", pull_files))
    app.router.routes.append(Route("/repos/{owner}/{repo}/pulls/{number}/commits", commits))
    app.router.routes.append(
        Route("/repos/{owner}/{repo}/pulls/{number}/comments", review_comments)
    )
    app.router.routes.append(Route("/repos/{owner}/{repo}/pulls/{number}", pull_request))
    app.router.routes.append(Route("/repos/{owner}/{repo}/pulls/{number}/reviews", reviews))
    app.router.routes.append(Route("/repos/{owner}/{repo}/commits/{sha}/check-runs", check_runs))
    app.router.routes.append(Route("/repos/{owner}/{repo}/commits/{sha}/status", commit_status))
    app.router.routes.append(Route("/_test/pulls/{number}", set_pull, methods=["POST"]))
    app.router.routes.append(Route("/_test/search/{kind}", set_search, methods=["POST"]))
    app.router.routes.append(Route("/repos/{owner}/{repo}/contents/{path:path}", contents))
    app.router.routes.append(Route("/pages/{name}", page))
    app.add_middleware(RequireToken)
    return app


def _in_range(query: str, item: dict[str, Any]) -> bool:
    """``merged:A..B`` / ``updated:A..B`` / ``created:A..B``, by calendar day (S3.5.1):
    items without that date always match."""
    for qualifier, value in (
        ("merged", (item.get("pull_request") or {}).get("merged_at")),
        ("updated", item.get("updated_at")),
        ("created", item.get("created_at")),
    ):
        found = re.search(rf"\b{qualifier}:(\S+)\.\.(\S+)", query)
        if found and value and not found.group(1)[:10] <= value[:10] <= found.group(2)[:10]:
            return False
    return True


def _first_page(request: Request) -> bool:
    return request.query_params.get("page", "1") == "1"


def _comments(logins: list[str]) -> list[dict[str, Any]]:
    return [
        {
            "user": {"login": who, "type": "Bot" if who.endswith("[bot]") else "User"},
            "body": "…",
            "created_at": "2026-12-15T12:00:00Z",
        }
        for who in logins
    ]


@contextmanager
def running_fake_github() -> Iterator[FakeGitHubState]:
    """``state.base_url`` serves ``/user`` and the MCP endpoint ``/mcp``."""
    state = FakeGitHubState()
    port = free_port()
    state.base_url = f"http://127.0.0.1:{port}"
    server = uvicorn.Server(
        uvicorn.Config(build_app(state), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started:
        if time.time() > deadline:
            raise RuntimeError("the fake GitHub didn't start")
        time.sleep(0.02)
    try:
        yield state
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def fake_gh(folder: Path, token: str | None = TOKEN) -> Path:
    """A ``gh`` script: ``gh auth token`` prints ``token``, or fails as if logged out."""
    script = folder / "gh"
    if token is None:
        body = 'echo "You are not logged into any GitHub hosts. Run gh auth login" >&2\nexit 1'
    else:
        body = f'[ "$1 $2" = "auth token" ] && echo "{token}" && exit 0\nexit 1'
    script.write_text(f"#!/bin/sh\n{body}\n")
    script.chmod(0o755)
    return script


if __name__ == "__main__":  # for the desktop e2e: prints its address, serves until killed
    import contextlib
    import sys

    with running_fake_github() as running, contextlib.suppress(KeyboardInterrupt):
        print(running.base_url, flush=True)
        sys.stdin.read()
