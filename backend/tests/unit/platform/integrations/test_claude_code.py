"""Reading Claude Code's MCP config (M2-D12)."""

from work_assistant.platform.integrations.domain.claude_code import (
    from_claude_json,
    from_mcp_json,
    slug,
)
from work_assistant.platform.integrations.domain.connection import SourceKind, Transport

CLAUDE_JSON = {
    "numStartups": 12,
    "mcpServers": {
        "newrelic": {"type": "http", "url": "https://mcp.newrelic.com/mcp/"},
        "Linear Tasks": {
            "type": "stdio",
            "command": "npx",
            "args": ["-y", "linear-mcp"],
            "env": {"LINEAR_API_KEY": "${LINEAR_KEY}", "REGION": "${REGION:-us}"},
        },
        "sentry": {
            "type": "http",
            "url": "https://mcp.sentry.dev/mcp",
            "oauth": {"clientId": "abc123", "callbackPort": 8080},
        },
        "weird": {"type": "websocket", "url": "wss://x"},
    },
    "projects": {
        "/Users/cintia/dev/projects/api": {
            "mcpServers": {
                "db": {"command": "pg-mcp", "env": {"DATABASE_URL": "${DB_URL}"}},
            }
        },
        "/Users/cintia/dev/projects/web": {"allowedTools": []},
    },
}
ENV = {"LINEAR_KEY": "lin_123"}


def by_name(candidates: list) -> dict:  # type: ignore[type-arg]
    return {c.source.name: c for c in candidates}


def test_user_scope_servers_are_read_with_env_expansion() -> None:
    found = by_name(from_claude_json(CLAUDE_JSON, ENV))
    linear = found["Linear Tasks"]
    assert linear.name == "linear-tasks"
    assert linear.transport is Transport.STDIO
    assert (linear.command, linear.args) == ("npx", ("-y", "linear-mcp"))
    assert linear.env == {"LINEAR_API_KEY": "lin_123", "REGION": "us"}
    assert linear.importable
    assert linear.source.kind is SourceKind.CLAUDE_CODE_USER


def test_remote_servers_and_their_oauth_settings() -> None:
    found = by_name(from_claude_json(CLAUDE_JSON, ENV))
    assert found["newrelic"].transport is Transport.HTTP
    assert found["newrelic"].url == "https://mcp.newrelic.com/mcp/"
    assert not found["newrelic"].oauth  # decided by the check (401 → sign-in)
    assert found["sentry"].oauth
    assert found["sentry"].oauth_client_id == "abc123"


def test_local_scope_servers_carry_their_project() -> None:
    found = by_name(from_claude_json(CLAUDE_JSON, ENV))
    db = found["db"]
    assert db.source.kind is SourceKind.CLAUDE_CODE_LOCAL
    assert db.source.path == "/Users/cintia/dev/projects/api"
    assert db.problems == ("it needs $DB_URL, which isn't set",)


def test_unsupported_transports_are_reported_not_dropped() -> None:
    found = by_name(from_claude_json(CLAUDE_JSON, ENV))
    assert not found["weird"].importable
    assert "transport" in found["weird"].problems[0]


def test_a_repos_mcp_json() -> None:
    data = {
        "mcpServers": {
            "github": {
                "type": "http",
                "url": "https://api.githubcopilot.com/mcp/",
                "headers": {"Authorization": "Bearer ${GH}"},
            }
        }
    }
    (gh,) = from_mcp_json(data, {"GH": "gho_x"}, repo="/repo")
    assert gh.source.kind is SourceKind.MCP_JSON
    assert gh.source.path == "/repo"
    assert gh.headers == {"Authorization": "Bearer gho_x"}
    assert gh.key == "mcp_json:/repo:github"


def test_credentials_in_arguments_are_a_problem() -> None:
    data = {
        "mcpServers": {
            "nr": {"command": "npx", "args": ["mcp-remote", "--header", "api-key: NRAK-123"]}
        }
    }
    (nr,) = from_mcp_json(data, {}, repo="/repo")
    assert any("Keychain" in p for p in nr.problems)


def test_headers_helper_is_not_supported() -> None:
    data = {
        "mcpServers": {
            "x": {"type": "http", "url": "https://x.dev/mcp", "headersHelper": "get-token.sh"}
        }
    }
    (x,) = from_mcp_json(data, {}, repo="/repo")
    assert "headersHelper" in x.problems[0]


def test_missing_or_odd_sections_are_ignored() -> None:
    assert from_claude_json({}, {}) == []
    assert from_claude_json({"mcpServers": [], "projects": "x"}, {}) == []


def test_slugs() -> None:
    assert slug("New Relic") == "new-relic"
    assert slug("  --GitHub!! ") == "github"
    assert slug("???") == "server"
