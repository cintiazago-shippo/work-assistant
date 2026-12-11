"""Local proxy for MCP servers that sign in (M2-D15).

A run is given ``http://127.0.0.1:<port>/api/v1/integrations/mcp-proxy/<key>/<server>``.
The key is random, opens only that run's servers and only until the run ends; requests
carrying it are forwarded to the real server with a fresh access token (refreshed by the
MCP SDK's OAuth provider when needed), and responses — including the streamable-HTTP SSE
stream and the ``Mcp-Session-Id`` header — are streamed back. Tokens never reach the
agent's process.
"""

import json
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx2
import structlog
from fastapi import APIRouter, Request, Response
from starlette.background import BackgroundTask
from starlette.responses import JSONResponse, StreamingResponse

from work_assistant.platform.integrations.application.ports import (
    GitHubCli,
    GitHubNotConnected,
    OAuthTarget,
    ProxyUpstream,
)
from work_assistant.platform.integrations.domain.connection import (
    TOKEN_SOURCE_HEADERS,
    TokenSource,
)
from work_assistant.platform.integrations.domain.tools import is_read_tool
from work_assistant.platform.integrations.infrastructure.github_cli import GhTokenAuth
from work_assistant.platform.integrations.infrastructure.oauth import (
    NeedsSignIn,
    stored_provider,
)

log = structlog.get_logger(__name__)

PROXY_PATH = "/mcp-proxy"
#: Request headers passed on to the server (never the caller's Authorization).
_FORWARD = frozenset(
    {
        "accept",
        "content-type",
        "mcp-session-id",
        "mcp-protocol-version",
        "last-event-id",
        "user-agent",
    }
)
#: Response headers passed back.
_BACK = frozenset(
    {"content-type", "mcp-session-id", "mcp-protocol-version", "cache-control", "www-authenticate"}
)


@dataclass
class _Grant:
    run_id: str
    upstreams: dict[str, ProxyUpstream]
    clients: dict[str, httpx2.AsyncClient] = field(default_factory=dict)


class ProxyGrants:
    """Implements ``McpProxyGrants`` and forwards the requests."""

    def __init__(self, base_url: str, gh: GitHubCli | None = None) -> None:
        #: e.g. ``http://127.0.0.1:58765/api/v1/integrations/mcp-proxy``
        self._base_url = base_url.rstrip("/")
        self._gh = gh
        self._by_key: dict[str, _Grant] = {}
        self._key_of_run: dict[str, str] = {}

    def open(self, run_id: str, upstreams: Mapping[str, ProxyUpstream]) -> Mapping[str, str]:
        key = self._key_of_run.get(run_id)
        if key is None:
            key = secrets.token_urlsafe(32)
            self._key_of_run[run_id] = key
            self._by_key[key] = _Grant(run_id, {})
        self._by_key[key].upstreams.update(upstreams)
        return {name: f"{self._base_url}/{key}/{name}" for name in upstreams}

    async def close(self, run_id: str) -> None:
        key = self._key_of_run.pop(run_id, None)
        grant = self._by_key.pop(key, None) if key else None
        if grant is not None:
            for client in grant.clients.values():
                await client.aclose()

    async def aclose(self) -> None:
        for run_id in list(self._key_of_run):
            await self.close(run_id)

    async def forward(self, request: Request, key: str, server: str) -> Response:
        grant = self._by_key.get(key) if key else None
        upstream = grant.upstreams.get(server) if grant else None
        if grant is None or upstream is None:
            return _problem(404, "No such MCP proxy (the run may have ended)")
        body = await request.body()
        if upstream.read_only and request.method == "POST":
            refused = _refuse_writes(body, server, upstream)
            if refused is not None:
                log.info("integrations.proxy_blocked_write", server=server, run=grant.run_id)
                return refused
        try:
            client = await self._client(grant, server, upstream)
            headers = {k: v for k, v in request.headers.items() if k.lower() in _FORWARD}
            # The connection's stored headers and fixed ones (GitHub read-only) win over
            # anything the run sends.
            headers.update(upstream.headers)
            if upstream.token_source is not None:
                headers.update(TOKEN_SOURCE_HEADERS[upstream.token_source])
            url = upstream.url
            if request.url.query:
                url = f"{url}{'&' if '?' in url else '?'}{request.url.query}"
            outgoing = client.build_request(request.method, url, headers=headers, content=body)
            response = await client.send(outgoing, stream=True)
        except Exception as error:
            return _failure(error, server, grant.run_id)
        return StreamingResponse(
            response.aiter_raw(),
            status_code=response.status_code,
            headers={k: v for k, v in response.headers.items() if k.lower() in _BACK},
            background=BackgroundTask(response.aclose),
        )

    async def _client(
        self, grant: _Grant, server: str, upstream: ProxyUpstream
    ) -> httpx2.AsyncClient:
        client = grant.clients.get(server)
        if client is None:
            auth: httpx2.Auth | None = None
            if upstream.oauth:
                auth = await stored_provider(
                    OAuthTarget(upstream.connection_id, upstream.url, upstream.client_id)
                )
                if auth is None:
                    raise NeedsSignIn
            elif upstream.token_source is TokenSource.GH:
                if self._gh is None:
                    raise GitHubNotConnected("the GitHub CLI isn't set up in this app")
                auth = GhTokenAuth(self._gh)
            # One client per server and run: the auth keeps its token between calls.
            client = httpx2.AsyncClient(
                auth=auth, timeout=httpx2.Timeout(30.0, read=None), follow_redirects=False
            )
            grant.clients[server] = client
        return client


#: JSON-RPC error code for a call the app refuses (implementation-defined range).
BLOCKED_CODE = -32001


def _refuse_writes(body: bytes, server: str, upstream: ProxyUpstream) -> JSONResponse | None:
    """M2-D17: a ``tools/call`` of a tool that doesn't read gets a JSON-RPC error instead of
    reaching the server. A batch with one is refused whole."""
    try:
        payload = json.loads(body)
    except ValueError:
        return None  # not JSON-RPC: the server will reject it itself
    messages = payload if isinstance(payload, list) else [payload]
    blocked = [
        m
        for m in messages
        if isinstance(m, dict)
        and m.get("method") == "tools/call"
        and not _reads(m.get("params"), upstream)
    ]
    if not blocked:
        return None

    def error(message: dict[str, Any]) -> dict[str, Any]:
        params = message.get("params")
        tool = params.get("name") if isinstance(params, dict) else None
        text = (
            f"{tool} is blocked: {server} is read-only for agent runs"
            if message in blocked
            else "refused with a blocked tool call in the same batch"
        )
        return {
            "jsonrpc": "2.0",
            "id": message.get("id"),
            "error": {"code": BLOCKED_CODE, "message": text},
        }

    requests = [m for m in messages if isinstance(m, dict) and "id" in m]
    content: Any = [error(m) for m in requests] if isinstance(payload, list) else error(payload)
    return JSONResponse(content, status_code=200)


def _reads(params: object, upstream: ProxyUpstream) -> bool:
    name = params.get("name") if isinstance(params, dict) else None
    if not isinstance(name, str):
        return False
    return name in upstream.read_tools or is_read_tool(name)


def _failure(error: BaseException, server: str, run_id: str) -> JSONResponse:
    leaf: BaseException = error
    while isinstance(leaf, BaseExceptionGroup) and leaf.exceptions:
        leaf = leaf.exceptions[0]
    if isinstance(leaf, GitHubNotConnected):
        return _problem(401, str(leaf))
    if isinstance(leaf, NeedsSignIn):
        log.warning("integrations.proxy_needs_sign_in", server=server, run=run_id)
        return _problem(401, f"{server} needs sign-in in Settings → Integrations")
    log.warning("integrations.proxy_failed", server=server, error=type(leaf).__name__)
    return _problem(502, f"couldn't reach {server}")


def _problem(status: int, detail: str) -> JSONResponse:
    return JSONResponse(
        {"type": "about:blank", "title": detail, "status": status, "detail": detail},
        status_code=status,
        media_type="application/problem+json",
    )


def build_proxy_router(grants: ProxyGrants) -> APIRouter:
    """Mounted under the module's prefix; authenticated by the run key in the path, not by
    the session token (see ``Module.self_authenticated_paths``)."""
    router = APIRouter(include_in_schema=False)

    @router.api_route(PROXY_PATH + "/{key}/{server}", methods=["GET", "POST", "DELETE"])
    async def proxy(request: Request, key: str, server: str) -> Response:
        return await grants.forward(request, key, server)

    return router
