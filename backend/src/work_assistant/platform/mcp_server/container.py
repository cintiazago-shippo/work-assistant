"""Dependency container of the app MCP server."""

from importlib.metadata import PackageNotFoundError, version

from dependency_injector import containers, providers

from work_assistant.platform.mcp_server.application.use_cases import (
    ClaudeCodeCommandsHandler,
    McpServerConfig,
    McpServerStatusHandler,
    McpTokens,
)
from work_assistant.platform.mcp_server.infrastructure.keychain import KeychainTokenStore
from work_assistant.platform.mcp_server.infrastructure.server import AppMcpEndpoint

#: Relative to the module's prefix (``/api/v1/mcp_server``).
MCP_PATH = "/mcp"


def _version() -> str:
    try:
        return version("work-assistant")
    except PackageNotFoundError:  # frozen without metadata
        return "0.0.0"


class McpServerContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    config = providers.Singleton(
        McpServerConfig,
        url=providers.Callable(
            lambda port: f"http://127.0.0.1:{port}/api/v1/mcp_server{MCP_PATH}",
            core.config.provided["port"],
        ),
        executable=core.config.provided["executable"],
    )
    store = providers.Singleton(KeychainTokenStore)
    tokens = providers.Singleton(McpTokens, store=store)
    endpoint = providers.Singleton(
        AppMcpEndpoint, registry=core.mcp_tools, tokens=tokens, version=providers.Callable(_version)
    )
    status = providers.Factory(McpServerStatusHandler, config=config, registry=core.mcp_tools)
    commands = providers.Factory(ClaudeCodeCommandsHandler, config=config, tokens=tokens)
