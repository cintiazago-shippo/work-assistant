"""Use cases of the app MCP server: its token and how to add it to Claude Code (M2-D18)."""

import asyncio
import shlex
from collections.abc import Sequence
from dataclasses import dataclass

from work_assistant.platform.mcp_server.application.ports import TokenStore
from work_assistant.platform.mcp_server.domain.token import matches, new_token
from work_assistant.shared_kernel.application.mcp_tools import McpToolRegistry

#: The name Claude Code shows for this server.
SERVER_NAME = "work-assistant"


@dataclass(frozen=True, slots=True)
class McpServerConfig:
    #: ``http://127.0.0.1:<port>/api/v1/mcp_server/mcp``
    url: str
    #: The backend executable that also runs the stdio bridge (``<it> mcp``).
    executable: str


class McpTokens:
    """Created on first use, kept in the store, cached in memory so each request doesn't
    read the Keychain. ``regenerate`` revokes the old token at once."""

    def __init__(self, store: TokenStore) -> None:
        self._store = store
        self._token: str | None = None
        self._lock = asyncio.Lock()

    async def current(self) -> str:
        async with self._lock:
            if self._token is None:
                self._token = await self._store.get()
            if self._token is None:
                token = new_token()
                await self._store.put(token)
                self._token = token
            return self._token

    async def regenerate(self) -> str:
        async with self._lock:
            token = new_token()
            await self._store.put(token)
            self._token = token
            return token

    async def verify(self, provided: str | None) -> bool:
        if not provided:
            return False
        async with self._lock:
            if self._token is None:
                self._token = await self._store.get()
            return matches(provided, self._token)


@dataclass(frozen=True)
class ToolSummary:
    name: str
    title: str
    read_only: bool


@dataclass(frozen=True)
class McpServerView:
    url: str
    tools: Sequence[ToolSummary]
    #: Safe to show: no token in it.
    stdio_command: str


@dataclass(frozen=True)
class ClaudeCodeCommands:
    http: str
    stdio: str


def _stdio_command(config: McpServerConfig) -> str:
    return f"claude mcp add --scope user {SERVER_NAME} -- {shlex.quote(config.executable)} mcp"


class McpServerStatusHandler:
    def __init__(self, config: McpServerConfig, registry: McpToolRegistry) -> None:
        self._config = config
        self._registry = registry

    async def __call__(self) -> McpServerView:
        return McpServerView(
            url=self._config.url,
            tools=[ToolSummary(t.name, t.title, t.read_only) for t in self._registry.all()],
            stdio_command=_stdio_command(self._config),
        )


class ClaudeCodeCommandsHandler:
    """The commands to add this server to Claude Code; the HTTP one carries the token."""

    def __init__(self, config: McpServerConfig, tokens: McpTokens) -> None:
        self._config = config
        self._tokens = tokens

    async def __call__(self, *, regenerate: bool = False) -> ClaudeCodeCommands:
        token = await (self._tokens.regenerate() if regenerate else self._tokens.current())
        http = (
            f"claude mcp add --scope user --transport http {SERVER_NAME} {self._config.url}"
            f' --header "Authorization: Bearer {token}"'
        )
        return ClaudeCodeCommands(http=http, stdio=_stdio_command(self._config))
