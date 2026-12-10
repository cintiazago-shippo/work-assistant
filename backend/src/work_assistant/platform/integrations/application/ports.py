"""Ports of the integrations platform (specs/04 §6)."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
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
class OAuthTarget:
    """A server that signs in with OAuth (M2-D11): its tokens are in the Keychain."""

    connection_id: ConnectionId
    url: str
    #: A pre-registered client id; otherwise the app registers itself.
    client_id: str | None = None


@dataclass(frozen=True, slots=True)
class ProbeTarget:
    endpoint: Endpoint
    env: Mapping[str, str] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)
    #: Use the stored OAuth tokens (refreshing them); never opens a browser.
    oauth: OAuthTarget | None = None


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


class OAuthSignIn(Protocol):
    """Browser sign-in (M2-D11): discovery, client registration, PKCE, loopback redirect."""

    async def start(
        self,
        target: OAuthTarget,
        *,
        on_success: Callable[[str | None], Awaitable[None]],
        on_failure: Callable[[str], Awaitable[None]],
    ) -> str | None:
        """Start signing in and return the URL to open in the browser — or ``None`` when the
        server needs no sign-in. The flow goes on in the background; ``on_success(scopes)`` or
        ``on_failure(reason)`` is called when it ends (callback, cancel, 5-minute timeout).
        Raises ``InvalidValue`` when it can't even start (server unreachable…)."""
        ...

    async def cancel(self, connection_id: ConnectionId) -> bool:
        """Stop a sign-in in progress; ``False`` when there was none."""
        ...


class OAuthTokens(Protocol):
    async def forget(self, connection_id: ConnectionId) -> None:
        """Sign out: delete the tokens, keep the client registration."""
        ...

    async def delete(self, connection_id: ConnectionId) -> None:
        """Delete everything stored for the connection's sign-in."""
        ...


@dataclass(frozen=True, slots=True)
class ProxyUpstream:
    connection_id: ConnectionId
    url: str
    client_id: str | None = None


class McpProxyGrants(Protocol):
    """Runs reach OAuth servers through the backend (M2-D15)."""

    def open(self, run_id: str, upstreams: Mapping[str, ProxyUpstream]) -> Mapping[str, str]:
        """Let ``run_id`` use these servers; returns the proxy URL for each server name."""
        ...

    async def close(self, run_id: str) -> None:
        """The run ended: its URLs stop working."""
        ...
