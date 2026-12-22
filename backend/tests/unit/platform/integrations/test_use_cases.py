"""Integrations use cases with in-memory fakes (specs/04 §6, M2-D12, M2-D13, SEC-NFR-02)."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Self

import pytest

from work_assistant.platform.integrations.application.ports import (
    OAuthTarget,
    ProbeOutcome,
    ProbeTarget,
    ProxyUpstream,
    Secrets,
)
from work_assistant.platform.integrations.application.use_cases import (
    AddServer,
    AddServerHandler,
    CancelSignInHandler,
    CheckAllOnStartup,
    CheckJob,
    CheckServerHandler,
    ImportItem,
    ImportServers,
    ImportServersHandler,
    ListServersHandler,
    McpServersService,
    PreviewImportHandler,
    RemoveServerHandler,
    SecretInput,
    SignInHandler,
    SignOutHandler,
    UpdateServer,
    UpdateServerHandler,
)
from work_assistant.platform.integrations.domain.claude_code import (
    ImportCandidate,
    from_claude_json,
)
from work_assistant.platform.integrations.domain.connection import (
    ConnectionId,
    HealthStatus,
    McpConnection,
    McpTool,
    Source,
)
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import (
    ConcurrencyConflict,
    InvalidValue,
    InvariantViolation,
    NotFound,
)
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.testing import FixedClock

NOW = datetime(2026, 12, 9, 22, 0, tzinfo=UTC)


class FakeRepository:
    def __init__(self, uow: "FakeUow") -> None:
        self._uow = uow

    @property
    def _store(self) -> dict[ConnectionId, McpConnection]:
        return self._uow.store

    def _taken(self, c: McpConnection) -> None:
        if any(o.name == c.name and o.id != c.id for o in self._store.values()):
            raise InvariantViolation(f"{c.name} is taken")

    async def add(self, connection: McpConnection) -> None:
        self._taken(connection)
        connection.version = 1
        self._store[connection.id] = connection
        self._uow.track(connection)

    async def get(self, connection_id: ConnectionId) -> McpConnection:
        try:
            connection = self._store[connection_id]
        except KeyError:
            raise NotFound(str(connection_id)) from None
        self._uow.track(connection)
        return connection

    async def by_name(self, name: str) -> McpConnection | None:
        return next((c for c in self._store.values() if c.name == name), None)

    async def by_source(self, source: Source) -> McpConnection | None:
        return next((c for c in self._store.values() if c.source == source), None)

    async def all(self) -> list[McpConnection]:
        return sorted(self._store.values(), key=lambda c: c.name)

    async def save(self, connection: McpConnection, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != connection.version:
            raise ConcurrencyConflict("stale")
        self._taken(connection)
        if connection.pending_events:
            connection.version += 1
        self._uow.track(connection)

    async def remove(self, connection: McpConnection) -> None:
        self._store.pop(connection.id, None)
        self._uow.track(connection)


class FakeUow:
    def __init__(self) -> None:
        self.store: dict[ConnectionId, McpConnection] = {}
        self.events: list[DomainEvent] = []
        self._tracked: list[AggregateRoot[Any]] = []

    def __call__(self) -> Self:
        return self

    async def __aenter__(self) -> Self:
        self._tracked = []
        return self

    async def __aexit__(
        self, t: type[BaseException] | None, e: BaseException | None, tb: TracebackType | None
    ) -> None:
        self._tracked = []

    @property
    def connections(self) -> FakeRepository:
        return FakeRepository(self)

    def track(self, aggregate: AggregateRoot[Any]) -> None:
        self._tracked.append(aggregate)

    def publish(self, event: DomainEvent) -> None:
        self.events.append(event)

    async def commit(self) -> None:
        for aggregate in dict.fromkeys(self._tracked):
            self.events.extend(aggregate.pull_events())

    async def rollback(self) -> None:
        pass


class FakeSecrets:
    def __init__(self) -> None:
        self.items: dict[ConnectionId, Secrets] = {}

    async def get(self, connection_id: ConnectionId) -> Secrets:
        return self.items.get(connection_id, Secrets())

    async def put(self, connection_id: ConnectionId, secrets: Secrets) -> None:
        if secrets.empty:
            self.items.pop(connection_id, None)
        else:
            self.items[connection_id] = secrets

    async def delete(self, connection_id: ConnectionId) -> None:
        self.items.pop(connection_id, None)


class FakeProbe:
    def __init__(self, outcome: ProbeOutcome | None = None) -> None:
        self.outcome = outcome or ProbeOutcome(
            HealthStatus.CONNECTED,
            [McpTool("run_nrql_query", "NRQL", read_only=True), McpTool("create_alert")],
        )
        self.targets: list[ProbeTarget] = []

    async def check(self, target: ProbeTarget) -> ProbeOutcome:
        self.targets.append(target)
        return self.outcome


class FakeSignIn:
    def __init__(self) -> None:
        self.started: list[OAuthTarget] = []
        self.on_success: Callable[[str | None], Awaitable[None]] | None = None
        self.on_failure: Callable[[str], Awaitable[None]] | None = None
        self.cancelled: list[ConnectionId] = []

    async def start(
        self,
        target: OAuthTarget,
        *,
        on_success: Callable[[str | None], Awaitable[None]],
        on_failure: Callable[[str], Awaitable[None]],
    ) -> str | None:
        self.started.append(target)
        self.on_success, self.on_failure = on_success, on_failure
        return "https://auth.example.com/authorize?x=1"

    async def cancel(self, connection_id: ConnectionId) -> bool:
        self.cancelled.append(connection_id)
        return True


class FakeTokens:
    def __init__(self) -> None:
        self.forgotten: list[ConnectionId] = []
        self.deleted: list[ConnectionId] = []
        self.secrets: dict[ConnectionId, str] = {}

    async def forget(self, connection_id: ConnectionId) -> None:
        self.forgotten.append(connection_id)

    async def delete(self, connection_id: ConnectionId) -> None:
        self.deleted.append(connection_id)

    async def set_client_secret(self, connection_id: ConnectionId, secret: str) -> None:
        self.secrets[connection_id] = secret

    async def redirect_uri(self, connection_id: ConnectionId) -> str:
        return "http://127.0.0.1:53682/callback"


class FakeProxy:
    def __init__(self) -> None:
        self.open_runs: dict[str, Mapping[str, ProxyUpstream]] = {}

    def open(self, run_id: str, upstreams: Mapping[str, ProxyUpstream]) -> Mapping[str, str]:
        self.open_runs[run_id] = upstreams
        return {name: f"http://127.0.0.1:1/proxy/key-{run_id}/{name}" for name in upstreams}

    async def close(self, run_id: str) -> None:
        self.open_runs.pop(run_id, None)


class FakeChecks:
    def __init__(self) -> None:
        self.queued: list[ConnectionId] = []

    async def check_later(self, connection_id: ConnectionId) -> None:
        self.queued.append(connection_id)


CLAUDE_JSON = {
    "mcpServers": {
        "newrelic": {"type": "http", "url": "https://mcp.newrelic.com/mcp/"},
        "linear": {"command": "npx", "args": ["linear-mcp"], "env": {"LINEAR_API_KEY": "lin_1"}},
        "broken": {"command": "x", "env": {"K": "${MISSING}"}},
    }
}


class FakeClaudeCode:
    def __init__(self, data: dict[str, Any] = CLAUDE_JSON) -> None:
        self.data = data

    async def candidates(self, repo: str | None = None) -> list[ImportCandidate]:
        return from_claude_json(self.data, {})


class World:
    def __init__(self) -> None:
        self.uow = FakeUow()
        self.clock = FixedClock(NOW)
        self.secrets = FakeSecrets()
        self.probe = FakeProbe()
        self.checks = FakeChecks()
        self.claude_code = FakeClaudeCode()
        self.sign_in_flows = FakeSignIn()
        self.tokens = FakeTokens()
        self.proxy = FakeProxy()
        deps = {
            "sign_in": self.sign_in_flows,
            "tokens": self.tokens,
            "proxy": self.proxy,
            "uow": self.uow,
            "clock": self.clock,
            "secrets": self.secrets,
            "probe": self.probe,
            "checks": self.checks,
            "claude_code": self.claude_code,
        }
        self.add = AddServerHandler(**deps)  # type: ignore[arg-type]
        self.update = UpdateServerHandler(**deps)  # type: ignore[arg-type]
        self.remove = RemoveServerHandler(**deps)  # type: ignore[arg-type]
        self.list = ListServersHandler(**deps)  # type: ignore[arg-type]
        self.check = CheckServerHandler(**deps)  # type: ignore[arg-type]
        self.startup = CheckAllOnStartup(**deps)  # type: ignore[arg-type]
        self.preview = PreviewImportHandler(**deps)  # type: ignore[arg-type]
        self.import_ = ImportServersHandler(**deps)  # type: ignore[arg-type]
        self.servers = McpServersService(**deps)  # type: ignore[arg-type]
        self.sign_in = SignInHandler(**deps)  # type: ignore[arg-type]
        self.cancel_sign_in = CancelSignInHandler(**deps)  # type: ignore[arg-type]
        self.sign_out = SignOutHandler(**deps)  # type: ignore[arg-type]

    def event_types(self) -> list[str]:
        return [e.event_type for e in self.uow.events]


@pytest.fixture
def world() -> World:
    return World()


def linear(**overrides: Any) -> AddServer:
    fields: dict[str, Any] = {
        "name": "linear",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "linear-mcp"],
        "env": [SecretInput("LINEAR_API_KEY", "lin_secret")],
    }
    return AddServer(**{**fields, **overrides})


# ----------------------------------------------------------------------------- add / edit


async def test_sec_nfr_02_adding_keeps_secret_values_in_the_keychain_only(world: World) -> None:
    view = await world.add(linear())
    assert view.env_names == ["LINEAR_API_KEY"]
    assert "lin_secret" not in repr(view)
    (stored,) = world.secrets.items.values()
    assert stored.env == {"LINEAR_API_KEY": "lin_secret"}
    assert world.checks.queued == [ConnectionId.parse(view.id)]
    assert world.event_types() == ["Integrations.ConnectionAdded"]


async def test_new_secrets_need_values(world: World) -> None:
    with pytest.raises(InvalidValue, match="LINEAR_API_KEY"):
        await world.add(linear(env=[SecretInput("LINEAR_API_KEY")]))


async def test_names_are_unique(world: World) -> None:
    await world.add(linear())
    with pytest.raises(InvariantViolation):
        await world.add(linear(env=[]))


async def test_remote_servers_ignore_command_fields(world: World) -> None:
    view = await world.add(
        AddServer(
            name="nr",
            transport="http",
            url="https://mcp.newrelic.com/mcp/",
            command="ignored",
            headers=[SecretInput("Api-Key", "NRAK-1")],
        )
    )
    assert (view.command, view.url, view.header_names) == (
        None,
        "https://mcp.newrelic.com/mcp/",
        ["Api-Key"],
    )


async def test_editing_keeps_secret_values_that_are_not_retyped(world: World) -> None:
    view = await world.add(linear())
    await world.update(
        UpdateServer(
            view.id,
            args=["-y", "linear-mcp@2"],
            env=[SecretInput("LINEAR_API_KEY"), SecretInput("REGION", "eu")],
        )
    )
    (stored,) = world.secrets.items.values()
    assert stored.env == {"LINEAR_API_KEY": "lin_secret", "REGION": "eu"}
    assert world.checks.queued[-1] == ConnectionId.parse(view.id)


async def test_removing_a_secret_name_removes_its_value(world: World) -> None:
    view = await world.add(linear())
    updated = await world.update(UpdateServer(view.id, env=[]))
    assert updated.env_names == []
    assert world.secrets.items == {}


async def test_editing_with_a_stale_version_conflicts(world: World) -> None:
    view = await world.add(linear())
    await world.update(UpdateServer(view.id, enabled=False))
    with pytest.raises(ConcurrencyConflict):
        await world.update(UpdateServer(view.id, expected_version=view.version, enabled=True))


async def test_turning_a_server_back_on_checks_it(world: World) -> None:
    view = await world.add(linear())
    await world.update(UpdateServer(view.id, enabled=False))
    world.checks.queued.clear()
    await world.update(UpdateServer(view.id, enabled=True))
    assert world.checks.queued == [ConnectionId.parse(view.id)]


async def test_removing_deletes_the_keychain_item(world: World) -> None:
    view = await world.add(linear())
    await world.remove(view.id)
    assert await world.list() == []
    assert world.secrets.items == {}
    assert world.event_types()[-1] == "Integrations.ConnectionRemoved"


# ----------------------------------------------------------------------------- health


async def test_a_check_uses_the_secrets_and_records_the_tools(world: World) -> None:
    view = await world.add(linear())
    checked = await world.check(view.id)
    assert world.probe.targets[0].env == {"LINEAR_API_KEY": "lin_secret"}
    assert checked.status == "connected"
    assert [t.name for t in checked.tools] == ["run_nrql_query", "create_alert"]


async def test_a_missing_keychain_value_fails_the_check_without_connecting(world: World) -> None:
    view = await world.add(linear())
    world.secrets.items.clear()
    checked = await world.check(view.id)
    assert checked.status == "failed"
    assert "LINEAR_API_KEY" in (checked.error or "")
    assert world.probe.targets == []


async def test_the_check_job_ignores_removed_servers(world: World) -> None:
    view = await world.add(linear())
    await world.remove(view.id)
    await CheckJob(world.check)(view.id)  # no NotFound


async def test_startup_checks_enabled_servers_only(world: World) -> None:
    a = await world.add(linear())
    b = await world.add(linear(name="other"))
    await world.update(UpdateServer(b.id, enabled=False))
    world.checks.queued.clear()
    await world.startup()
    assert world.checks.queued == [ConnectionId.parse(a.id)]


# ----------------------------------------------------------------------------- import


async def test_preview_lists_candidates_with_secret_names_only(world: World) -> None:
    views = {v.original_name: v for v in await world.preview()}
    assert views["linear"].env_names == ["LINEAR_API_KEY"]
    assert "lin_1" not in repr(views)
    assert views["broken"].problems
    assert views["newrelic"].scope == "user"
    assert views["newrelic"].existing_id is None
    assert not views["newrelic"].name_taken


async def test_importing_creates_servers_and_queues_checks(world: World) -> None:
    keys = {v.original_name: v.key for v in await world.preview()}
    imported = await world.import_(
        ImportServers([ImportItem(keys["linear"]), ImportItem(keys["newrelic"], "nr")])
    )
    assert sorted(v.name for v in imported) == ["linear", "nr"]
    assert {v.source for v in imported} == {"claude_code_user"}
    assert len(world.checks.queued) == 2
    assert list(world.secrets.items.values()) == [Secrets(env={"LINEAR_API_KEY": "lin_1"})]


async def test_importing_again_updates_the_same_server(world: World) -> None:
    keys = {v.original_name: v.key for v in await world.preview()}
    (first,) = await world.import_(ImportServers([ImportItem(keys["linear"])]))
    world.claude_code.data = {
        "mcpServers": {
            "linear": {
                "command": "npx",
                "args": ["linear-mcp@2"],
                "env": {"LINEAR_API_KEY": "lin_2"},
            }
        }
    }
    preview = await world.preview()
    assert preview[0].existing_id == first.id
    assert not preview[0].name_taken
    (second,) = await world.import_(ImportServers([ImportItem(keys["linear"])]))
    assert second.id == first.id
    assert second.args == ["linear-mcp@2"]
    assert list(world.secrets.items.values()) == [Secrets(env={"LINEAR_API_KEY": "lin_2"})]


async def test_import_reports_name_clashes(world: World) -> None:
    await world.add(linear(env=[]))
    views = {v.original_name: v for v in await world.preview()}
    assert views["linear"].name_taken
    with pytest.raises(InvariantViolation):
        await world.import_(ImportServers([ImportItem(views["linear"].key)]))


async def test_import_refuses_servers_with_problems(world: World) -> None:
    keys = {v.original_name: v.key for v in await world.preview()}
    with pytest.raises(InvalidValue, match="MISSING"):
        await world.import_(ImportServers([ImportItem(keys["broken"])]))
    with pytest.raises(InvalidValue, match="no longer"):
        await world.import_(ImportServers([ImportItem("claude_code_user::gone")]))
    with pytest.raises(InvalidValue, match="same name"):
        await world.import_(
            ImportServers([ImportItem(keys["linear"], "x"), ImportItem(keys["newrelic"], "x")])
        )


# ----------------------------------------------------------------------------- for agents


async def connected(world: World, *names: str) -> list[str]:
    ids = []
    for name in names:
        view = await world.add(linear(name=name))
        await world.check(view.id)
        ids.append(view.id)
    return ids


async def test_m2_d13_connected_servers_for_the_new_run_form(world: World) -> None:
    await connected(world, "linear")
    await world.add(linear(name="unchecked"))
    assert [s.name for s in await world.servers.connected()] == ["linear"]


async def test_resolve_gives_secrets_and_read_only_tools(world: World) -> None:
    await connected(world, "linear")
    resolved = await world.servers.resolve(["linear", "linear"])
    (server,) = resolved.servers
    assert server.env == {"LINEAR_API_KEY": "lin_secret"}
    assert server.command == "npx"
    assert resolved.read_only_tools == frozenset({"mcp__linear__run_nrql_query"})


async def test_resolve_skips_servers_that_cannot_be_used(world: World) -> None:
    (off,) = await connected(world, "off")
    await world.update(UpdateServer(off, enabled=False))
    nr = await world.add(
        AddServer(name="nr", transport="http", url="https://mcp.newrelic.com/mcp/")
    )
    world.probe.outcome = ProbeOutcome(HealthStatus.NEEDS_SIGN_IN)
    await world.check(nr.id)
    resolved = await world.servers.resolve(["github", "off", "nr"])
    assert resolved.servers == ()
    reasons: Sequence[tuple[str, str]] = resolved.skipped
    assert dict(reasons) == {
        "github": "not set up in Settings → Integrations",
        "off": "turned off in Settings → Integrations",
        "nr": "needs sign-in",
    }


async def test_two_checks_finishing_together_do_not_fail(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = await world.add(linear())
    original_save = FakeRepository.save
    raced: list[bool] = []

    async def save_after_another_check(
        self: FakeRepository, c: McpConnection, *, expected_version: int | None = None
    ) -> None:
        if not raced and c.pending_events:
            raced.append(True)
            raise ConcurrencyConflict("another check saved first")
        await original_save(self, c, expected_version=expected_version)

    monkeypatch.setattr(FakeRepository, "save", save_after_another_check)
    checked = await world.check(view.id)

    assert raced
    assert checked.id == view.id


# ----------------------------------------------------------------------------- sign-in (S2.5)

NR_URL = "https://mcp.newrelic.com/mcp/"


async def newrelic(world: World) -> str:
    view = await world.add(AddServer(name="newrelic", transport="http", url=NR_URL))
    world.probe.outcome = ProbeOutcome(HealthStatus.NEEDS_SIGN_IN)
    await world.check(view.id)
    return view.id


async def test_m2_d11_sign_in_returns_the_browser_url_and_records_the_scopes(
    world: World,
) -> None:
    server_id = await newrelic(world)
    url = await world.sign_in(server_id)
    assert url == "https://auth.example.com/authorize?x=1"
    assert world.sign_in_flows.started == [OAuthTarget(ConnectionId.parse(server_id), NR_URL)]

    world.checks.queued.clear()
    assert world.sign_in_flows.on_success is not None
    await world.sign_in_flows.on_success("observability:read offline_access")
    (view,) = await world.list()
    assert view.oauth
    assert view.oauth_scopes == "observability:read offline_access"
    assert world.checks.queued == [ConnectionId.parse(server_id)]
    assert "Integrations.SignedIn" in world.event_types()


async def test_a_failed_sign_in_is_shown_on_the_server(world: World) -> None:
    server_id = await newrelic(world)
    await world.sign_in(server_id)
    assert world.sign_in_flows.on_failure is not None
    await world.sign_in_flows.on_failure("sign-in cancelled")
    (view,) = await world.list()
    assert (view.status, view.error) == ("needs_sign_in", "sign-in cancelled")


async def test_callbacks_after_the_server_was_removed_are_ignored(world: World) -> None:
    server_id = await newrelic(world)
    await world.sign_in(server_id)
    await world.remove(server_id)
    assert world.sign_in_flows.on_success is not None
    await world.sign_in_flows.on_success(None)  # no NotFound
    assert ConnectionId.parse(server_id) in world.tokens.deleted
    assert ConnectionId.parse(server_id) in world.sign_in_flows.cancelled


async def test_only_enabled_streamable_http_servers_sign_in(world: World) -> None:
    local = await world.add(linear())
    with pytest.raises(InvalidValue, match="streamable HTTP"):
        await world.sign_in(local.id)
    server_id = await newrelic(world)
    await world.update(UpdateServer(server_id, enabled=False))
    with pytest.raises(InvalidValue, match="turn newrelic on"):
        await world.sign_in(server_id)


async def test_signing_out_forgets_the_tokens(world: World) -> None:
    server_id = await newrelic(world)
    await world.sign_in(server_id)
    assert world.sign_in_flows.on_success is not None
    await world.sign_in_flows.on_success("observability:read")
    await world.check(server_id)
    view = await world.sign_out(server_id)
    assert view.status == "needs_sign_in"
    assert view.oauth_scopes is None
    assert world.tokens.forgotten == [ConnectionId.parse(server_id)]


async def test_checks_of_oauth_servers_use_the_stored_tokens(world: World) -> None:
    server_id = await newrelic(world)
    world.probe.targets.clear()
    await world.check(server_id)
    assert world.probe.targets[0].oauth == OAuthTarget(ConnectionId.parse(server_id), NR_URL)


async def test_m2_d15_runs_reach_signed_in_servers_through_the_proxy(world: World) -> None:
    server_id = await newrelic(world)
    world.probe.outcome = ProbeOutcome(
        HealthStatus.CONNECTED, [McpTool("run_nrql_query", read_only=True)]
    )
    await world.check(server_id)

    resolved = await world.servers.resolve(["newrelic"], "run-1")
    (server,) = resolved.servers
    assert server.transport == "http"
    assert server.url == "http://127.0.0.1:1/proxy/key-run-1/newrelic"
    assert server.headers == {}
    assert resolved.read_only_tools == frozenset({"mcp__newrelic__run_nrql_query"})
    assert world.proxy.open_runs["run-1"]["newrelic"].url == NR_URL

    await world.servers.release("run-1")
    assert world.proxy.open_runs == {}

    without_run = await world.servers.resolve(["newrelic"])
    assert without_run.servers == ()
    assert dict(without_run.skipped) == {"newrelic": "uses a sign-in that only agent runs can use"}


async def test_a_sign_in_finishing_during_a_check_is_not_lost(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    server_id = await newrelic(world)
    await world.sign_in(server_id)
    original_save = FakeRepository.save
    raced: list[bool] = []

    async def save_after_a_check(
        self: FakeRepository, c: McpConnection, *, expected_version: int | None = None
    ) -> None:
        if not raced and c.pending_events:
            raced.append(True)
            raise ConcurrencyConflict("a check saved first")
        await original_save(self, c, expected_version=expected_version)

    monkeypatch.setattr(FakeRepository, "save", save_after_a_check)
    assert world.sign_in_flows.on_success is not None
    await world.sign_in_flows.on_success("observability:read offline_access")

    assert raced
    (view,) = await world.list()
    assert view.oauth_scopes == "observability:read offline_access"


async def test_m2_d17_resolving_a_read_only_server_lists_its_blocked_tools(world: World) -> None:
    view = await world.add(
        AddServer(
            name="atlassian",
            transport="http",
            url="https://mcp.atlassian.com/v2/mcp",
            read_only=True,
        )
    )
    world.probe.outcome = ProbeOutcome(
        HealthStatus.CONNECTED, [McpTool("getJiraIssue"), McpTool("createJiraIssue")]
    )
    await world.check(view.id)
    resolved = await world.servers.resolve(["atlassian"], "run-1")
    assert resolved.blocked_tools == frozenset({"mcp__atlassian__createJiraIssue"})
    upstream = world.proxy.open_runs["run-1"]["atlassian"]
    assert upstream.read_only
