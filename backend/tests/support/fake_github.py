"""A fake GitHub for tests: the REST endpoints the gateway uses and an MCP server like
GitHub's hosted one. Both require ``Authorization: Bearer <TOKEN>``; the MCP side records
the headers it got (to check ``X-MCP-Readonly``)."""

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
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from tests.support.fake_oauth_mcp import free_port

TOKEN = "gho_fake_token_123"


@dataclass
class FakeGitHubState:
    base_url: str = ""
    #: The token the fake accepts (change it to make gh's token "expire").
    token: str = TOKEN
    mcp_headers: list[dict[str, str]] = field(default_factory=list)


def build_app(state: FakeGitHubState) -> Any:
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
        return JSONResponse({"login": "cintiazago-shippo", "name": "Cintia Zago"})

    class RequireToken(BaseHTTPMiddleware):
        async def dispatch(self, request: Request, call_next: Any) -> Response:
            if request.url.path.startswith("/mcp"):
                state.mcp_headers.append(dict(request.headers))
            if request.headers.get("authorization") != f"Bearer {state.token}":
                return JSONResponse({"message": "Bad credentials"}, status_code=401)
            return await call_next(request)  # type: ignore[no-any-return]

    app.router.routes.append(Route("/user", user))
    app.add_middleware(RequireToken)
    return app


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
