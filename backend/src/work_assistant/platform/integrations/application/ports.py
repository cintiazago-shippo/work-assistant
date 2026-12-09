"""Ports of the integrations platform (specs/04 §6)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from work_assistant.platform.integrations.domain.claude_code import ImportCandidate
from work_assistant.platform.integrations.domain.connection import (
    ConnectionId,
    Endpoint,
    HealthStatus,
    McpConnection,
    McpTool,
    Source,
)
from work_assistant.shared_kernel.application.ports import UnitOfWork


class ConnectionRepository(Protocol):
    async def add(self, connection: McpConnection) -> None:
        """Raises ``InvariantViolation`` when the name is taken."""
        ...

    async def get(self, connection_id: ConnectionId) -> McpConnection:
        """Raises ``NotFound``."""
        ...

    async def by_name(self, name: str) -> McpConnection | None: ...

    async def by_source(self, source: Source) -> McpConnection | None:
        """The connection imported from this file entry, if any."""
        ...

    async def all(self) -> list[McpConnection]:
        """By name."""
        ...

    async def save(self, connection: McpConnection, *, expected_version: int | None = None) -> None:
        """Raises ``ConcurrencyConflict``, or ``InvariantViolation`` when the name is taken."""
        ...

    async def remove(self, connection: McpConnection) -> None: ...


class IntegrationsUnitOfWork(UnitOfWork, Protocol):
    @property
    def connections(self) -> ConnectionRepository: ...


@dataclass(frozen=True, slots=True)
class Secrets:
    """A connection's secret values: env vars (stdio) and headers (remote)."""

    env: Mapping[str, str] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)

    @property
    def empty(self) -> bool:
        return not self.env and not self.headers


class SecretStore(Protocol):
    """The macOS Keychain (SEC-NFR-02). Values never reach Postgres, logs or responses."""

    async def get(self, connection_id: ConnectionId) -> Secrets: ...

    async def put(self, connection_id: ConnectionId, secrets: Secrets) -> None:
        """Replace the connection's secrets; empty ones remove the Keychain item."""
        ...

    async def delete(self, connection_id: ConnectionId) -> None: ...


@dataclass(frozen=True, slots=True)
class ProbeTarget:
    endpoint: Endpoint
    env: Mapping[str, str] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProbeOutcome:
    status: HealthStatus
    tools: Sequence[McpTool] = ()
    error: str | None = None


class McpProbe(Protocol):
    async def check(self, target: ProbeTarget) -> ProbeOutcome:
        """Connect, list the tools, disconnect. Never raises: failures are outcomes."""
        ...


class ClaudeCodeConfig(Protocol):
    async def candidates(self, repo: str | None = None) -> list[ImportCandidate]:
        """Servers in ``~/.claude.json``, plus ``<repo>/.mcp.json`` when a repo is given.
        Raises ``InvalidValue`` when a file can't be read or isn't JSON."""
        ...


class CheckQueue(Protocol):
    async def check_later(self, connection_id: ConnectionId) -> None:
        """Check the connection in the background (job ``integrations.check_connection``)."""
        ...
