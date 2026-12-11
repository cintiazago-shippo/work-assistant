"""The run's MCP servers from the integrations platform (its ``MCP_SERVERS`` facade)."""

from collections.abc import Sequence

from work_assistant.platform.agents.application.ports import McpServerSpec, RunMcpServers
from work_assistant.platform.integrations.api import MCP_SERVERS
from work_assistant.shared_kernel.application.facades import FacadeNotAvailable, FacadeRegistry


class IntegrationsMcpServers:
    """Implements ``McpServerResolver``; the facade is resolved when a run starts."""

    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades

    async def resolve(self, names: Sequence[str], run_id: str) -> RunMcpServers:
        try:
            servers = self._facades.get(MCP_SERVERS)
        except FacadeNotAvailable:
            return RunMcpServers(skipped=tuple((n, "integrations are off") for n in names))
        resolved = await servers.resolve(names, run_id)
        return RunMcpServers(
            servers=tuple(
                McpServerSpec(
                    name=s.name,
                    transport=s.transport,
                    command=s.command,
                    args=s.args,
                    cwd=s.cwd,
                    url=s.url,
                    env=s.env,
                    headers=s.headers,
                )
                for s in resolved.servers
            ),
            read_only_tools=resolved.read_only_tools,
            skipped=resolved.skipped,
            blocked_tools=resolved.blocked_tools,
        )

    async def release(self, run_id: str) -> None:
        try:
            servers = self._facades.get(MCP_SERVERS)
        except FacadeNotAvailable:
            return
        await servers.release(run_id)
