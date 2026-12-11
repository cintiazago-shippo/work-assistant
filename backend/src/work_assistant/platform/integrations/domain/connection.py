"""MCP connections (specs/04 §6): the MCP servers the app and its agents can use.

A connection holds where the server is and the *names* of its secrets; the values live in
the Keychain (SEC-NFR-02, M2-D12). Its last health check says whether it works and which
tools it offers.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import ClassVar
from urllib.parse import urlsplit

from work_assistant.platform.integrations.domain.tools import is_read_tool
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId

NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
#: Env var and header names (what the Keychain blob is keyed by).
SECRET_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,99}$")
MAX_ARGS = 50
MAX_ARG = 1000
MAX_ERROR = 500
CREDENTIAL_OUTSIDE_KEYCHAIN = (
    "a key or token is in the command, arguments or URL: put it in an environment "
    "variable or a header, which are kept in the Keychain"
)
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
#: Values that look like credentials: they belong in env vars or headers (the Keychain),
#: not in arguments or URLs, which are stored in Postgres.
_CREDENTIAL = re.compile(
    r"(?:\b(?:NRAK|NRAA|NRII)-|\bsk-[A-Za-z0-9_-]{8,}|\bgh[pousr]_[A-Za-z0-9]{8,}|\bgithub_pat_"
    r"|\bxox[abposr]-|\bglpat-|\bAKIA[0-9A-Z]{12,}|\bBearer\s+\S"
    r"|(?:api[-_]?key|token|secret|password|passwd)\s*[:=]\s*\S)",
    re.IGNORECASE,
)


def looks_like_credential(text: str) -> bool:
    return bool(_CREDENTIAL.search(text))


class ConnectionId(EntityId):
    prefix = "mcp_connection"


class Transport(StrEnum):
    STDIO = "stdio"
    HTTP = "http"  # streamable HTTP
    SSE = "sse"

    @property
    def remote(self) -> bool:
        return self is not Transport.STDIO


class HealthStatus(StrEnum):
    UNKNOWN = "unknown"
    CONNECTED = "connected"
    FAILED = "failed"
    NEEDS_SIGN_IN = "needs_sign_in"


class TokenSource(StrEnum):
    """Where a remote server's ``Authorization: Bearer`` token comes from, when it isn't a
    stored header or an OAuth sign-in."""

    #: ``gh auth token`` (M2-D2): GitHub's MCP server, always read-only (M2-D16).
    GH = "gh"


#: Headers a token source always adds: GitHub's MCP server stays read-only (M2-D16).
TOKEN_SOURCE_HEADERS: dict[TokenSource, dict[str, str]] = {
    TokenSource.GH: {"X-MCP-Readonly": "true"},
}


class SourceKind(StrEnum):
    MANUAL = "manual"
    CLAUDE_CODE_USER = "claude_code_user"  # ~/.claude.json → mcpServers
    CLAUDE_CODE_LOCAL = "claude_code_local"  # ~/.claude.json → projects[<path>].mcpServers
    MCP_JSON = "mcp_json"  # <repo>/.mcp.json


@dataclass(frozen=True, slots=True)
class Source:
    """Where the connection came from; an import of the same source updates it."""

    kind: SourceKind = SourceKind.MANUAL
    #: The project or repository folder, for local and ``.mcp.json`` servers.
    path: str | None = None
    #: The server's name in that file.
    name: str | None = None

    @property
    def imported(self) -> bool:
        return self.kind is not SourceKind.MANUAL


@dataclass(frozen=True, slots=True)
class Endpoint:
    """How to reach the server."""

    transport: Transport
    command: str | None = None
    args: tuple[str, ...] = ()
    cwd: str | None = None
    url: str | None = None

    def __post_init__(self) -> None:
        if self.transport is Transport.STDIO:
            if not self.command or not self.command.strip():
                raise InvalidValue("a local (stdio) server needs a command")
            if self.url:
                raise InvalidValue("a local (stdio) server has a command, not a URL")
            if len(self.args) > MAX_ARGS or any(len(a) > MAX_ARG for a in self.args):
                raise InvalidValue(f"at most {MAX_ARGS} arguments of {MAX_ARG} characters")
            if any(looks_like_credential(a) for a in (self.command, *self.args)):
                raise InvalidValue(CREDENTIAL_OUTSIDE_KEYCHAIN)
        else:
            if self.command or self.args:
                raise InvalidValue("a remote server has a URL, not a command")
            _check_url(self.url)
            if looks_like_credential(self.url or ""):
                raise InvalidValue(CREDENTIAL_OUTSIDE_KEYCHAIN)


def _check_url(url: str | None) -> None:
    if not url:
        raise InvalidValue("a remote server needs a URL")
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme == "https" and host:
        return
    if parts.scheme == "http" and host in LOCAL_HOSTS:
        return
    raise InvalidValue("the URL must use https (http only for 127.0.0.1 or localhost)")


@dataclass(frozen=True, slots=True)
class McpTool:
    name: str
    description: str = ""
    #: The server says the tool only reads (MCP ``readOnlyHint``).
    read_only: bool = False


@dataclass(frozen=True, slots=True)
class Health:
    status: HealthStatus = HealthStatus.UNKNOWN
    checked_at: datetime | None = None
    tools: tuple[McpTool, ...] = ()
    error: str | None = None


@dataclass(frozen=True, slots=True)
class OAuthSettings:
    """Sign-in for remote servers that ask for it (M2-D11, S2.5)."""

    enabled: bool = False
    #: A pre-registered client id (otherwise dynamic client registration is used).
    client_id: str | None = None
    #: The scopes granted at the last sign-in (M2-D14), for display.
    scopes: str | None = None


@dataclass(frozen=True, kw_only=True)
class ConnectionAdded(DomainEvent):
    event_type: ClassVar[str] = "Integrations.ConnectionAdded"
    name: str


@dataclass(frozen=True, kw_only=True)
class ConnectionUpdated(DomainEvent):
    event_type: ClassVar[str] = "Integrations.ConnectionUpdated"
    name: str


@dataclass(frozen=True, kw_only=True)
class ConnectionRemoved(DomainEvent):
    event_type: ClassVar[str] = "Integrations.ConnectionRemoved"
    name: str


@dataclass(frozen=True, kw_only=True)
class SignedIn(DomainEvent):
    event_type: ClassVar[str] = "Integrations.SignedIn"
    name: str
    scopes: str | None


@dataclass(frozen=True, kw_only=True)
class SignedOut(DomainEvent):
    event_type: ClassVar[str] = "Integrations.SignedOut"
    name: str


@dataclass(frozen=True, kw_only=True)
class ConnectionChecked(DomainEvent):
    event_type: ClassVar[str] = "Integrations.ConnectionChecked"
    name: str
    status: str
    tool_count: int


EVENT_TYPES: tuple[type[DomainEvent], ...] = (
    ConnectionAdded,
    ConnectionUpdated,
    ConnectionRemoved,
    ConnectionChecked,
    SignedIn,
    SignedOut,
)


def check_name(name: str) -> str:
    if not NAME.match(name):
        raise InvalidValue(
            "name: 1-40 lowercase letters, digits, '-' or '_', starting with a letter or digit"
        )
    return name


def check_secret_names(names: Sequence[str], what: str) -> tuple[str, ...]:
    for name in names:
        if not SECRET_NAME.match(name):
            raise InvalidValue(f"{name!r} is not a valid {what} name")
    if len({n.lower() for n in names}) != len(names):
        raise InvalidValue(f"{what} names must be unique")
    return tuple(sorted(names))


@dataclass(frozen=True, slots=True)
class ConnectionSpec:
    """Everything that defines a connection except its id, state and secret values."""

    name: str
    endpoint: Endpoint
    #: stdio: env vars whose values are in the Keychain.
    env_names: tuple[str, ...] = ()
    #: remote: headers whose values are in the Keychain.
    header_names: tuple[str, ...] = ()
    oauth: OAuthSettings = field(default_factory=OAuthSettings)
    token_source: TokenSource | None = None
    #: Runs may use only tools that read (M2-D17); enforced by the policy and the proxy.
    read_only: bool = False

    def __post_init__(self) -> None:
        check_name(self.name)
        object.__setattr__(self, "env_names", check_secret_names(self.env_names, "variable"))
        object.__setattr__(self, "header_names", check_secret_names(self.header_names, "header"))
        if self.endpoint.transport is Transport.STDIO:
            if self.header_names:
                raise InvalidValue("headers are only for remote servers")
            if self.oauth.enabled:
                raise InvalidValue("sign-in (OAuth) is only for remote servers")
        if self.read_only and self.endpoint.transport is not Transport.HTTP:
            raise InvalidValue(
                "read-only is for streamable HTTP servers (they go through the proxy)"
            )
        if self.token_source is not None:
            if self.endpoint.transport is not Transport.HTTP:
                raise InvalidValue("a token from gh is only for streamable HTTP servers")
            if self.oauth.enabled:
                raise InvalidValue("a server signs in or uses the gh token, not both")


class McpConnection(AggregateRoot[ConnectionId]):
    def __init__(
        self,
        id: ConnectionId,  # noqa: A002
        *,
        spec: ConnectionSpec,
        source: Source,
        enabled: bool,
        health: Health,
        created_at: datetime,
        updated_at: datetime,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.spec = spec
        self.source = source
        self.enabled = enabled
        self.health = health
        self.created_at = created_at
        self.updated_at = updated_at

    @property
    def name(self) -> str:
        return self.spec.name

    @property
    def secret_names(self) -> tuple[str, ...]:
        return self.spec.env_names + self.spec.header_names

    @classmethod
    def add(cls, spec: ConnectionSpec, *, source: Source, at: datetime) -> "McpConnection":
        connection = cls(
            ConnectionId.new(),
            spec=spec,
            source=source,
            enabled=True,
            health=Health(),
            created_at=at,
            updated_at=at,
        )
        connection._record(
            ConnectionAdded(aggregate_id=str(connection.id), occurred_at=at, name=spec.name)
        )
        return connection

    def change(self, spec: ConnectionSpec, *, at: datetime, source: Source | None = None) -> None:
        """New settings; the last check no longer applies."""
        self.spec = spec
        if source is not None:
            self.source = source
        self.health = Health()
        self.updated_at = at
        self._record(ConnectionUpdated(aggregate_id=str(self.id), occurred_at=at, name=self.name))

    def set_enabled(self, enabled: bool, *, at: datetime) -> None:
        if enabled == self.enabled:
            return
        self.enabled = enabled
        self.updated_at = at
        self._record(ConnectionUpdated(aggregate_id=str(self.id), occurred_at=at, name=self.name))

    def record_check(
        self,
        status: HealthStatus,
        *,
        at: datetime,
        tools: Sequence[McpTool] = (),
        error: str | None = None,
    ) -> None:
        if status is HealthStatus.UNKNOWN:
            raise InvalidValue("a check ends connected, failed or needing sign-in")
        if status is HealthStatus.NEEDS_SIGN_IN and not self.spec.endpoint.transport.remote:
            raise InvalidValue("only remote servers sign in")
        tools = tuple(tools) if status is HealthStatus.CONNECTED else ()
        if error is not None:
            error = " ".join(error.split())[:MAX_ERROR] or None
        self.health = Health(status, at, tools, error)
        if (
            status is HealthStatus.NEEDS_SIGN_IN
            and not self.spec.oauth.enabled
            and self.spec.token_source is None
        ):
            # The server answered 401: it uses sign-in even if the config didn't say so.
            self.spec = replace(self.spec, oauth=replace(self.spec.oauth, enabled=True))
        self._record(
            ConnectionChecked(
                aggregate_id=str(self.id),
                occurred_at=at,
                name=self.name,
                status=status.value,
                tool_count=len(tools),
            )
        )

    def _require_sign_in_capable(self) -> None:
        if self.spec.endpoint.transport is not Transport.HTTP:
            raise InvalidValue("signing in works with streamable HTTP servers only")

    def check_can_sign_in(self) -> None:
        """Sign-in (M2-D11) is for enabled, streamable-HTTP servers."""
        self._require_sign_in_capable()
        if not self.enabled:
            raise InvalidValue(f"turn {self.name} on before signing in")

    def signed_in(self, *, scopes: str | None, at: datetime) -> None:
        self._require_sign_in_capable()
        self.spec = replace(self.spec, oauth=replace(self.spec.oauth, enabled=True, scopes=scopes))
        self.updated_at = at
        self._record(
            SignedIn(aggregate_id=str(self.id), occurred_at=at, name=self.name, scopes=scopes)
        )

    def signed_out(self, *, at: datetime) -> None:
        self._require_sign_in_capable()
        self.spec = replace(self.spec, oauth=replace(self.spec.oauth, scopes=None))
        self.health = Health(HealthStatus.NEEDS_SIGN_IN, at, (), None)
        self.updated_at = at
        self._record(SignedOut(aggregate_id=str(self.id), occurred_at=at, name=self.name))

    def remove(self, *, at: datetime) -> None:
        self._record(ConnectionRemoved(aggregate_id=str(self.id), occurred_at=at, name=self.name))

    @property
    def proxied(self) -> bool:
        """Runs reach it through the local proxy, which adds its token (M2-D15)."""
        return self.spec.oauth.enabled or self.spec.token_source is not None or self.spec.read_only

    @property
    def blocked_tools(self) -> tuple[str, ...]:
        """Known tools a run may not use (read-only servers: the ones that don't read)."""
        if not self.spec.read_only:
            return ()
        return tuple(t.name for t in self.health.tools if not is_read_tool(t.name, t.read_only))

    @property
    def usable(self) -> bool:
        """Can be given to a run now."""
        return self.enabled and self.health.status is HealthStatus.CONNECTED
