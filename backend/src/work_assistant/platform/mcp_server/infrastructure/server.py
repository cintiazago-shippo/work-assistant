"""Serves every registered ``McpTool`` over streamable HTTP (MCP SDK, low-level server).

Stateless with JSON responses: each request stands alone, so the stdio bridge can forward
messages one by one and nothing is kept between calls. Requests must carry the app MCP
token (``Authorization: Bearer …``); the session token doesn't apply here.
"""

import asyncio
import contextlib
import json
from typing import Any

import structlog
from mcp import types
from mcp.server.lowlevel.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, ValidationError
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from work_assistant.platform.mcp_server.application.use_cases import McpTokens
from work_assistant.shared_kernel.application.mcp_tools import McpTool, McpToolRegistry
from work_assistant.shared_kernel.domain.errors import DomainError

log = structlog.get_logger(__name__)

SERVER_TITLE = "Work Assistant"
INSTRUCTIONS = (
    "Work Assistant is the user's desktop work app: today's todos, goals and a work "
    "activity log. Use it when the user asks to add, list or complete todos, check goals, "
    "or log something they did."
)


def _error(message: str) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=message)], is_error=True
    )


def _validation_message(tool: McpTool, error: ValidationError) -> str:
    problems = "; ".join(
        f"{'.'.join(str(p) for p in e['loc']) or 'input'}: {e['msg']}" for e in error.errors()
    )
    return f"invalid arguments for {tool.name}: {problems}"


def _structured(result: BaseModel | Any) -> dict[str, Any]:
    if isinstance(result, BaseModel):
        data: dict[str, Any] = result.model_dump(mode="json")
        return data
    return dict(result)


async def call_tool(tool: McpTool, arguments: dict[str, Any] | None) -> types.CallToolResult:
    """Validate, run and describe one call. Expected errors come back as tool errors."""
    try:
        params = tool.input_model.model_validate(arguments or {})
    except ValidationError as error:
        return _error(_validation_message(tool, error))
    try:
        result = await tool.handler(params)
    except DomainError as error:
        return _error(error.message)
    except Exception:  # never leak internals to the client
        log.exception("mcp_server.tool_failed", tool=tool.name)
        return _error(f"{tool.name} failed unexpectedly; see the Work Assistant log")
    data = _structured(result)
    log.info("mcp_server.tool_called", tool=tool.name)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(data, ensure_ascii=False))],
        structured_content=data,
    )


def build_server(registry: McpToolRegistry, version: str) -> Server[Any]:
    async def list_tools(
        _ctx: Any, _params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name=tool.name,
                    title=tool.title,
                    description=tool.description,
                    input_schema=tool.input_model.model_json_schema(),
                    annotations=types.ToolAnnotations(
                        title=tool.title,
                        read_only_hint=tool.read_only,
                        destructive_hint=False,
                        open_world_hint=False,
                    ),
                )
                for tool in registry.all()
            ]
        )

    async def call(_ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        tool = registry.get(params.name)
        if tool is None:
            return _error(f"unknown tool {params.name!r}")
        return await call_tool(tool, params.arguments)

    return Server(
        "work-assistant",
        version=version,
        title=SERVER_TITLE,
        instructions=INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call,
    )


class AppMcpEndpoint:
    """ASGI app: checks the token, then hands the request to the MCP session manager.

    ``run()`` must be entered for the app's lifetime (``on_startup``/``on_shutdown``)."""

    def __init__(self, registry: McpToolRegistry, tokens: McpTokens, version: str) -> None:
        self._tokens = tokens
        self._manager = StreamableHTTPSessionManager(
            app=build_server(registry, version),
            json_response=True,
            stateless=True,
            security_settings=TransportSecuritySettings(
                enable_dns_rebinding_protection=True,
                allowed_hosts=["127.0.0.1:*", "localhost:*", "[::1]:*"],
                allowed_origins=["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"],
            ),
        )
        #: The manager's task group must be entered and left by the same task, and startup
        #: and shutdown may run in different tasks: a dedicated task holds it.
        self._task: asyncio.Task[None] | None = None
        self._ready = asyncio.Event()
        self._stop = asyncio.Event()

    @property
    def _running(self) -> bool:
        return self._ready.is_set() and not self._stop.is_set()

    async def start(self) -> None:
        if self._task is None:
            self._ready, self._stop = asyncio.Event(), asyncio.Event()
            self._task = asyncio.create_task(self._hold(), name="app-mcp-server")
            ready = asyncio.create_task(self._ready.wait())
            await asyncio.wait({ready, self._task}, return_when=asyncio.FIRST_COMPLETED)
            ready.cancel()
            if self._task.done():
                self._task.result()  # failed to start: raise why

    async def _hold(self) -> None:
        async with self._manager.run():
            self._ready.set()
            await self._stop.wait()

    async def stop(self) -> None:
        if self._task is not None:
            task, self._task = self._task, None
            self._stop.set()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        if not await self._tokens.verify(_bearer(scope)):
            response = JSONResponse(
                {"error": "invalid_token", "error_description": "missing or wrong token"},
                status_code=401,
                headers={"WWW-Authenticate": 'Bearer realm="work-assistant"'},
            )
            await response(scope, receive, send)
            return
        if not self._running:
            await JSONResponse({"error": "not ready"}, status_code=503)(scope, receive, send)
            return
        await self._manager.handle_request(scope, receive, send)


def _bearer(scope: Scope) -> str | None:
    for name, value in scope.get("headers", []):
        if name == b"authorization":
            scheme, _, token = value.decode("latin-1").partition(" ")
            return token.strip() if scheme.lower() == "bearer" else None
    return None
