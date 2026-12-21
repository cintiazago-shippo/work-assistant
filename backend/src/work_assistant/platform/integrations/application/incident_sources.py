"""Incident sources in Integrations (S6.2): New Relic, incident.io and Slack — their read-only
MCP connections, connected from Settings, and the read-only reader Incidents uses
(INC-NFR-02: only tools that read are ever called)."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

from work_assistant.platform.integrations.application.ports import (
    CheckQueue,
    IntegrationsUnitOfWork,
    JiraNotConnected,
    McpSourceUnavailable,
    McpToolCaller,
    McpToolRefused,
    OAuthTarget,
    OAuthTokens,
)
from work_assistant.platform.integrations.application.use_cases import McpServerView
from work_assistant.platform.integrations.domain.connection import (
    ConnectionSpec,
    Endpoint,
    HealthStatus,
    McpConnection,
    OAuthSettings,
    Source,
    Transport,
)
from work_assistant.platform.integrations.domain.tools import is_read_tool
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation, NotFound


@dataclass(frozen=True, slots=True)
class SourceSpec:
    system: str
    label: str
    #: The server name a new connection gets.
    server: str
    url: str
    #: A connection to ``url``, or whose URL is on one of these hosts, is this source's.
    hosts: tuple[str, ...]
    #: The tools Incidents calls (also allowed when the server doesn't mark them read-only).
    tools: tuple[str, ...]
    #: Slack: no dynamic client registration, so a client id and secret are needed.
    needs_client: bool = False
    #: Shown on the card.
    note: str = ""


SOURCES: dict[str, SourceSpec] = {
    "newrelic": SourceSpec(
        system="newrelic",
        label="New Relic",
        server="newrelic",
        url="https://mcp.newrelic.com/mcp/",
        hosts=("newrelic.com",),
        tools=(
            "get_entity",
            "execute_nrql_query",
            "list_entity_error_groups",
            "search_errors",
            "list_change_events",
            "list_recent_issues",
            "search_incident",
        ),
        note="Errors, error rate and deployments for New Relic links.",
    ),
    "incidentio": SourceSpec(
        system="incidentio",
        label="incident.io",
        server="incident-io",
        url="https://mcp.incident.io/mcp",
        hosts=("incident.io",),
        tools=(),
        note=(
            "An incident.io admin may need to turn on Remote MCP (Settings → MCP in "
            "incident.io). Reading incidents arrives in S6.2b."
        ),
    ),
    "slack": SourceSpec(
        system="slack",
        label="Slack",
        server="slack",
        url="https://mcp.slack.com/mcp",
        hosts=("slack.com",),
        tools=(),
        needs_client=True,
        note=(
            "Needs your own Slack app (api.slack.com/apps) with MCP turned on and the redirect "
            "URL this card shows after Connect. Reading threads arrives in S6.2b."
        ),
    ),
}


def with_urls(urls: Mapping[str, str]) -> dict[str, SourceSpec]:
    """The sources with their MCP URL changed (settings ``WA_<SOURCE>_MCP_URL``: another
    region, a proxy or a test server); a connection to exactly that URL is the source's too."""
    sources = dict(SOURCES)
    for system, url in urls.items():
        old = sources.get(system)
        if old is None or not url or url == old.url:
            continue
        sources[system] = replace(old, url=url)
    return sources


def spec_of(system: str, sources: Mapping[str, SourceSpec] = SOURCES) -> SourceSpec:
    if system not in sources:
        raise NotFound(f"no incident source {system!r}")
    return sources[system]


def _is_source(connection: McpConnection, spec: SourceSpec) -> bool:
    url = connection.spec.endpoint.url
    if not url:
        return False
    if url.rstrip("/") == spec.url.rstrip("/"):
        return True
    host = urlsplit(url).hostname or ""
    return any(host == h or host.endswith(f".{h}") for h in spec.hosts)


async def find_source(uow: IntegrationsUnitOfWork, spec: SourceSpec) -> McpConnection | None:
    """The connection for the source: an enabled one first."""
    found = [c for c in await uow.connections.all() if _is_source(c, spec)]
    return next((c for c in found if c.enabled), found[0] if found else None)


@dataclass(frozen=True, slots=True)
class IncidentSourceView:
    system: str
    label: str
    url: str
    note: str
    needs_client: bool
    #: The tools Incidents calls, and whether the server has each.
    tools: tuple[tuple[str, bool], ...]
    server: McpServerView | None
    #: Slack: the redirect URL to add to the Slack app.
    redirect_uri: str | None = None


class IncidentSourcesHandler:
    """Status and *Connect* for the incident sources (Settings → Integrations)."""

    def __init__(
        self,
        *,
        uow: Callable[[], IntegrationsUnitOfWork],
        clock: Clock,
        checks: CheckQueue,
        tokens: OAuthTokens,
        urls: Mapping[str, str] | None = None,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._checks = checks
        self._tokens = tokens
        self._sources = with_urls(urls or {})

    async def list(self) -> list[IncidentSourceView]:
        return [await self._view(spec) for spec in self._sources.values()]

    async def connect(
        self, system: str, *, client_id: str | None = None, client_secret: str | None = None
    ) -> IncidentSourceView:
        """Add the source's read-only server (OAuth), or adopt one already pointing there."""
        spec = spec_of(system, self._sources)
        client_id = (client_id or "").strip() or None
        client_secret = (client_secret or "").strip() or None
        now = self._clock.now()
        async with self._uow() as uow:
            connection = await find_source(uow, spec)
            if (
                spec.needs_client
                and not client_id
                and not (connection and connection.spec.oauth.client_id)
            ):
                raise InvalidValue(f"{spec.label} needs your app's client ID and secret")
            if connection is None:
                if await uow.connections.by_name(spec.server) is not None:
                    raise InvariantViolation(
                        f"a server called {spec.server!r} already exists and isn't "
                        f"{spec.label}'s: remove or rename it to connect {spec.label}"
                    )
                connection = McpConnection.add(
                    _spec(spec, None, client_id), source=Source(), at=now
                )
                await uow.connections.add(connection)
            else:
                new = _spec(spec, connection.spec, client_id)
                if new != connection.spec:
                    connection.change(new, at=now)
                connection.set_enabled(True, at=now)
                await uow.connections.save(connection)
            await uow.commit()
        if client_secret:
            await self._tokens.set_client_secret(connection.id, client_secret)
        await self._checks.check_later(connection.id)
        return await self._view(spec)

    async def _view(self, spec: SourceSpec) -> IncidentSourceView:
        async with self._uow() as uow:
            connection = await find_source(uow, spec)
        have = {t.name for t in connection.health.tools} if connection else set()
        redirect = None
        if spec.needs_client and connection is not None:
            redirect = await self._tokens.redirect_uri(connection.id)
        return IncidentSourceView(
            system=spec.system,
            label=spec.label,
            url=spec.url,
            note=spec.note,
            needs_client=spec.needs_client,
            tools=tuple((t, t in have) for t in spec.tools),
            server=McpServerView.of(connection) if connection else None,
            redirect_uri=redirect,
        )


def _spec(spec: SourceSpec, old: ConnectionSpec | None, client_id: str | None) -> ConnectionSpec:
    if old is None:
        return ConnectionSpec(
            name=spec.server,
            endpoint=Endpoint(Transport.HTTP, url=spec.url),
            oauth=OAuthSettings(True, client_id=client_id),
            read_only=True,
        )
    return replace(
        old,
        oauth=replace(old.oauth, enabled=True, client_id=client_id or old.oauth.client_id),
        token_source=None,
        read_only=True,
    )


class McpReaderService:
    """Implements ``McpReader``: a tool on the source's connection, only if it reads."""

    def __init__(
        self,
        *,
        uow: Callable[[], IntegrationsUnitOfWork],
        caller: McpToolCaller,
        urls: Mapping[str, str] | None = None,
    ) -> None:
        self._uow = uow
        self._caller = caller
        self._sources = with_urls(urls or {})

    async def _connection(self, spec: SourceSpec) -> McpConnection:
        async with self._uow() as uow:
            connection = await find_source(uow, spec)
        if connection is None or not connection.enabled:
            raise McpSourceUnavailable(
                f"{spec.label} isn't connected — connect it in Settings → Integrations",
                not_connected=True,
            )
        if connection.health.status is HealthStatus.NEEDS_SIGN_IN:
            raise McpSourceUnavailable(f"sign in to {spec.label} in Settings → Integrations")
        return connection

    async def connected(self, system: str) -> bool:
        try:
            await self._connection(spec_of(system, self._sources))
        except McpSourceUnavailable:
            return False
        return True

    async def read(
        self,
        system: str,
        tool: str,
        arguments: Mapping[str, object],
        *,
        aliases: Mapping[str, Sequence[str]] | None = None,
    ) -> object:
        spec = spec_of(system, self._sources)
        connection = await self._connection(spec)
        listed = {t.name: t for t in connection.health.tools}
        known = listed.get(tool)
        if listed and known is None:
            raise McpToolRefused(f"{spec.label} has no tool {tool}")
        hint = known.read_only if known else False
        if not (tool in spec.tools or is_read_tool(tool, hint)):
            raise McpToolRefused(f"{tool} isn't a tool that only reads, so it isn't called")
        target = OAuthTarget(
            connection.id, connection.spec.endpoint.url or "", connection.spec.oauth.client_id
        )
        try:
            return await self._caller.call(
                target, tool, arguments, service=spec.label, aliases=aliases or {}, text_ok=True
            )
        except JiraNotConnected as error:
            raise McpSourceUnavailable(str(error)) from None
