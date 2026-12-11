"""The app's own MCP server (S2.8, 04 §7, TOD-FR-09, M2-D18): HTTP with the stable token,
the tools of todos / performance / activity, and the stdio bridge."""

import asyncio
import contextlib
import json
import os
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import httpx
import httpx2
import keyring
import pytest
import uvicorn
from fastapi import FastAPI
from mcp import Client, types
from mcp.client.streamable_http import streamable_http_client

from tests.conftest import TEST_TOKEN
from tests.integration.platform.test_agent_runs import make_settings
from tests.support.fake_oauth_mcp import free_port
from tests.unit.platform.agents.test_claude_access import MemoryKeyring
from work_assistant.platform.mcp_server.infrastructure.keychain import (
    KEYCHAIN_SERVICE,
    TOKEN_ACCOUNT,
)
from work_assistant.platform.mcp_server.infrastructure.stdio_bridge import (
    NOT_RUNNING,
    StdioBridge,
)
from work_assistant.shared_kernel.infrastructure.db import Database

TOOLS = {"activity_log", "goals_list", "todos_add", "todos_complete", "todos_list"}


@pytest.fixture
def keychain() -> Iterator[MemoryKeyring]:
    previous = keyring.get_keyring()
    memory = MemoryKeyring()
    keyring.set_keyring(memory)
    yield memory
    keyring.set_keyring(previous)


@pytest.fixture
async def served(
    db: Database, migrated: str, tmp_path: Path, keychain: MemoryKeyring
) -> AsyncIterator[tuple[FastAPI, int]]:
    from work_assistant.app.main import create_app  # noqa: PLC0415

    port = free_port()
    application = create_app(make_settings(migrated, tmp_path, port=port))
    server = uvicorn.Server(
        uvicorn.Config(application, host="127.0.0.1", port=port, log_level="warning")
    )
    task = asyncio.create_task(server.serve())
    while not server.started:
        if task.done():
            task.result()
        await asyncio.sleep(0.02)
    try:
        yield application, port
    finally:
        server.should_exit = True
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait_for(task, 10)


@pytest.fixture
async def api(served: tuple[FastAPI, int]) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        base_url=f"http://127.0.0.1:{served[1]}",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        timeout=30,
    ) as c:
        yield c


def mcp_url(port: int) -> str:
    return f"http://127.0.0.1:{port}/api/v1/mcp_server/mcp"


async def token_of(api: httpx.AsyncClient) -> str:
    commands = (await api.post("/api/v1/mcp_server:claude-code-commands")).json()
    return str(commands["http"].split("Bearer ")[1].rstrip('"'))


@contextlib.asynccontextmanager
async def mcp_client(port: int, token: str) -> AsyncIterator[Client]:
    http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30)
    async with http, Client(streamable_http_client(mcp_url(port), http_client=http)) as client:
        yield client


def text(result: Any) -> str:
    [content] = result.content
    assert isinstance(content, types.TextContent)
    return content.text


def data(result: Any) -> Any:
    assert not result.is_error, result.content
    return result.structured_content


async def test_status_and_claude_code_commands(
    api: httpx.AsyncClient, served: tuple[FastAPI, int], keychain: MemoryKeyring
) -> None:
    status = (await api.get("/api/v1/mcp_server")).json()
    assert status["url"] == mcp_url(served[1])
    assert {t["name"] for t in status["tools"]} == TOOLS
    assert "Bearer" not in status["stdio_command"]
    assert status["stdio_command"].endswith(" mcp")

    commands = (await api.post("/api/v1/mcp_server:claude-code-commands")).json()
    token = keychain.items[(KEYCHAIN_SERVICE, TOKEN_ACCOUNT)]
    assert commands["http"] == (
        f"claude mcp add --scope user --transport http work-assistant {mcp_url(served[1])}"
        f' --header "Authorization: Bearer {token}"'
    )
    assert await token_of(api) == token  # stable


async def test_tod_fr_09_tools_over_http(
    api: httpx.AsyncClient, served: tuple[FastAPI, int]
) -> None:
    async with mcp_client(served[1], await token_of(api)) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert set(tools) == TOOLS
        read_only = {n: t.annotations and t.annotations.read_only_hint for n, t in tools.items()}
        assert read_only["todos_list"] is True
        assert read_only["todos_add"] is False

        added = data(await client.call_tool("todos_add", {"text": "Review CET-88 !high @tomorrow"}))
        assert added["title"] == "Review CET-88"
        assert added["priority"] == "high"
        assert added["links"] == ["https://shippo.atlassian.net/browse/CET-88"]

        upcoming = data(await client.call_tool("todos_list", {"view": "upcoming"}))
        assert [t["id"] for t in upcoming["todos"]] == [added["id"]]

        done = data(await client.call_tool("todos_complete", {"todo": "cet-88"}))
        assert done["status"] == "done"

        missing = await client.call_tool("todos_complete", {"todo": "nothing like this"})
        assert missing.is_error
        assert "no open todo matches" in text(missing)

        invalid = await client.call_tool("todos_list", {"view": "someday"})
        assert invalid.is_error
        assert "invalid arguments for todos_list" in text(invalid)

        logged = data(
            await client.call_tool(
                "activity_log", {"summary": "Pair session with Ana", "link": "https://x.io/1"}
            )
        )
        assert logged["kind"] == "activity.manual"

        goals = data(await client.call_tool("goals_list", {}))
        assert goals == {"goals": []}

    todo = (await api.get(f"/api/v1/todos/{added['id']}")).json()
    assert todo["source"] == "mcp"
    for _ in range(100):  # the activity log is fed by events after commit
        entries = (await api.get("/api/v1/activity")).json()["items"]
        if len(entries) >= 3:
            break
        await asyncio.sleep(0.05)
    by_kind = {e["kind"]: e for e in entries}
    assert by_kind["activity.manual"]["metadata"] == {"link": "https://x.io/1", "source": "mcp"}
    assert by_kind["todos.todo_added"]["metadata"] == {"source": "mcp"}


async def test_a_wrong_or_regenerated_token_is_refused(
    api: httpx.AsyncClient, served: tuple[FastAPI, int]
) -> None:
    port = served[1]
    old = await token_of(api)
    async with httpx.AsyncClient() as http:
        for headers in (
            {},
            {"Authorization": "Bearer nope"},
            {"Authorization": f"Bearer {TEST_TOKEN}"},
        ):
            response = await http.post(mcp_url(port), json={}, headers=headers)
            assert response.status_code == 401

    regenerated = (await api.post("/api/v1/mcp_server/token:regenerate")).json()
    new = regenerated["http"].split("Bearer ")[1].rstrip('"')
    assert new != old
    async with httpx.AsyncClient() as http:
        response = await http.post(
            mcp_url(port), json={}, headers={"Authorization": f"Bearer {old}"}
        )
        assert response.status_code == 401
    async with mcp_client(port, new) as client:
        assert {t.name for t in (await client.list_tools()).tools} == TOOLS


def rpc(request_id: int | None, method: str, params: dict[str, Any] | None = None) -> bytes:
    message: dict[str, Any] = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if request_id is not None:
        message["id"] = request_id
    return json.dumps(message).encode()


INITIALIZE = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "claude-code", "version": "2"},
}


async def test_the_stdio_bridge_forwards_to_the_running_app(
    api: httpx.AsyncClient, served: tuple[FastAPI, int]
) -> None:
    token = await token_of(api)
    bridge = StdioBridge(mcp_url(served[1]), lambda: token)
    try:
        [init] = await bridge.forward(rpc(1, "initialize", INITIALIZE))
        assert init["result"]["serverInfo"]["name"] == "work-assistant"
        assert await bridge.forward(rpc(None, "notifications/initialized")) == []
        [listed] = await bridge.forward(rpc(2, "tools/list"))
        assert {t["name"] for t in listed["result"]["tools"]} == TOOLS
        [called] = await bridge.forward(
            rpc(3, "tools/call", {"name": "todos_add", "arguments": {"text": "From stdio"}})
        )
        assert called["result"]["structuredContent"]["title"] == "From stdio"
    finally:
        await bridge.aclose()


async def test_the_stdio_bridge_says_when_the_app_is_not_running() -> None:
    bridge = StdioBridge(mcp_url(free_port()), lambda: "token")
    try:
        [answer] = await bridge.forward(rpc(7, "tools/list"))
    finally:
        await bridge.aclose()
    assert answer == {"jsonrpc": "2.0", "id": 7, "error": {"code": -32000, "message": NOT_RUNNING}}


async def test_work_assistant_server_mcp_runs_the_bridge(
    api: httpx.AsyncClient, served: tuple[FastAPI, int], tmp_path: Path
) -> None:
    """The real command, with a file keyring the child process can read too."""
    from keyrings.alt.file import PlaintextKeyring  # type: ignore[import-untyped]  # noqa: PLC0415

    file_keyring = PlaintextKeyring()
    file_keyring.file_path = str(tmp_path / "keyring.cfg")
    file_keyring.set_password(KEYCHAIN_SERVICE, TOKEN_ACCOUNT, await token_of(api))
    script = (
        "import keyring, sys\n"
        "from keyrings.alt.file import PlaintextKeyring\n"
        "k = PlaintextKeyring(); k.file_path = sys.argv[1]; keyring.set_keyring(k)\n"
        "from work_assistant.app.cli import main\n"
        "main(['mcp'])\n"
    )
    lines = b"\n".join(
        [
            rpc(1, "initialize", INITIALIZE),
            rpc(None, "notifications/initialized"),
            rpc(2, "tools/list"),
        ]
    )
    result = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-c", script, file_keyring.file_path],
        input=lines + b"\n",
        capture_output=True,
        timeout=60,
        env={**os.environ, "WA_PORT": str(served[1])},
        check=True,
    )
    answers = [json.loads(line) for line in result.stdout.splitlines()]
    assert [a["id"] for a in answers] == [1, 2]
    assert {t["name"] for t in answers[1]["result"]["tools"]} == TOOLS
