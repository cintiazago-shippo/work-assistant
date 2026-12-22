"""Incident sources in Integrations and the read-only MCP reader (S6.2, S6.2b; INC-NFR-02)."""

from collections.abc import Mapping, Sequence
from types import SimpleNamespace

import pytest

from tests.unit.platform.integrations.test_use_cases import World, linear
from work_assistant.platform.integrations.application.incident_sources import (
    IncidentSourcesHandler,
    McpReaderService,
    _is_source,
    with_urls,
)
from work_assistant.platform.integrations.application.ports import (
    JiraNotConnected,
    McpSourceUnavailable,
    McpToolError,
    McpToolRefused,
    OAuthTarget,
    ProbeOutcome,
)
from work_assistant.platform.integrations.domain.connection import (
    HealthStatus,
    McpConnection,
    McpTool,
)
from work_assistant.platform.integrations.infrastructure.tool_caller import _fit
from work_assistant.shared_kernel.domain.errors import InvalidValue


class Caller:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Mapping[str, object], dict[str, object]]] = []
        self.fail: Exception | None = None
        self.headers: list[Mapping[str, str] | None] = []

    async def call(
        self,
        target: OAuthTarget,
        tool: str,
        arguments: Mapping[str, object],
        *,
        service: str = "Atlassian",
        aliases: Mapping[str, Sequence[str]] | None = None,
        text_ok: bool = False,
        headers: Mapping[str, str] | None = None,
    ) -> object:
        if self.fail:
            raise self.fail
        self.headers.append(headers)
        self.calls.append((tool, arguments, {"service": service, "url": target.url}))
        return {"results": [{"name": "label-service"}]}


@pytest.fixture
def world() -> World:
    w = World()
    w.probe.outcome = ProbeOutcome(
        HealthStatus.CONNECTED,
        [
            McpTool("get_entity", "Entity"),
            McpTool("execute_nrql_query", "NRQL"),
            McpTool("create_dashboard", "Writes"),
            McpTool("list_dashboards", "Lists", read_only=True),
        ],
    )
    return w


def sources(world: World) -> IncidentSourcesHandler:
    return IncidentSourcesHandler(
        uow=world.uow,
        clock=world.clock,
        checks=world.checks,
        tokens=world.tokens,
        secrets=world.secrets,
    )


async def test_list_and_connect_add_read_only_oauth_servers(world: World) -> None:
    handler = sources(world)
    listed = {v.system: v for v in await handler.list()}
    assert set(listed) == {"newrelic", "incidentio", "slack"}
    assert all(v.server is None for v in listed.values())

    view = await handler.connect("newrelic")
    assert view.server is not None
    assert (view.server.url, view.server.read_only, view.server.oauth) == (
        "https://mcp.newrelic.com/mcp/",
        True,
        True,
    )
    await world.check(view.server.id)
    tools = dict((await handler.list())[0].tools)
    assert tools["execute_nrql_query"] is True
    assert tools["list_change_events"] is False  # the server doesn't list it


async def test_incident_io_connects_with_an_api_key_in_the_keychain(world: World) -> None:
    handler = sources(world)
    with pytest.raises(InvalidValue, match="needs an API key"):
        await handler.connect("incidentio")
    with pytest.raises(InvalidValue, match="no spaces"):
        await handler.connect("incidentio", api_key="two words")
    with pytest.raises(InvalidValue, match="doesn't take an API key"):
        await handler.connect("newrelic", api_key="k")
    view = await handler.connect("incidentio", api_key=" inc_key1 ")
    assert view.auth == "api_key"
    assert view.server is not None
    assert (view.server.url, view.server.read_only, view.server.oauth) == (
        "https://mcp.incident.io/mcp",
        True,
        False,
    )
    assert view.server.header_names == ["Authorization"]
    stored = list(world.secrets.items.values())
    assert [dict(x.headers) for x in stored] == [{"Authorization": "Bearer inc_key1"}]
    # connecting again without a key keeps it; a new key replaces it
    await handler.connect("incidentio")
    await handler.connect("incidentio", api_key="inc_key2")
    assert [dict(x.headers) for x in world.secrets.items.values()] == [
        {"Authorization": "Bearer inc_key2"}
    ]

    caller = Caller()
    reader = McpReaderService(uow=world.uow, caller=caller, secrets=world.secrets)
    await world.check(view.server.id)
    await reader.read("incidentio", "get_entity", {})
    assert caller.headers == [{"Authorization": "Bearer inc_key2"}]
    world.secrets.items.clear()
    with pytest.raises(McpSourceUnavailable, match="key isn't in the Keychain"):
        await reader.read("incidentio", "get_entity", {})


async def test_slack_needs_a_client_and_keeps_the_secret(world: World) -> None:
    handler = sources(world)
    with pytest.raises(InvalidValue, match="client ID"):
        await handler.connect("slack")
    view = await handler.connect("slack", client_id=" 123.456 ", client_secret="s3cret")
    assert view.server is not None
    assert view.server.oauth_client_id == "123.456"
    assert view.redirect_uri == "http://127.0.0.1:53682/callback"
    assert list(world.tokens.secrets.values()) == ["s3cret"]
    # connecting again keeps the client id
    again = await handler.connect("slack")
    assert again.server is not None
    assert again.server.oauth_client_id == "123.456"


async def test_connect_adopts_an_existing_new_relic_server(world: World) -> None:
    existing = await world.add(
        linear(name="nr", transport="http", command=None, args=[], env=[],
               url="https://mcp.newrelic.com/mcp/")
    )  # fmt: skip
    view = await sources(world).connect("newrelic")
    assert view.server is not None
    assert (view.server.id, view.server.name, view.server.read_only) == (existing.id, "nr", True)


async def test_the_reader_calls_only_tools_that_read(world: World) -> None:
    caller = Caller()
    reader = McpReaderService(uow=world.uow, caller=caller, secrets=world.secrets)
    with pytest.raises(McpSourceUnavailable) as missing:
        await reader.read("newrelic", "get_entity", {"guid": "x"})
    assert missing.value.not_connected
    assert not await reader.connected("newrelic")

    view = await sources(world).connect("newrelic")
    assert view.server is not None
    await world.check(view.server.id)
    assert await reader.connected("newrelic")

    answer = await reader.read("newrelic", "execute_nrql_query", {"query": "SELECT 1"})
    assert answer == {"results": [{"name": "label-service"}]}
    await reader.read("newrelic", "list_dashboards", {})  # marked read-only by the server
    assert [c[0] for c in caller.calls] == ["execute_nrql_query", "list_dashboards"]
    assert caller.calls[0][2] == {"service": "New Relic", "url": "https://mcp.newrelic.com/mcp/"}

    with pytest.raises(McpToolRefused, match="only reads"):
        await reader.read("newrelic", "create_dashboard", {})
    with pytest.raises(McpToolRefused, match="no tool"):
        await reader.read("newrelic", "delete_everything", {})
    caller.fail = JiraNotConnected("sign in to New Relic again in Settings → Integrations")
    with pytest.raises(McpSourceUnavailable, match="sign in"):
        await reader.read("newrelic", "get_entity", {"guid": "x"})


async def test_arguments_take_the_names_the_tool_uses() -> None:
    class Client:
        async def list_tools(self) -> SimpleNamespace:
            schema: dict[str, object] = {"properties": {"entityGuid": {}, "nrql": {}, "limit": {}}}
            return SimpleNamespace(tools=[SimpleNamespace(name="t", input_schema=schema)])

    fitted = await _fit(
        Client(),  # type: ignore[arg-type]
        "t",
        {"guid": "G", "query": "SELECT 1", "limit": 1, "unknown": 2},
        {"guid": ("entity_guid", "entityGuid"), "query": ("nrql",)},
    )
    assert fitted == {"entityGuid": "G", "nrql": "SELECT 1", "limit": 1}
    with pytest.raises(McpToolError, match="no tool"):
        await _fit(Client(), "other", {}, {})  # type: ignore[arg-type]


def test_a_source_url_can_change() -> None:
    sources = with_urls({"newrelic": "http://127.0.0.1:5000/mcp", "slack": "", "nope": "x"})
    assert sources["newrelic"].url == "http://127.0.0.1:5000/mcp"
    assert sources["newrelic"].hosts == ("newrelic.com",)  # only that exact URL is adopted
    assert sources["slack"].url == "https://mcp.slack.com/mcp"
    assert "nope" not in sources


def test_a_changed_url_adopts_only_that_server() -> None:
    spec = with_urls({"newrelic": "http://127.0.0.1:5000/mcp"})["newrelic"]

    def at(url: str) -> McpConnection:
        return SimpleNamespace(spec=SimpleNamespace(endpoint=SimpleNamespace(url=url)))  # type: ignore[return-value]

    assert _is_source(at("http://127.0.0.1:5000/mcp/"), spec)
    assert _is_source(at("https://mcp.newrelic.com/mcp/"), spec)
    assert not _is_source(at("http://127.0.0.1:6000/mcp"), spec)  # another local server
