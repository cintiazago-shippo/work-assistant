"""Public facade of the integrations platform: the only file other contexts may import.

``MCP_SERVERS`` gives the MCP servers that are connected now (for the New run form) and
resolves a run's servers with their secrets for the agent runtime (M2-D13).
"""

from collections.abc import Sequence
from typing import Protocol

from work_assistant.platform.integrations.application.use_cases import (
    ResolvedServer,
    ResolvedServers,
    ServerSummary,
)
from work_assistant.platform.integrations.domain.connection import (
    ConnectionChecked,
    ConnectionRemoved,
)
from work_assistant.shared_kernel.application.facades import FacadeKey

__all__ = [
    "MCP_SERVERS",
    "ConnectionChecked",
    "ConnectionRemoved",
    "McpServers",
    "ResolvedServer",
    "ResolvedServers",
    "ServerSummary",
]


class McpServers(Protocol):
    async def connected(self) -> list[ServerSummary]:
        """Enabled servers whose last check connected, by name."""
        ...

    async def resolve(self, names: Sequence[str]) -> ResolvedServers:
        """The usable servers among ``names``, with their secret values; the others are
        listed in ``skipped`` with the reason."""
        ...


MCP_SERVERS = FacadeKey[McpServers]("integrations.mcp_servers")
