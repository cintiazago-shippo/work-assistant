"""Incident sources in Integrations (S6.2, S6.2b): New Relic, incident.io and Slack — their
read-only MCP connections, connected from Settings, and the read-only reader Incidents uses
(INC-NFR-02: only tools that read are ever called). incident.io signs in with an API key kept
in the Keychain (S6.2b); the others with OAuth."""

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
    Secrets,
    SecretStore,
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
    #: ``oauth`` (sign in) or ``api_key`` (a Bearer key in the Keychain: incident.io, S6.2b).
    auth: str = "oauth"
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
        tools=("incident_show", "incident_update_list", "incident_timeline_list"),
        auth="api_key",
        note=(
            "Uses an API key: create one in incident.io under Settings → API keys with "
            "view-only access (an admin may also need to turn on Remote MCP under Settings → "
            "MCP). The key is kept in your Keychain."
        ),
    ),
    "slack": SourceSpec(
        system="slack",
        label="Slack",
        server="slack",
        url="https://mcp.slack.com/mcp",
        hosts=("slack.com",),
        tools=("slack_read_thread",),
        needs_client=True,
        note=(
            "Needs your own Slack app (api.slack.com/apps) with MCP turned on, the user scopes "
            "Slack lists for reading threads (channels:history, groups:history), and the "
            "redirect URL this card shows after Connect."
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
    #: ``oauth`` or ``api_key``.
    auth: str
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
        secrets: SecretStore,
        urls: Mapping[str, str] | None = None,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._checks = checks
        self._tokens = tokens
        self._secrets = secrets
        self._sources = with_urls(urls or {})

    async def list(self) -> list[IncidentSourceView]:
        return [await self._view(spec) for spec in self._sources.values()]

    async def connect(
        self,
        system: str,
        *,
        client_id: str | None = None,
        client_secret: str | None = None,
        api_key: str | None = None,
    ) -> IncidentSourceView:
        """Add the source's read-only server (OAuth, or an API key), or adopt one already
        pointing there; a new key replaces the old one."""
        spec = spec_of(system, self._sources)
        client_id = (client_id or "").strip() or None
        client_secret = (client_secret or "").strip() or None
        api_key = (api_key or "").strip() or None
        if api_key and spec.auth != "api_key":
            raise InvalidValue(f"{spec.label} signs in; it doesn't take an API key")
        if api_key and any(c.isspace() for c in api_key):
            raise InvalidValue("an API key has no spaces")
        now = self._clock.now()
        async with self._uow() as uow:
            connection = await find_source(uow, spec)
            if spec.auth == "api_key" and not api_key and connection is None:
                raise InvalidValue(f"{spec.label} needs an API key")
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
                    _spec(spec, None, client_id, keyed=bool(api_key)), source=Source(), at=now
                )
                await uow.connections.add(connection)
            else:
                new = _spec(spec, connection.spec, client_id, keyed=bool(api_key))
                if new != connection.spec:
                    connection.change(new, at=now)
                connection.set_enabled(True, at=now)
                await uow.connections.save(connection)
            await uow.commit()
        if client_secret:
            await self._tokens.set_client_secret(connection.id, client_secret)
        if api_key:
            await self._secrets.put(
                connection.id, Secrets(headers={AUTHORIZATION: f"Bearer {api_key}"})
            )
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
            auth=spec.auth,
            tools=tuple((t, t in have) for t in spec.tools),
            server=McpServerView.of(connection) if connection else None,
            redirect_uri=redirect,
        )


AUTHORIZATION = "Authorization"


def _spec(
    spec: SourceSpec, old: ConnectionSpec | None, client_id: str | None, *, keyed: bool = False
) -> ConnectionSpec:
    """The connection: with a new API key, a Bearer header (no sign-in); otherwise OAuth.
    An adopted connection keeps how it signs in unless a key is given."""
    if keyed:
        base = old or ConnectionSpec(
            name=spec.server, endpoint=Endpoint(Transport.HTTP, url=spec.url)
        )
        return replace(
            base,
            header_names=(AUTHORIZATION,),
            oauth=OAuthSettings(False),
            token_source=None,
            read_only=True,
        )
    if old is None:
        return ConnectionSpec(
            name=spec.server,
            endpoint=Endpoint(Transport.HTTP, url=spec.url),
            oauth=OAuthSettings(True, client_id=client_id),
            read_only=True,
        )
    if AUTHORIZATION in old.header_names and not old.oauth.enabled:
        return replace(old, read_only=True)  # keeps its key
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
        secrets: SecretStore,
        urls: Mapping[str, str] | None = None,
    ) -> None:
        self._uow = uow
        self._caller = caller
        self._secrets = secrets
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
        headers = None
        if connection.spec.header_names and not connection.spec.oauth.enabled:
            stored = (await self._secrets.get(connection.id)).headers
            headers = {k: v for k, v in stored.items() if k in connection.spec.header_names}
            if not headers:
                raise McpSourceUnavailable(
                    f"{spec.label}'s key isn't in the Keychain — add it in Settings → Integrations"
                )
        try:
            return await self._caller.call(
                target,
                tool,
                arguments,
                service=spec.label,
                aliases=aliases or {},
                text_ok=True,
                headers=headers,
            )
        except JiraNotConnected as error:
            raise McpSourceUnavailable(str(error)) from None
