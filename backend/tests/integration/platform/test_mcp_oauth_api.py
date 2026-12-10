"""MCP sign-in and the local proxy through the running app (M2-D11, M2-D14, M2-D15): the app
is served on a real port, the fake server plays New Relic, an HTTP client plays the browser,
and the MCP SDK's client plays the agent going through the proxy."""

import asyncio
import contextlib
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import httpx
import httpx2
import keyring
import pytest
import uvicorn
from fastapi import FastAPI
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tests.conftest import TEST_TOKEN
from tests.integration.platform.test_agent_runs import make_settings, wait_status
from tests.support.fake_oauth_mcp import FakeOAuthState, free_port, running_fake_oauth_mcp
from tests.unit.platform.agents.test_claude_access import MemoryKeyring
from work_assistant.app.main import create_app
from work_assistant.platform.integrations.api import MCP_SERVERS, McpServers
from work_assistant.shared_kernel.infrastructure.db import Database

SERVERS = "/api/v1/integrations/mcp-servers"


@pytest.fixture
def keychain() -> Iterator[MemoryKeyring]:
    previous = keyring.get_keyring()
    memory = MemoryKeyring()
    keyring.set_keyring(memory)
    yield memory
    keyring.set_keyring(previous)


@pytest.fixture
def fake() -> Iterator[FakeOAuthState]:
    with running_fake_oauth_mcp() as state:
        yield state


@pytest.fixture
async def served(
    db: Database, migrated: str, tmp_path: Path, keychain: MemoryKeyring
) -> AsyncIterator[tuple[FastAPI, str]]:
    """The app on a real port (the proxy URLs it hands out point at it)."""
    port = free_port()
    application = create_app(make_settings(migrated, tmp_path, port=port))
    server = uvicorn.Server(
        uvicorn.Config(application, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
    )
    task = asyncio.create_task(server.serve())
    while not server.started:
        if task.done():
            task.result()
        await asyncio.sleep(0.02)
    try:
        yield application, f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait_for(task, 10)


@pytest.fixture
async def client(served: tuple[FastAPI, str]) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        base_url=served[1], headers={"Authorization": f"Bearer {TEST_TOKEN}"}, timeout=30
    ) as c:
        yield c


def facade(served: tuple[FastAPI, str]) -> McpServers:
    return served[0].state.application.core.facades().get(MCP_SERVERS)  # type: ignore[no-any-return]


async def wait_for(client: httpx.AsyncClient, server_id: str, status: str) -> dict[str, Any]:
    for _ in range(200):
        item: dict[str, Any] = next(
            s for s in (await client.get(SERVERS)).json() if s["id"] == server_id
        )
        if item["status"] == status:
            return item
        await asyncio.sleep(0.05)
    raise AssertionError(f"{server_id} never became {status}: {item}")


async def signed_in_server(client: httpx.AsyncClient, fake: FakeOAuthState) -> dict[str, Any]:
    added = (
        await client.post(
            SERVERS, json={"name": "newrelic", "transport": "http", "url": f"{fake.base_url}/mcp"}
        )
    ).json()
    checked = (await client.post(f"{SERVERS}/{added['id']}:check")).json()
    assert checked["status"] == "needs_sign_in"
    assert checked["oauth"]

    started = await client.post(f"{SERVERS}/{added['id']}:sign-in")
    assert started.status_code == 200, started.text
    url = started.json()["authorization_url"]
    async with httpx.AsyncClient(follow_redirects=True) as browser:
        page = await browser.get(url)
    assert "Signed in to Work Assistant" in page.text
    return await wait_for(client, added["id"], "connected")


async def test_m2_d11_sign_in_through_the_api(
    client: httpx.AsyncClient, fake: FakeOAuthState
) -> None:
    server = await signed_in_server(client, fake)
    assert server["oauth_scopes"] == "observability:read offline_access"
    assert [t["name"] for t in server["tools"]] == ["run_nrql_query", "create_alert"]

    signed_out = (await client.post(f"{SERVERS}/{server['id']}:sign-out")).json()
    assert signed_out["status"] == "needs_sign_in"
    assert (await client.post(f"{SERVERS}/{server['id']}:check")).json()["status"] == (
        "needs_sign_in"
    )


async def test_a_cancelled_sign_in_says_so(client: httpx.AsyncClient, fake: FakeOAuthState) -> None:
    added = (
        await client.post(
            SERVERS, json={"name": "nr", "transport": "http", "url": f"{fake.base_url}/mcp"}
        )
    ).json()
    await wait_for(client, added["id"], "needs_sign_in")  # the check queued when added
    await client.post(f"{SERVERS}/{added['id']}:sign-in")
    cancelled = await client.post(f"{SERVERS}/{added['id']}:cancel-sign-in")
    assert cancelled.status_code == 204
    item = await wait_for(client, added["id"], "needs_sign_in")
    assert item["error"] == "sign-in cancelled"


async def test_local_servers_cannot_sign_in(client: httpx.AsyncClient) -> None:
    added = (
        await client.post(SERVERS, json={"name": "x", "transport": "stdio", "command": "true"})
    ).json()
    refused = await client.post(f"{SERVERS}/{added['id']}:sign-in")
    assert refused.status_code == 422


async def test_m2_d15_an_agent_uses_the_server_through_the_proxy_across_token_expiry(
    client: httpx.AsyncClient, fake: FakeOAuthState, served: tuple[FastAPI, str]
) -> None:
    fake.token_lifetime = 1
    await signed_in_server(client, fake)
    resolved = await facade(served).resolve(["newrelic"], "run-1")
    (server,) = resolved.servers
    assert server.url is not None
    assert server.url.startswith(f"{served[1]}/api/v1/integrations/mcp-proxy/")
    assert server.headers == {}  # no token for the agent

    fake.mcp_tokens.clear()
    async with (
        httpx2.AsyncClient(timeout=30) as http,  # no session token, no OAuth token
        Client(streamable_http_client(server.url, http_client=http)) as agent,
    ):
        first = await agent.call_tool("run_nrql_query", {"query": "SELECT count(*)"})
        await asyncio.sleep(1.2)  # the access token expires mid-session
        second = await agent.call_tool("run_nrql_query", {"query": "SELECT 1"})

    assert "42 rows" in str(first.content)
    assert "42 rows" in str(second.content)
    assert fake.refreshes >= 1
    assert all(token for token in fake.mcp_tokens)  # every call carried a token

    # The run ends: its URL stops working.
    await facade(served).release("run-1")
    async with httpx.AsyncClient() as anyone:
        gone = await anyone.post(server.url, json={})
    assert gone.status_code == 404


async def test_the_proxy_needs_a_valid_key_and_the_api_still_needs_the_session_token(
    served: tuple[FastAPI, str],
) -> None:
    async with httpx.AsyncClient(base_url=served[1]) as anyone:
        wrong_key = await anyone.post("/api/v1/integrations/mcp-proxy/wrong/newrelic")
        assert wrong_key.status_code == 404
        assert (await anyone.get(SERVERS)).status_code == 401


async def test_a_finished_run_closes_its_proxy_access(
    client: httpx.AsyncClient, fake: FakeOAuthState, served: tuple[FastAPI, str]
) -> None:
    await signed_in_server(client, fake)
    started = (
        await client.post(
            "/api/v1/agents/runs",
            json={"profile": "demo", "instructions": "x", "mcp_servers": ["newrelic"]},
        )
    ).json()
    await wait_status(client, started["id"], "waiting_approval")
    integrations = next(
        m for m in served[0].state.application.modules if m.module.name == "integrations"
    )
    proxy = integrations.container.proxy()
    assert started["id"] in proxy._key_of_run  # the run got a proxy URL
    await client.post(f"/api/v1/agents/runs/{started['id']}:cancel")
    await wait_status(client, started["id"], "cancelled")
    for _ in range(100):
        if started["id"] not in proxy._key_of_run:
            break
        await asyncio.sleep(0.05)
    assert started["id"] not in proxy._key_of_run
