"""An OAuth-protected MCP server for tests, shaped like New Relic's: protected-resource
metadata → an authorization server with dynamic client registration, PKCE (S256), refresh
tokens and scopes ``observability:read``, ``alerts:modify``, ``offline_access``.

S6.2b adds two shapes: incident.io (``api_keys``: a Bearer API key, no sign-in) and Slack
(``client``: a pre-registered client ID and secret, no dynamic registration).

The ``/authorize`` endpoint approves at once and redirects (the "browser" is any HTTP
client that follows the redirect). Runs in a thread with uvicorn on a free port.
"""

import base64
import hashlib
import json
import secrets
import socket
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route

SCOPES = ["observability:read", "alerts:modify", "offline_access"]


@dataclass
class FakeOAuthState:
    base_url: str = ""
    #: Seconds an access token lives.
    token_lifetime: int = 3600
    clients: dict[str, dict[str, Any]] = field(default_factory=dict)
    codes: dict[str, dict[str, Any]] = field(default_factory=dict)
    access_tokens: dict[str, float] = field(default_factory=dict)  # token → expires at
    refresh_tokens: set[str] = field(default_factory=set)
    #: Scopes asked for at /authorize, in order.
    requested_scopes: list[str | None] = field(default_factory=list)
    registrations: int = 0
    refreshes: int = 0
    #: Authorization headers seen on /mcp.
    mcp_tokens: list[str] = field(default_factory=list)
    #: incident.io-like: Bearer keys accepted on /mcp without a sign-in.
    api_keys: set[str] = field(default_factory=set)
    #: Slack-like: the one pre-registered client (id, secret); no /register.
    client: tuple[str, str] | None = None
    #: Tools called, in order.
    calls: list[str] = field(default_factory=list)

    def revoke_all(self) -> None:
        self.access_tokens.clear()
        self.refresh_tokens.clear()


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def new_relic_tools() -> MCPServer:
    mcp = MCPServer("fake-newrelic")

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def run_nrql_query(query: str) -> str:
        """Run an NRQL query."""
        return f"42 rows for {query}"

    @mcp.tool()
    def create_alert(name: str) -> str:
        """Create an alert."""
        return f"created {name}"

    return mcp


#: The entity in the e2e's New Relic link (account 1234567, APM application 987654).
ENTITY_GUID = base64.b64encode(b"1234567|APM|APPLICATION|987654").decode().rstrip("=")


def new_relic_incident_tools(_state: FakeOAuthState | None = None) -> MCPServer:
    """The read-only tools Incidents calls (S6.2), named like New Relic's, with camelCase
    arguments so the app's argument renaming is exercised; plus one write tool it must skip."""
    mcp = MCPServer("fake-newrelic")
    ro = ToolAnnotations(readOnlyHint=True)

    def known(guid: str) -> None:
        if guid != ENTITY_GUID:
            raise ValueError(f"no entity {guid}")

    @mcp.tool(annotations=ro)
    def get_entity(entityGuid: str) -> str:  # noqa: N803
        """An entity."""
        known(entityGuid)
        return json.dumps(
            {"entities": [{"name": "label-service", "entityType": "APPLICATION",
                           "accountId": 1234567, "reporting": True}]}
        )  # fmt: skip

    @mcp.tool(annotations=ro)
    def execute_nrql_query(nrql: str, accountId: int) -> str:  # noqa: N803
        """Run NRQL."""
        now = int(time.time()) // 1800 * 1800
        rates = [0.2] * 40 + [0.4, 1.8, 3.1, 2.9, 2.6, 2.4, 2.2, 2.1]
        start = now - 1800 * len(rates)
        rows = [
            {"beginTimeSeconds": start + i * 1800, "endTimeSeconds": start + (i + 1) * 1800,
             "Error rate": rate}
            for i, rate in enumerate(rates)
        ]  # fmt: skip
        return json.dumps({"results": rows})

    @mcp.tool(annotations=ro)
    def list_entity_error_groups(entityGuid: str) -> str:  # noqa: N803
        """Error groups."""
        known(entityGuid)
        return json.dumps(
            {"errorGroups": [{"name": "TimeoutError: rating timed out", "count": 1284},
                             {"name": "KeyError: 'rate_id'", "count": 37}]}
        )  # fmt: skip

    @mcp.tool(annotations=ro)
    def search_errors(entityGuid: str, limit: int = 10) -> str:  # noqa: N803
        """Errors with stack traces."""
        known(entityGuid)
        return json.dumps(
            {"results": [{"error.message": "rating timed out after 4000 ms",
                          "error.stack": "at purchase_label (labels/purchase.py:212)"}]}
        )  # fmt: skip

    @mcp.tool(annotations=ro)
    def list_change_events(entityGuid: str) -> str:  # noqa: N803
        """Deployments."""
        known(entityGuid)
        at = (int(time.time()) - 3 * 3600) * 1000
        return json.dumps(
            {"events": [{"timestamp": at, "description": "#402 Simplify purchase retries",
                         "commit": "a1c9e07", "user": "ana"}]}
        )  # fmt: skip

    @mcp.tool()
    def create_alert(name: str) -> str:
        """Create an alert (a write: Incidents never calls it)."""
        return f"created {name}"

    return mcp


def build_app(state: FakeOAuthState, mcp: MCPServer | None = None) -> Any:
    mcp = mcp or new_relic_tools()
    app = mcp.streamable_http_app(host="127.0.0.1", stateless_http=False)

    async def protected_resource(request: Request) -> Response:
        return JSONResponse(
            {
                "resource": f"{state.base_url}/mcp",
                "authorization_servers": [state.base_url],
                "scopes_supported": SCOPES,
                "bearer_methods_supported": ["header"],
            }
        )

    async def authorization_server(request: Request) -> Response:
        metadata: dict[str, Any] = {
            "issuer": state.base_url,
            "authorization_endpoint": f"{state.base_url}/authorize",
            "token_endpoint": f"{state.base_url}/token",
            "registration_endpoint": f"{state.base_url}/register",
            "scopes_supported": SCOPES,
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"],
        }
        if state.client is not None:  # Slack-like: no dynamic registration, a secret
            del metadata["registration_endpoint"]
            metadata["token_endpoint_auth_methods_supported"] = ["client_secret_post"]
        return JSONResponse(metadata)

    async def register(request: Request) -> Response:
        if state.client is not None:
            return JSONResponse({"error": "registration_not_supported"}, status_code=404)
        body = await request.json()
        client_id = f"client-{secrets.token_hex(4)}"
        state.clients[client_id] = body
        state.registrations += 1
        return JSONResponse({**body, "client_id": client_id}, status_code=201)

    async def authorize(request: Request) -> Response:
        q = request.query_params
        client = state.clients.get(q.get("client_id", ""))
        loopback = str(q.get("redirect_uri", "")).startswith("http://127.0.0.1:")
        if state.client is not None and q.get("client_id") == state.client[0] and loopback:
            client = {"redirect_uris": [q.get("redirect_uri")]}  # registered in "the app"
        if client is None or q.get("redirect_uri") not in client.get("redirect_uris", []):
            return JSONResponse({"error": "invalid_client"}, status_code=400)
        if q.get("code_challenge_method") != "S256" or not q.get("code_challenge"):
            return JSONResponse({"error": "invalid_request"}, status_code=400)
        state.requested_scopes.append(q.get("scope"))
        code = secrets.token_hex(8)
        state.codes[code] = {
            "client_id": q["client_id"],
            "challenge": q["code_challenge"],
            "redirect_uri": q["redirect_uri"],
            "scope": q.get("scope"),
        }
        params = urlencode({"code": code, "state": q.get("state", "")})
        return RedirectResponse(f"{q['redirect_uri']}?{params}", status_code=302)

    def _tokens(scope: str | None) -> dict[str, Any]:
        access = secrets.token_hex(12)
        refresh = secrets.token_hex(12)
        state.access_tokens[access] = time.time() + state.token_lifetime
        state.refresh_tokens.add(refresh)
        return {
            "access_token": access,
            "token_type": "Bearer",
            "expires_in": state.token_lifetime,
            "refresh_token": refresh,
            "scope": scope,
        }

    async def token(request: Request) -> Response:
        form = await request.form()
        grant = form.get("grant_type")
        if (
            state.client is not None
            and (
                form.get("client_id"),
                form.get("client_secret"),
            )
            != state.client
        ):
            return JSONResponse({"error": "invalid_client"}, status_code=401)
        if grant == "authorization_code":
            issued = state.codes.pop(str(form.get("code")), None)
            if issued is None or _challenge(str(form.get("code_verifier"))) != issued["challenge"]:
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            return JSONResponse(_tokens(issued["scope"]))
        if grant == "refresh_token":
            refresh = str(form.get("refresh_token"))
            if refresh not in state.refresh_tokens:
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            state.refresh_tokens.discard(refresh)
            state.refreshes += 1
            return JSONResponse(_tokens(None))
        return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)

    class RequireToken(BaseHTTPMiddleware):
        async def dispatch(self, request: Request, call_next: Any) -> Response:
            if not request.url.path.startswith("/mcp"):
                return await call_next(request)  # type: ignore[no-any-return]
            header = request.headers.get("authorization", "")
            access = header.removeprefix("Bearer ")
            state.mcp_tokens.append(access)
            if access in state.api_keys:
                return await call_next(request)  # type: ignore[no-any-return]
            if state.api_keys:  # incident.io-like: a key or nothing
                return Response(status_code=401)
            if state.access_tokens.get(access, 0) < time.time():
                metadata = f"{state.base_url}/.well-known/oauth-protected-resource/mcp"
                return Response(
                    status_code=401,
                    headers={"WWW-Authenticate": f'Bearer resource_metadata="{metadata}"'},
                )
            return await call_next(request)  # type: ignore[no-any-return]

    app.router.routes.extend(
        [
            Route("/.well-known/oauth-protected-resource/mcp", protected_resource),
            Route("/.well-known/oauth-protected-resource", protected_resource),
            Route("/.well-known/oauth-authorization-server", authorization_server),
            Route("/register", register, methods=["POST"]),
            Route("/authorize", authorize),
            Route("/token", token, methods=["POST"]),
        ]
    )
    app.add_middleware(RequireToken)
    return app


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


#: The e2e's incident.io key and Slack app (S6.2b).
INCIDENT_IO_KEY = "inc_test_key_1"
SLACK_CLIENT = ("1234.5678", "slack-test-secret")
SLACK_THREAD = (
    "Channel: #inc-labels (C0CQ96HUQ76)\n\n=== THREAD PARENT MESSAGE ===\n"
    "From: Cayk <cayk@example.com> (U08JB4ZNN1G)\nTime: 2026-12-21 10:41:05 -03\n"
    "Message TS: 1797626665.616719\n"
    "> Label purchase is timing out for UPS since 10:35\n"
    "> <@U02T6SXBQJ1|Ana> can you look?\n\n=== REPLIES ===\n"
    "From: Ana (U02T6SXBQJ1)\nTime: 2026-12-21 10:44:12 -03\nMessage TS: 1797626852.1\n"
    "> looks like #402, rolling back\n"
)


def incident_io_tools(state: FakeOAuthState) -> MCPServer:
    """incident.io's three read tools (names and arguments as checked on 2026-12-22), plus a
    write tool Incidents must never call."""
    mcp = MCPServer("fake-incident-io")

    @mcp.tool()
    def incident_show(id: str, include: list[str] | None = None) -> str:  # noqa: A002
        """An incident."""
        state.calls.append("incident_show")
        if id not in ("221", "INC-221"):
            raise ValueError(f"no incident {id}")
        incident: dict[str, Any] = {
            "reference": "INC-221",
            "name": "Label purchase slow for UPS",
            "status": {"name": "Investigating"},
            "severity": {"name": "SEV 2"},
            "roles": [{"role": {"name": "Incident Lead"}, "assignee": {"name": "Ana Souza"}}],
            "summary": 'p95 above 4 s since 10:35. <user name="Ana Souza" user_id="01A" /> leads.',
            "reported_at": "2026-12-21T13:40:00Z",
        }
        if include and "investigation" in include:
            incident["investigation"] = {
                "summary": "Likely the 10:30 deploy of label-service (#402).",
                "findings": [{"title": "Errors start 4 minutes after the deploy"}],
            }
        return json.dumps({"incident": incident})

    @mcp.tool()
    def incident_update_list(incident_id: str, page_size: int = 10, after: str = "") -> str:
        """Status updates."""
        state.calls.append("incident_update_list")
        return json.dumps(
            {"updates": [
                {"created_at": "2026-12-21T14:10:00Z", "updater": {"name": "Ana Souza"},
                 "new_status": {"name": "Monitoring"}, "message": "Rolled back #402."},
                {"created_at": "2026-12-21T13:45:00Z", "message": "Looking into it."},
            ], "has_more": False}
        )  # fmt: skip

    @mcp.tool()
    def incident_timeline_list(incident_id: str, page_size: int = 25, after: str = "") -> str:
        """The timeline."""
        state.calls.append("incident_timeline_list")
        return json.dumps(
            {"timeline_items": [
                {"occurred_at": "2026-12-21T13:40:00Z", "title": "Incident reported"},
                {"occurred_at": "2026-12-21T14:10:00Z", "title": "Rolled back #402"},
            ]}
        )  # fmt: skip

    @mcp.tool()
    def incident_update(incident_id: str, message: str) -> str:
        """Post a status update (a write: Incidents never calls it)."""
        state.calls.append("incident_update")
        return "posted"

    return mcp


def slack_tools(state: FakeOAuthState) -> MCPServer:
    """Slack's ``slack_read_thread`` (text answer, as checked on 2026-12-22) and a write."""
    mcp = MCPServer("fake-slack")

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def slack_read_thread(channel_id: str, message_ts: str, limit: int = 100) -> str:
        """Reads a thread. Read-only."""
        state.calls.append("slack_read_thread")
        if (channel_id, message_ts) != ("C0CQ96HUQ76", "1797626665.616719"):
            raise ValueError("thread_not_found")
        return json.dumps(
            {"messages": SLACK_THREAD, "pagination_info": "There are no more messages."}
        )

    @mcp.tool()
    def slack_send_message(channel_id: str, message: str) -> str:
        """Send a message (a write: Incidents never calls it)."""
        state.calls.append("slack_send_message")
        return "sent"

    return mcp


@contextmanager
def running_fake_oauth_mcp(
    tools: Callable[[FakeOAuthState], MCPServer] | None = None,
    *,
    api_keys: set[str] | None = None,
    client: tuple[str, str] | None = None,
) -> Iterator[FakeOAuthState]:
    """Start the server; ``state.base_url`` is its address (the MCP endpoint is ``/mcp``).
    ``tools`` builds the MCP server behind the sign-in (default: New Relic-like);
    ``api_keys`` makes it incident.io-like, ``client`` Slack-like."""
    state = FakeOAuthState(api_keys=set(api_keys or ()), client=client)
    port = free_port()
    state.base_url = f"http://127.0.0.1:{port}"
    server = uvicorn.Server(
        uvicorn.Config(
            build_app(state, tools(state) if tools else None),
            host="127.0.0.1",
            port=port,
            log_level="warning",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started:
        if time.time() > deadline:
            raise RuntimeError("the fake OAuth MCP server didn't start")
        time.sleep(0.02)
    try:
        yield state
    finally:
        server.should_exit = True
        thread.join(timeout=5)


if __name__ == "__main__":  # for the desktop e2e: prints its address, serves until killed
    import contextlib
    import sys

    kind: dict[str, Any] = {}
    if "--incidents" in sys.argv:
        kind = {"tools": new_relic_incident_tools}
    elif "--incidentio" in sys.argv:
        kind = {"tools": incident_io_tools, "api_keys": {INCIDENT_IO_KEY}}
    elif "--slack" in sys.argv:
        kind = {"tools": slack_tools, "client": SLACK_CLIENT}
    with running_fake_oauth_mcp(**kind) as running, contextlib.suppress(KeyboardInterrupt):
        print(running.base_url, flush=True)
        sys.stdin.read()  # until the parent closes our stdin (or kills us)
