"""MCP hub end to end (specs/04 §6, M2-D12, M2-D13, SEC-NFR-02): add, check against a real
stdio server, import from Claude Code's config, use the servers in a run."""

import json
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import httpx
import keyring
import pytest
from fastapi import FastAPI
from sqlalchemy import text

from tests.integration.platform.test_agent_runs import (
    client_for,
    log_kinds,
    make_settings,
    wait_status,
)
from tests.unit.platform.agents.test_claude_access import MemoryKeyring
from work_assistant.app.main import create_app
from work_assistant.shared_kernel.infrastructure.db import Database

SERVERS = "/api/v1/integrations/mcp-servers"
FIXTURE = str(Path(__file__).parents[2] / "support" / "mcp_fixture_server.py")

USES_FIXTURE = """
id: uses-fixture
name: Uses the fixture server
runtime: scripted
prompt: "{{ instructions }}"
mcp_servers: [fixture, missing]
script:
  - delay: 0
  - tool: mcp__fixture__get_time
    input: {}
    result: "noon"
  - summary: "Read the time"
"""


@pytest.fixture
def keychain() -> Iterator[MemoryKeyring]:
    previous = keyring.get_keyring()
    memory = MemoryKeyring()
    keyring.set_keyring(memory)
    yield memory
    keyring.set_keyring(previous)


@pytest.fixture
def claude_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "claude"
    home.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    return home


@pytest.fixture
async def app(
    db: Database, migrated: str, tmp_path: Path, keychain: MemoryKeyring, claude_home: Path
) -> AsyncIterator[FastAPI]:
    settings = make_settings(migrated, tmp_path)
    (tmp_path / "agents" / "uses-fixture.yaml").write_text(USES_FIXTURE)
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(app) as c:
        yield c


async def add_fixture(client: httpx.AsyncClient, **extra: Any) -> dict[str, Any]:
    body = {
        "name": "fixture",
        "transport": "stdio",
        "command": sys.executable,
        "args": [FIXTURE],
        "env": [{"name": "FIXTURE_TOKEN", "value": "secret"}],
        **extra,
    }
    response = await client.post(SERVERS, json=body)
    assert response.status_code == 201, response.text
    added: dict[str, Any] = response.json()
    return added


async def check(client: httpx.AsyncClient, server_id: str) -> dict[str, Any]:
    response = await client.post(f"{SERVERS}/{server_id}:check")
    assert response.status_code == 200, response.text
    checked: dict[str, Any] = response.json()
    return checked


async def test_a_stdio_server_connects_and_lists_its_tools_with_its_secrets(
    client: httpx.AsyncClient,
) -> None:
    added = await add_fixture(client)
    assert added["env_names"] == ["FIXTURE_TOKEN"]
    assert "secret" not in json.dumps(added)

    checked = await check(client, added["id"])

    assert checked["status"] == "connected", checked["error"]
    tools = {t["name"]: t["read_only"] for t in checked["tools"]}
    assert tools == {"get_time": True, "add_note": False, "private_action": False}


async def test_sec_nfr_02_secret_values_are_only_in_the_keychain(
    client: httpx.AsyncClient, db: Database, keychain: MemoryKeyring
) -> None:
    added = await add_fixture(client)
    async with db.engine.connect() as connection:
        row = (
            (await connection.execute(text("select * from integrations.mcp_connections")))
            .mappings()
            .one()
        )
    assert "secret" not in json.dumps({k: str(v) for k, v in row.items()})
    assert json.loads(keychain.items[("Work Assistant", f"mcp:{added['id']}")]) == {
        "env": {"FIXTURE_TOKEN": "secret"},
        "headers": {},
    }

    await client.delete(f"{SERVERS}/{added['id']}")
    assert keychain.items == {}


async def test_a_command_that_does_not_exist_fails_with_a_hint(client: httpx.AsyncClient) -> None:
    added = await add_fixture(client, command="no-such-mcp-command", args=[], env=[])
    checked = await check(client, added["id"])
    assert checked["status"] == "failed"
    assert "not found" in checked["error"]


async def test_editing_keeps_secrets_and_turning_off_removes_it_from_runs(
    client: httpx.AsyncClient,
) -> None:
    added = await add_fixture(client)
    edited = (
        await client.patch(
            f"{SERVERS}/{added['id']}",
            json={"env": [{"name": "FIXTURE_TOKEN"}]},
            headers={"If-Match": str(added["version"])},
        )
    ).json()
    assert edited["status"] == "unknown"
    assert (await check(client, added["id"]))["status"] == "connected"

    stale = await client.patch(
        f"{SERVERS}/{added['id']}",
        json={"enabled": False},
        headers={"If-Match": str(added["version"])},
    )
    assert stale.status_code == 412


async def test_m2_d12_import_from_claude_code(
    client: httpx.AsyncClient, claude_home: Path, tmp_path: Path
) -> None:
    (claude_home / ".claude.json").write_text(
        json.dumps(
            {
                "mcpServers": {
                    "Fixture": {
                        "command": sys.executable,
                        "args": [FIXTURE],
                        "env": {"FIXTURE_TOKEN": "secret"},
                    },
                    "newrelic": {"type": "http", "url": "https://mcp.newrelic.com/mcp/"},
                }
            }
        )
    )
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".mcp.json").write_text(
        json.dumps({"mcpServers": {"bad": {"command": "x", "env": {"K": "${NOT_SET_ANYWHERE}"}}}})
    )

    preview = (await client.get(f"{SERVERS}/import-preview", params={"repo": str(repo)})).json()
    by_name = {c["original_name"]: c for c in preview}
    assert by_name["Fixture"]["name"] == "fixture"
    assert by_name["Fixture"]["scope"] == "user"
    assert by_name["Fixture"]["env_names"] == ["FIXTURE_TOKEN"]
    assert "secret" not in json.dumps(preview)
    assert by_name["bad"]["scope"] == "project"
    assert by_name["bad"]["problems"]

    response = await client.post(
        f"{SERVERS}:import", json={"items": [{"key": by_name["Fixture"]["key"]}]}
    )
    assert response.status_code == 200, response.text
    (imported,) = response.json()
    assert imported["source"] == "claude_code_user"
    assert (await check(client, imported["id"]))["status"] == "connected"

    again = (await client.get(f"{SERVERS}/import-preview")).json()
    assert {c["original_name"]: c["existing_id"] for c in again}["Fixture"] == imported["id"]

    no_repo = await client.get(f"{SERVERS}/import-preview", params={"repo": str(tmp_path)})
    assert no_repo.status_code == 422


async def test_m2_d13_a_run_gets_its_servers_and_read_only_tools_need_no_approval(
    client: httpx.AsyncClient,
) -> None:
    added = await add_fixture(client)
    await check(client, added["id"])

    response = await client.post(
        "/api/v1/agents/runs", json={"profile": "uses-fixture", "instructions": "What time is it?"}
    )
    assert response.status_code == 201, response.text
    started = response.json()
    assert started["mcp_servers"] == ["fixture", "missing"]

    finished = await wait_status(client, started["id"], "succeeded")
    assert finished["approvals"] == []  # get_time is read-only
    warnings = [p["message"] for k, p in await log_kinds(client, started["id"]) if k == "warning"]
    assert warnings == [
        "Working without the missing MCP server: not set up in Settings → Integrations."
    ]


async def test_the_run_form_can_choose_other_servers(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/agents/runs",
        json={"profile": "uses-fixture", "instructions": "x", "mcp_servers": []},
    )
    assert response.json()["mcp_servers"] == []
