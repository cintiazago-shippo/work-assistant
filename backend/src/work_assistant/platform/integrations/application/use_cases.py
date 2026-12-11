"""Use cases of the integrations platform: MCP connections (specs/04 §6, M2-D12, M2-D13)."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime

from work_assistant.platform.integrations.application.ports import (
    CheckQueue,
    ClaudeCodeConfig,
    IntegrationsUnitOfWork,
    McpProbe,
    McpProxyGrants,
    OAuthSignIn,
    OAuthTarget,
    OAuthTokens,
    ProbeOutcome,
    ProbeTarget,
    ProxyUpstream,
    Secrets,
    SecretStore,
)
from work_assistant.platform.integrations.domain.claude_code import ImportCandidate
from work_assistant.platform.integrations.domain.connection import (
    ConnectionId,
    ConnectionSpec,
    Endpoint,
    HealthStatus,
    McpConnection,
    OAuthSettings,
    Source,
    SourceKind,
    TokenSource,
    Transport,
)
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, InvalidValue, NotFound

# ----------------------------------------------------------------------------- views


@dataclass(frozen=True, slots=True)
class ToolView:
    name: str
    description: str
    read_only: bool


@dataclass(frozen=True, slots=True)
class McpServerView:
    id: str
    name: str
    transport: str
    command: str | None
    args: list[str]
    cwd: str | None
    url: str | None
    #: Names only: the values are in the Keychain and never leave the backend.
    env_names: list[str]
    header_names: list[str]
    oauth: bool
    oauth_client_id: str | None
    #: Granted at the last sign-in (M2-D14).
    oauth_scopes: str | None
    #: ``gh``: authenticated with the ``gh`` CLI's token (S2.6).
    token_source: str | None
    #: Runs may use only tools that read (M2-D17).
    read_only: bool
    source: str
    source_path: str | None
    source_name: str | None
    enabled: bool
    status: str
    checked_at: datetime | None
    error: str | None
    tools: list[ToolView]
    version: int
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, c: McpConnection) -> "McpServerView":
        spec, endpoint = c.spec, c.spec.endpoint
        return cls(
            id=str(c.id),
            name=spec.name,
            transport=endpoint.transport.value,
            command=endpoint.command,
            args=list(endpoint.args),
            cwd=endpoint.cwd,
            url=endpoint.url,
            env_names=list(spec.env_names),
            header_names=list(spec.header_names),
            oauth=spec.oauth.enabled,
            oauth_client_id=spec.oauth.client_id,
            oauth_scopes=spec.oauth.scopes,
            token_source=spec.token_source.value if spec.token_source else None,
            read_only=spec.read_only,
            source=c.source.kind.value,
            source_path=c.source.path,
            source_name=c.source.name,
            enabled=c.enabled,
            status=c.health.status.value,
            checked_at=c.health.checked_at,
            error=c.health.error,
            tools=[ToolView(t.name, t.description, t.read_only) for t in c.health.tools],
            version=c.version,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )


# ----------------------------------------------------------------------------- base


class _Handler:
    def __init__(
        self,
        *,
        uow: Callable[[], IntegrationsUnitOfWork],
        clock: Clock,
        secrets: SecretStore,
        probe: McpProbe,
        checks: CheckQueue,
        claude_code: ClaudeCodeConfig,
        sign_in: OAuthSignIn,
        tokens: OAuthTokens,
        proxy: McpProxyGrants,
    ) -> None:
        self._uow = uow
        self._sign_in = sign_in
        self._tokens = tokens
        self._proxy = proxy
        self._clock = clock
        self._secrets = secrets
        self._probe = probe
        self._checks = checks
        self._claude_code = claude_code


@dataclass(frozen=True, slots=True)
class SecretInput:
    name: str
    #: ``None`` keeps the stored value (when editing).
    value: str | None = None


def _merge(inputs: Sequence[SecretInput], stored: Mapping[str, str], what: str) -> dict[str, str]:
    merged: dict[str, str] = {}
    for item in inputs:
        if item.value is not None:
            merged[item.name] = item.value
        elif item.name in stored:
            merged[item.name] = stored[item.name]
        else:
            raise InvalidValue(f"enter a value for the {what} {item.name}")
    return merged


# ----------------------------------------------------------------------------- queries


class ListServersHandler(_Handler):
    async def __call__(self) -> list[McpServerView]:
        async with self._uow() as uow:
            return [McpServerView.of(c) for c in await uow.connections.all()]


# ----------------------------------------------------------------------------- add / edit


@dataclass(frozen=True)
class AddServer:
    name: str
    transport: str
    command: str | None = None
    args: Sequence[str] = ()
    cwd: str | None = None
    url: str | None = None
    env: Sequence[SecretInput] = ()
    headers: Sequence[SecretInput] = ()
    oauth: bool = False
    oauth_client_id: str | None = None
    read_only: bool = False


def _transport(raw: str) -> Transport:
    try:
        return Transport(raw)
    except ValueError:
        raise InvalidValue(f"transport must be one of {', '.join(Transport)}") from None


def _spec(
    *,
    name: str,
    transport: Transport,
    command: str | None,
    args: Sequence[str],
    cwd: str | None,
    url: str | None,
    env: Mapping[str, str],
    headers: Mapping[str, str],
    oauth: bool,
    oauth_client_id: str | None,
    oauth_scopes: str | None = None,
    token_source: TokenSource | None = None,
    read_only: bool = False,
) -> ConnectionSpec:
    remote = transport.remote
    return ConnectionSpec(
        name=name.strip(),
        endpoint=Endpoint(
            transport,
            command=None if remote else (command or "").strip(),
            args=() if remote else tuple(args),
            cwd=None if remote else (cwd or None),
            url=(url or "").strip() if remote else None,
        ),
        env_names=() if remote else tuple(env),
        header_names=tuple(headers) if remote else (),
        oauth=OAuthSettings(oauth, (oauth_client_id or "").strip() or None, oauth_scopes),
        token_source=token_source,
        read_only=read_only and remote,
    )


class AddServerHandler(_Handler):
    async def __call__(self, cmd: AddServer) -> McpServerView:
        env = _merge(cmd.env, {}, "variable")
        headers = _merge(cmd.headers, {}, "header")
        spec = _spec(
            name=cmd.name,
            transport=_transport(cmd.transport),
            command=cmd.command,
            args=cmd.args,
            cwd=cmd.cwd,
            url=cmd.url,
            env=env,
            headers=headers,
            oauth=cmd.oauth,
            oauth_client_id=cmd.oauth_client_id,
            read_only=cmd.read_only,
        )
        connection = McpConnection.add(spec, source=Source(), at=self._clock.now())
        async with self._uow() as uow:
            await uow.connections.add(connection)  # the name is free
            await self._secrets.put(connection.id, _secrets_for(spec, env, headers))
            try:
                await uow.commit()
            except BaseException:
                await self._secrets.delete(connection.id)
                raise
        await self._checks.check_later(connection.id)
        return McpServerView.of(connection)


def _secrets_for(
    spec: ConnectionSpec, env: Mapping[str, str], headers: Mapping[str, str]
) -> Secrets:
    return Secrets(
        env={k: env[k] for k in spec.env_names},
        headers={k: headers[k] for k in spec.header_names},
    )


@dataclass(frozen=True)
class UpdateServer:
    """Fields left ``None`` keep their value."""

    connection_id: str
    expected_version: int | None = None
    name: str | None = None
    transport: str | None = None
    command: str | None = None
    args: Sequence[str] | None = None
    cwd: str | None = None
    url: str | None = None
    env: Sequence[SecretInput] | None = None
    headers: Sequence[SecretInput] | None = None
    oauth: bool | None = None
    oauth_client_id: str | None = None
    read_only: bool | None = None
    enabled: bool | None = None


class UpdateServerHandler(_Handler):
    async def __call__(self, cmd: UpdateServer) -> McpServerView:
        connection_id = ConnectionId.parse(cmd.connection_id)
        now = self._clock.now()
        recheck = False
        async with self._uow() as uow:
            connection = await uow.connections.get(connection_id)
            version = connection.version
            if _changes_spec(cmd):
                stored = await self._secrets.get(connection_id)
                old = connection.spec
                endpoint = old.endpoint
                env = (
                    _merge(cmd.env, stored.env, "variable")
                    if cmd.env is not None
                    else dict(stored.env)
                )
                headers = (
                    _merge(cmd.headers, stored.headers, "header")
                    if cmd.headers is not None
                    else dict(stored.headers)
                )
                spec = _spec(
                    name=cmd.name if cmd.name is not None else old.name,
                    transport=_transport(cmd.transport) if cmd.transport else endpoint.transport,
                    command=cmd.command if cmd.command is not None else endpoint.command,
                    args=cmd.args if cmd.args is not None else endpoint.args,
                    cwd=cmd.cwd if cmd.cwd is not None else endpoint.cwd,
                    url=cmd.url if cmd.url is not None else endpoint.url,
                    env=env,
                    headers=headers,
                    oauth=cmd.oauth if cmd.oauth is not None else old.oauth.enabled,
                    oauth_client_id=(
                        cmd.oauth_client_id
                        if cmd.oauth_client_id is not None
                        else old.oauth.client_id
                    ),
                    oauth_scopes=old.oauth.scopes,
                    token_source=old.token_source,
                    read_only=cmd.read_only if cmd.read_only is not None else old.read_only,
                )
                connection.change(spec, at=now)
                recheck = True
            if cmd.enabled is not None:
                recheck = recheck or (cmd.enabled and not connection.enabled)
                connection.set_enabled(cmd.enabled, at=now)
            await uow.connections.save(connection, expected_version=cmd.expected_version or version)
            if _changes_spec(cmd):
                await self._secrets.put(connection_id, _secrets_for(spec, env, headers))
            await uow.commit()
        if recheck and connection.enabled:
            await self._checks.check_later(connection_id)
        return McpServerView.of(connection)


def _changes_spec(cmd: UpdateServer) -> bool:
    fields = (cmd.name, cmd.transport, cmd.command, cmd.args, cmd.cwd, cmd.url, cmd.env)
    return any(
        f is not None for f in (*fields, cmd.headers, cmd.oauth, cmd.oauth_client_id, cmd.read_only)
    )


class RemoveServerHandler(_Handler):
    async def __call__(self, connection_id: str) -> None:
        cid = ConnectionId.parse(connection_id)
        async with self._uow() as uow:
            connection = await uow.connections.get(cid)
            connection.remove(at=self._clock.now())
            await uow.connections.remove(connection)
            await uow.commit()
        await self._secrets.delete(cid)
        await self._sign_in.cancel(cid)
        await self._tokens.delete(cid)


# ----------------------------------------------------------------------------- health


class CheckServerHandler(_Handler):
    """Connect and list the tools. Used by "Check now" and by the background job."""

    async def __call__(self, connection_id: str) -> McpServerView:
        cid = ConnectionId.parse(connection_id)
        async with self._uow() as uow:
            connection = await uow.connections.get(cid)
        checked_version = connection.version
        outcome = await self._outcome(connection)
        try:
            async with self._uow() as uow:
                connection = await uow.connections.get(cid)
                if connection.version != checked_version:
                    # Edited (that edit queues its own check) or checked by another check.
                    return McpServerView.of(connection)
                connection.record_check(
                    outcome.status, at=self._clock.now(), tools=outcome.tools, error=outcome.error
                )
                await uow.connections.save(connection)
                await uow.commit()
        except ConcurrencyConflict:  # another check finished at the same moment: it wins
            async with self._uow() as uow:
                return McpServerView.of(await uow.connections.get(cid))
        return McpServerView.of(connection)

    async def _outcome(self, connection: McpConnection) -> ProbeOutcome:
        secrets = await self._secrets.get(connection.id)
        stored = {**secrets.env, **secrets.headers}
        missing = [n for n in connection.secret_names if n not in stored]
        if missing:
            return ProbeOutcome(
                HealthStatus.FAILED,
                error=f"the Keychain has no value for {', '.join(missing)}: edit the server",
            )
        return await self._probe.check(
            ProbeTarget(
                connection.spec.endpoint,
                secrets.env,
                secrets.headers,
                oauth=_oauth_target(connection),
                token_source=connection.spec.token_source,
            )
        )


def _oauth_target(connection: McpConnection) -> OAuthTarget | None:
    oauth, endpoint = connection.spec.oauth, connection.spec.endpoint
    if not oauth.enabled or endpoint.transport is not Transport.HTTP or not endpoint.url:
        return None
    return OAuthTarget(connection.id, endpoint.url, oauth.client_id)


# ----------------------------------------------------------------------------- sign-in


class SignInHandler(_Handler):
    """Start a browser sign-in (M2-D11). Returns the URL to open, or ``None`` when the
    server needs none (it is then checked)."""

    async def __call__(self, connection_id: str) -> str | None:
        cid = ConnectionId.parse(connection_id)
        async with self._uow() as uow:
            connection = await uow.connections.get(cid)
        connection.check_can_sign_in()
        endpoint = connection.spec.endpoint
        target = OAuthTarget(cid, endpoint.url or "", connection.spec.oauth.client_id)
        url = await self._sign_in.start(
            target, on_success=self._succeeded(cid), on_failure=self._failed(cid)
        )
        return url

    def _succeeded(self, cid: ConnectionId) -> Callable[[str | None], Awaitable[None]]:
        async def succeeded(scopes: str | None) -> None:
            async with self._uow() as uow:
                connection = await uow.connections.get(cid)
                connection.signed_in(scopes=scopes, at=self._clock.now())
                await uow.connections.save(connection)
                await uow.commit()
            await self._checks.check_later(cid)

        return _ignore_removed(succeeded)

    def _failed(self, cid: ConnectionId) -> Callable[[str], Awaitable[None]]:
        async def failed(reason: str) -> None:
            async with self._uow() as uow:
                connection = await uow.connections.get(cid)
                connection.record_check(
                    HealthStatus.NEEDS_SIGN_IN, at=self._clock.now(), error=reason
                )
                await uow.connections.save(connection)
                await uow.commit()

        return _ignore_removed(failed)


SIGN_IN_SAVE_ATTEMPTS = 5


def _ignore_removed[**P](
    callback: Callable[P, Awaitable[None]],
) -> Callable[P, Awaitable[None]]:
    """The server may be removed while its sign-in is in the browser (then there's nothing to
    record), or saved by a check at the same moment (then load it again and re-apply — the
    sign-in must not be lost)."""

    async def wrapped(*args: P.args, **kwargs: P.kwargs) -> None:
        for _ in range(SIGN_IN_SAVE_ATTEMPTS):
            try:
                await callback(*args, **kwargs)
                return
            except NotFound:
                return
            except ConcurrencyConflict:
                continue

    return wrapped


class CancelSignInHandler(_Handler):
    async def __call__(self, connection_id: str) -> bool:
        return await self._sign_in.cancel(ConnectionId.parse(connection_id))


class SignOutHandler(_Handler):
    """Delete the tokens (the client registration stays): "Sign in needed"."""

    async def __call__(self, connection_id: str) -> McpServerView:
        cid = ConnectionId.parse(connection_id)
        await self._sign_in.cancel(cid)
        async with self._uow() as uow:
            connection = await uow.connections.get(cid)
            connection.signed_out(at=self._clock.now())
            await self._tokens.forget(cid)
            await uow.connections.save(connection)
            await uow.commit()
        return McpServerView.of(connection)


class CheckJob:
    """Job ``integrations.check_connection``: a removed connection is not an error."""

    def __init__(self, check: CheckServerHandler) -> None:
        self._check = check

    async def __call__(self, connection_id: str) -> None:
        try:
            await self._check(connection_id)
        except NotFound:
            return


class CheckAllOnStartup(_Handler):
    """Queue a check of every enabled connection (the app was closed for a while)."""

    async def __call__(self) -> None:
        async with self._uow() as uow:
            connections = await uow.connections.all()
        for connection in connections:
            if connection.enabled:
                await self._checks.check_later(connection.id)


# ----------------------------------------------------------------------------- import


@dataclass(frozen=True, slots=True)
class ImportCandidateView:
    key: str
    name: str
    #: "user" (all projects), "local" (one project), "project" (a repo's .mcp.json).
    scope: str
    path: str | None
    original_name: str
    transport: str | None
    command: str | None
    args: list[str]
    url: str | None
    env_names: list[str]
    header_names: list[str]
    oauth: bool
    problems: list[str]
    #: Already imported from this entry: importing again updates that server.
    existing_id: str | None
    #: Another server already uses ``name``: pick another one.
    name_taken: bool


_SCOPES = {
    SourceKind.CLAUDE_CODE_USER: "user",
    SourceKind.CLAUDE_CODE_LOCAL: "local",
    SourceKind.MCP_JSON: "project",
}


class PreviewImportHandler(_Handler):
    async def __call__(self, repo: str | None = None) -> list[ImportCandidateView]:
        candidates = await self._claude_code.candidates(repo)
        async with self._uow() as uow:
            existing = await uow.connections.all()
        by_source = {_source_key(c.source): c for c in existing if c.source.imported}
        names = {c.name: c for c in existing}
        views = []
        for candidate in candidates:
            mine = by_source.get(_source_key(candidate.source))
            holder = names.get(candidate.name)
            views.append(
                ImportCandidateView(
                    key=candidate.key,
                    name=candidate.name,
                    scope=_SCOPES[candidate.source.kind],
                    path=candidate.source.path,
                    original_name=candidate.source.name or candidate.name,
                    transport=candidate.transport.value if candidate.transport else None,
                    command=candidate.command,
                    args=list(candidate.args),
                    url=candidate.url,
                    env_names=sorted(candidate.env),
                    header_names=sorted(candidate.headers),
                    oauth=candidate.oauth,
                    problems=list(candidate.problems),
                    existing_id=str(mine.id) if mine else None,
                    name_taken=holder is not None and holder is not mine,
                )
            )
        return views


def _source_key(source: Source) -> tuple[str, str, str]:
    return (source.kind.value, source.path or "", source.name or "")


@dataclass(frozen=True, slots=True)
class ImportItem:
    key: str
    #: The name in the app (defaults to the suggested one).
    name: str | None = None


@dataclass(frozen=True)
class ImportServers:
    items: Sequence[ImportItem]
    #: The repository whose ``.mcp.json`` was previewed, if any.
    repo: str | None = None


class ImportServersHandler(_Handler):
    async def __call__(self, cmd: ImportServers) -> list[McpServerView]:
        if not cmd.items:
            raise InvalidValue("choose at least one server to import")
        candidates = {c.key: c for c in await self._claude_code.candidates(cmd.repo)}
        chosen: list[tuple[ImportCandidate, ConnectionSpec]] = []
        for item in cmd.items:
            candidate = candidates.get(item.key)
            if candidate is None:
                raise InvalidValue(f"{item.key} is no longer in Claude Code's config")
            if candidate.problems or candidate.transport is None:
                raise InvalidValue(f"{candidate.name} can't be imported: {candidate.problems[0]}")
            chosen.append((candidate, _candidate_spec(candidate, item.name or candidate.name)))
        names = [spec.name for _, spec in chosen]
        if len(set(names)) != len(names):
            raise InvalidValue("two servers would get the same name: rename one")

        now = self._clock.now()
        imported: list[McpConnection] = []
        async with self._uow() as uow:
            for candidate, spec in chosen:
                connection = await uow.connections.by_source(candidate.source)
                if connection is None:
                    connection = McpConnection.add(spec, source=candidate.source, at=now)
                    await uow.connections.add(connection)
                else:
                    connection.change(spec, at=now, source=candidate.source)
                    connection.set_enabled(True, at=now)
                    await uow.connections.save(connection)
                imported.append(connection)
            # Secrets once every name is known to be free: a clash stores nothing.
            for connection, (candidate, spec) in zip(imported, chosen, strict=True):
                await self._secrets.put(
                    connection.id, _secrets_for(spec, candidate.env, candidate.headers)
                )
            await uow.commit()
        for connection in imported:
            await self._checks.check_later(connection.id)
        return [McpServerView.of(c) for c in imported]


def _candidate_spec(candidate: ImportCandidate, name: str) -> ConnectionSpec:
    assert candidate.transport is not None  # noqa: S101  (checked by the caller)
    return _spec(
        name=name,
        transport=candidate.transport,
        command=candidate.command,
        args=candidate.args,
        cwd=None,
        url=candidate.url,
        env=candidate.env,
        headers=candidate.headers,
        oauth=candidate.oauth,
        oauth_client_id=candidate.oauth_client_id,
    )


# ----------------------------------------------------------------------------- for agents


@dataclass(frozen=True, slots=True)
class ServerSummary:
    name: str
    transport: str
    tool_count: int


@dataclass(frozen=True, slots=True)
class ResolvedServer:
    """A connected server with its secret values, ready to hand to an agent runtime."""

    name: str
    transport: str
    command: str | None = None
    args: tuple[str, ...] = ()
    cwd: str | None = None
    url: str | None = None
    env: Mapping[str, str] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ResolvedServers:
    servers: tuple[ResolvedServer, ...] = ()
    #: ``mcp__<server>__<tool>`` names the servers mark read-only.
    read_only_tools: frozenset[str] = frozenset()
    #: Requested servers that can't be used now, with the reason.
    skipped: tuple[tuple[str, str], ...] = ()
    #: ``mcp__<server>__<tool>`` a run may not use: tools of read-only servers that write
    #: (M2-D17). The proxy also refuses them, including ones it hasn't seen in a check.
    blocked_tools: frozenset[str] = frozenset()


class McpServersService(_Handler):
    """Implements the ``MCP_SERVERS`` facade."""

    async def connected(self) -> list[ServerSummary]:
        async with self._uow() as uow:
            connections = await uow.connections.all()
        return [
            ServerSummary(c.name, c.spec.endpoint.transport.value, len(c.health.tools))
            for c in connections
            if c.usable
        ]

    async def resolve(self, names: Sequence[str], run_id: str | None = None) -> ResolvedServers:
        """With ``run_id``, servers that sign in or use the gh token are reached through the
        proxy (M2-D15), which adds their token and stored headers; without a run id they are
        skipped (nothing could close their access)."""
        async with self._uow() as uow:
            connections = {c.name: c for c in await uow.connections.all()}
        upstreams: dict[str, ProxyUpstream] = {}
        blocked: set[str] = set()
        servers: list[ResolvedServer] = []
        read_only: set[str] = set()
        skipped: list[tuple[str, str]] = []
        for name in dict.fromkeys(names):
            connection = connections.get(name)
            if connection is None:
                skipped.append((name, "not set up in Settings → Integrations"))
                continue
            if not connection.enabled:
                skipped.append((name, "turned off in Settings → Integrations"))
                continue
            if connection.health.status is not HealthStatus.CONNECTED:
                reason = {
                    HealthStatus.NEEDS_SIGN_IN: "needs sign-in",
                    HealthStatus.FAILED: "its last check failed",
                }.get(connection.health.status, "not checked yet")
                skipped.append((name, reason))
                continue
            secrets = await self._secrets.get(connection.id)
            endpoint = connection.spec.endpoint
            if connection.proxied:
                if run_id is None:
                    skipped.append((name, "uses a sign-in that only agent runs can use"))
                    continue
                upstreams[name] = ProxyUpstream(
                    connection.id,
                    endpoint.url or "",
                    oauth=connection.spec.oauth.enabled,
                    client_id=connection.spec.oauth.client_id,
                    token_source=connection.spec.token_source,
                    headers=dict(secrets.headers),
                    read_only=connection.spec.read_only,
                    read_tools=frozenset(t.name for t in connection.health.tools if t.read_only),
                )
                servers.append(ResolvedServer(name=name, transport="http"))
            else:
                servers.append(
                    ResolvedServer(
                        name=name,
                        transport=endpoint.transport.value,
                        command=endpoint.command,
                        args=endpoint.args,
                        cwd=endpoint.cwd,
                        url=endpoint.url,
                        env=dict(secrets.env),
                        headers=dict(secrets.headers),
                    )
                )
            read_only |= {f"mcp__{name}__{t.name}" for t in connection.health.tools if t.read_only}
            blocked |= {f"mcp__{name}__{tool}" for tool in connection.blocked_tools}
        if upstreams and run_id is not None:
            urls = self._proxy.open(run_id, upstreams)
            servers = [replace(s, url=urls[s.name]) if s.name in urls else s for s in servers]
        return ResolvedServers(
            tuple(servers), frozenset(read_only - blocked), tuple(skipped), frozenset(blocked)
        )

    async def release(self, run_id: str) -> None:
        """The run ended: its proxy URLs stop working."""
        await self._proxy.close(run_id)
