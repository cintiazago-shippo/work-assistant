"""HTTP API of the app MCP server: its settings card, and the MCP endpoint itself."""

from fastapi import APIRouter
from pydantic import BaseModel
from starlette.routing import Route
from starlette.types import ASGIApp

from work_assistant.platform.mcp_server.application.use_cases import (
    ClaudeCodeCommands,
    ClaudeCodeCommandsHandler,
    McpServerStatusHandler,
    McpServerView,
)


class AppMcpToolResponse(BaseModel):
    name: str
    title: str
    read_only: bool


class AppMcpServerResponse(BaseModel):
    url: str
    tools: list[AppMcpToolResponse]
    stdio_command: str

    @staticmethod
    def of(view: McpServerView) -> "AppMcpServerResponse":
        return AppMcpServerResponse(
            url=view.url,
            tools=[
                AppMcpToolResponse(name=t.name, title=t.title, read_only=t.read_only)
                for t in view.tools
            ],
            stdio_command=view.stdio_command,
        )


class ClaudeCodeCommandsResponse(BaseModel):
    #: Carries the token: shown only when asked for (copy), never logged.
    http: str
    stdio: str

    @staticmethod
    def of(commands: ClaudeCodeCommands) -> "ClaudeCodeCommandsResponse":
        return ClaudeCodeCommandsResponse(http=commands.http, stdio=commands.stdio)


def build_router(
    *,
    status: McpServerStatusHandler,
    commands: ClaudeCodeCommandsHandler,
    endpoint: ASGIApp,
    mcp_path: str,
) -> APIRouter:
    router = APIRouter()

    @router.get("", response_model=AppMcpServerResponse, operation_id="getMcpServer")
    async def get_status() -> AppMcpServerResponse:
        return AppMcpServerResponse.of(await status())

    # POST: the answer holds the token, so it must not be cached or prefetched.
    @router.post(
        ":claude-code-commands",
        response_model=ClaudeCodeCommandsResponse,
        operation_id="getClaudeCodeCommands",
    )
    async def get_commands() -> ClaudeCodeCommandsResponse:
        return ClaudeCodeCommandsResponse.of(await commands())

    @router.post(
        "/token:regenerate",
        response_model=ClaudeCodeCommandsResponse,
        operation_id="regenerateMcpServerToken",
    )
    async def regenerate() -> ClaudeCodeCommandsResponse:
        return ClaudeCodeCommandsResponse.of(await commands(regenerate=True))

    # The MCP endpoint is a plain ASGI app (the SDK's session manager), not a FastAPI route.
    router.routes.append(
        Route(
            mcp_path, endpoint=endpoint, methods=["GET", "POST", "DELETE"], include_in_schema=False
        )
    )
    return router
