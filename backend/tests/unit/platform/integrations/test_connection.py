"""McpConnection rules (specs/04 §6, SEC-NFR-02)."""

from datetime import UTC, datetime

import pytest

from work_assistant.platform.integrations.domain.connection import (
    ConnectionAdded,
    ConnectionChecked,
    ConnectionSpec,
    Endpoint,
    HealthStatus,
    McpConnection,
    McpTool,
    OAuthSettings,
    Source,
    Transport,
    looks_like_credential,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue

NOW = datetime(2026, 12, 9, 22, 0, tzinfo=UTC)
STDIO = Endpoint(Transport.STDIO, command="npx", args=("-y", "@acme/mcp"))
REMOTE = Endpoint(Transport.HTTP, url="https://mcp.newrelic.com/mcp/")


def connection(endpoint: Endpoint = REMOTE, **spec: object) -> McpConnection:
    return McpConnection.add(
        ConnectionSpec(name="newrelic", endpoint=endpoint, **spec),  # type: ignore[arg-type]
        source=Source(),
        at=NOW,
    )


@pytest.mark.parametrize("name", ["newrelic", "new-relic", "gh_2", "a"])
def test_valid_names(name: str) -> None:
    assert ConnectionSpec(name=name, endpoint=STDIO).name == name


@pytest.mark.parametrize("name", ["", "New Relic", "-x", "a" * 41, "x/y"])
def test_invalid_names(name: str) -> None:
    with pytest.raises(InvalidValue):
        ConnectionSpec(name=name, endpoint=STDIO)


def test_stdio_needs_a_command_and_no_url() -> None:
    with pytest.raises(InvalidValue, match="command"):
        Endpoint(Transport.STDIO)
    with pytest.raises(InvalidValue, match="URL"):
        Endpoint(Transport.STDIO, command="x", url="https://x")


@pytest.mark.parametrize(
    "url", ["https://mcp.example.com/mcp", "http://127.0.0.1:8080/mcp", "http://localhost/mcp"]
)
def test_remote_urls_are_https_or_local(url: str) -> None:
    assert Endpoint(Transport.HTTP, url=url).url == url


@pytest.mark.parametrize("url", ["http://mcp.example.com/mcp", "ftp://x", "", "mcp.example.com"])
def test_remote_urls_must_be_https(url: str) -> None:
    with pytest.raises(InvalidValue):
        Endpoint(Transport.HTTP, url=url)


@pytest.mark.parametrize(
    "value",
    [
        "NRAK-ABCDEFG",
        "api-key: NRAK-1",
        "--token=abc",
        "Bearer eyJhbGciOi",
        "ghp_abcdefghijkl",
        "sk-ant-oat01-xxxxxxxx",
    ],
)
def test_sec_nfr_02_credentials_in_arguments_or_urls_are_refused(value: str) -> None:
    assert looks_like_credential(value)
    with pytest.raises(InvalidValue, match="Keychain"):
        Endpoint(Transport.STDIO, command="npx", args=("mcp-remote", "--header", value))


def test_ordinary_arguments_are_not_credentials() -> None:
    for value in ("-y", "@modelcontextprotocol/server-github", "--token-file", "stdio"):
        assert not looks_like_credential(value)


def test_secret_names_are_sorted_and_unique() -> None:
    spec = ConnectionSpec(name="x", endpoint=STDIO, env_names=("B", "A"))
    assert spec.env_names == ("A", "B")
    with pytest.raises(InvalidValue, match="unique"):
        ConnectionSpec(name="x", endpoint=REMOTE, header_names=("Api-Key", "api-key"))


def test_headers_and_oauth_are_only_for_remote_servers() -> None:
    with pytest.raises(InvalidValue, match="headers"):
        ConnectionSpec(name="x", endpoint=STDIO, header_names=("Api-Key",))
    with pytest.raises(InvalidValue, match="OAuth"):
        ConnectionSpec(name="x", endpoint=STDIO, oauth=OAuthSettings(True))


def test_adding_records_an_event_and_starts_unchecked() -> None:
    c = connection()
    assert c.health.status is HealthStatus.UNKNOWN
    assert c.enabled
    assert [type(e) for e in c.pull_events()] == [ConnectionAdded]
    assert not c.usable


def test_a_check_keeps_tools_only_when_connected() -> None:
    c = connection()
    c.record_check(
        HealthStatus.CONNECTED, at=NOW, tools=[McpTool("run_nrql_query", "NRQL", read_only=True)]
    )
    assert c.usable
    assert c.health.tools[0].read_only
    c.record_check(HealthStatus.FAILED, at=NOW, tools=[McpTool("x")], error="  boom \n again ")
    assert c.health.tools == ()
    assert c.health.error == "boom again"
    events = c.pull_events()
    assert isinstance(events[-1], ConnectionChecked)
    assert events[-1].status == "failed"


def test_a_401_marks_the_server_as_using_sign_in() -> None:
    c = connection()
    c.record_check(HealthStatus.NEEDS_SIGN_IN, at=NOW)
    assert c.spec.oauth.enabled
    assert not c.usable


def test_local_servers_never_need_sign_in() -> None:
    with pytest.raises(InvalidValue):
        connection(STDIO).record_check(HealthStatus.NEEDS_SIGN_IN, at=NOW)


def test_changing_the_settings_forgets_the_last_check() -> None:
    c = connection()
    c.record_check(HealthStatus.CONNECTED, at=NOW, tools=[McpTool("a")])
    c.change(ConnectionSpec(name="nr", endpoint=REMOTE), at=NOW)
    assert c.name == "nr"
    assert c.health.status is HealthStatus.UNKNOWN


def test_a_disabled_server_is_not_usable() -> None:
    c = connection()
    c.record_check(HealthStatus.CONNECTED, at=NOW)
    c.set_enabled(False, at=NOW)
    assert not c.usable


def test_a_gh_token_is_only_for_streamable_http_and_not_with_oauth() -> None:
    from work_assistant.platform.integrations.domain.connection import TokenSource  # noqa: PLC0415

    spec = ConnectionSpec(name="github", endpoint=REMOTE, token_source=TokenSource.GH)
    assert spec.token_source is TokenSource.GH
    with pytest.raises(InvalidValue, match="streamable HTTP"):
        ConnectionSpec(name="x", endpoint=STDIO, token_source=TokenSource.GH)
    with pytest.raises(InvalidValue, match="not both"):
        ConnectionSpec(
            name="x", endpoint=REMOTE, token_source=TokenSource.GH, oauth=OAuthSettings(True)
        )


def test_a_gh_server_answering_401_is_not_switched_to_oauth() -> None:
    from work_assistant.platform.integrations.domain.connection import TokenSource  # noqa: PLC0415

    c = McpConnection.add(
        ConnectionSpec(name="github", endpoint=REMOTE, token_source=TokenSource.GH),
        source=Source(),
        at=NOW,
    )
    c.record_check(HealthStatus.NEEDS_SIGN_IN, at=NOW)
    assert not c.spec.oauth.enabled
    assert c.proxied


def test_m2_d17_read_only_servers_block_their_known_write_tools() -> None:
    c = McpConnection.add(
        ConnectionSpec(name="atlassian", endpoint=REMOTE, read_only=True),
        source=Source(),
        at=NOW,
    )
    c.record_check(
        HealthStatus.CONNECTED,
        at=NOW,
        tools=[McpTool("getJiraIssue"), McpTool("createJiraIssue"), McpTool("odd", read_only=True)],
    )
    assert c.blocked_tools == ("createJiraIssue",)
    assert c.proxied
    with pytest.raises(InvalidValue, match="read-only"):
        ConnectionSpec(name="x", endpoint=STDIO, read_only=True)
