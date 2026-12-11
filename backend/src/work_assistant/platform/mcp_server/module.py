"""The app's own MCP server (platform context, specs/04-agents-and-mcp.md §7, M2-D18):
serves every module's ``mcp_tools()`` to Claude Code and other agents, over streamable
HTTP with a stable token, and over stdio through ``work-assistant-server mcp``."""

from collections.abc import Sequence

from fastapi import APIRouter

from work_assistant.platform.mcp_server.container import MCP_PATH, McpServerContainer
from work_assistant.platform.mcp_server.interface.router import build_router
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.module import Module


class McpServerModule(Module[McpServerContainer]):
    name = "mcp_server"
    self_authenticated_paths = (MCP_PATH,)  # the app MCP token (M2-D18)

    def create_container(self, core: CoreContainer) -> McpServerContainer:
        return McpServerContainer(core=core)

    def routers(self, container: McpServerContainer) -> Sequence[APIRouter]:
        return [
            build_router(
                status=container.status(),
                commands=container.commands(),
                endpoint=container.endpoint(),
                mcp_path=MCP_PATH,
            )
        ]

    async def on_startup(self, container: McpServerContainer) -> None:
        await container.endpoint().start()

    async def on_shutdown(self, container: McpServerContainer) -> None:
        await container.endpoint().stop()


MODULE = McpServerModule()
