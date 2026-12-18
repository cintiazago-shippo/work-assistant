"""Atlassian (S2.7): connect or adopt, sign in, the Jira gateway, and read-only runs through
the proxy (M2-D11, M2-D15, M2-D17) — against a fake Atlassian MCP server."""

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
from tests.integration.platform.test_agent_runs import make_settings
from tests.support.fake_atlassian import CALLS, last_month, running_fake_atlassian
from tests.support.fake_oauth_mcp import FakeOAuthState, free_port
from tests.unit.platform.agents.test_claude_access import MemoryKeyring
from work_assistant.platform.integrations.api import (
    JIRA,
    MCP_SERVERS,
    JiraGateway,
    JiraNotConnected,
    McpServers,
)
from work_assistant.shared_kernel.domain.errors import NotFound
from work_assistant.shared_kernel.infrastructure.db import Database

SERVERS = "/api/v1/integrations/mcp-servers"
SITE = "https://shippo.atlassian.net"


@pytest.fixture
def keychain() -> Iterator[MemoryKeyring]:
    previous = keyring.get_keyring()
    memory = MemoryKeyring()
    keyring.set_keyring(memory)
    yield memory
    keyring.set_keyring(previous)


@pytest.fixture
def fake() -> Iterator[FakeOAuthState]:
    CALLS.clear()
    with running_fake_atlassian() as state:
        yield state


@pytest.fixture
async def served(
    db: Database, migrated: str, tmp_path: Path, keychain: MemoryKeyring, fake: FakeOAuthState
) -> AsyncIterator[tuple[FastAPI, str]]:
    from work_assistant.app.main import create_app  # noqa: PLC0415

    port = free_port()
    settings = make_settings(migrated, tmp_path, port=port).model_copy(
        update={"atlassian_mcp_url": f"{fake.base_url}/mcp", "jira_base_url": SITE}
    )
    application = create_app(settings)
    server = uvicorn.Server(
        uvicorn.Config(application, host="127.0.0.1", port=port, log_level="warning")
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


def facades(served: tuple[FastAPI, str]) -> Any:
    return served[0].state.application.core.facades()


async def wait_status(client: httpx.AsyncClient, status: str) -> dict[str, Any]:
    for _ in range(200):
        server: dict[str, Any] | None = (await client.get("/api/v1/integrations/atlassian")).json()[
            "server"
        ]
        if server and server["status"] == status:
            return server
        await asyncio.sleep(0.05)
    raise AssertionError(f"atlassian never became {status}: {server}")


async def connected(client: httpx.AsyncClient) -> dict[str, Any]:
    status = (await client.post("/api/v1/integrations/atlassian:connect")).json()
    assert status["site_url"] == SITE
    server = status["server"]
    assert (server["name"], server["oauth"], server["read_only"]) == ("atlassian", True, True)
    await wait_status(client, "needs_sign_in")
    url = (await client.post(f"{SERVERS}/{server['id']}:sign-in")).json()["authorization_url"]
    async with httpx.AsyncClient(follow_redirects=True) as browser:
        assert "Signed in" in (await browser.get(url)).text
    return await wait_status(client, "connected")


async def test_connect_and_sign_in(client: httpx.AsyncClient) -> None:
    server = await connected(client)
    assert {t["name"] for t in server["tools"]} >= {"getJiraIssue", "addCommentToJiraIssue"}


async def test_an_imported_atlassian_server_is_adopted(
    client: httpx.AsyncClient, fake: FakeOAuthState
) -> None:
    imported = (
        await client.post(
            SERVERS, json={"name": "jira", "transport": "sse", "url": f"{fake.base_url}/v1/sse"}
        )
    ).json()
    status = (await client.post("/api/v1/integrations/atlassian:connect")).json()
    server = status["server"]
    assert server["id"] == imported["id"]
    assert (server["transport"], server["url"]) == ("http", f"{fake.base_url}/mcp")
    assert (server["oauth"], server["read_only"]) == (True, True)


async def test_another_server_called_atlassian_is_not_taken_over(
    client: httpx.AsyncClient,
) -> None:
    await client.post(
        SERVERS, json={"name": "atlassian", "transport": "http", "url": "http://localhost:1/mcp"}
    )
    refused = await client.post("/api/v1/integrations/atlassian:connect")
    assert refused.status_code == 409


async def test_the_jira_gateway(client: httpx.AsyncClient, served: tuple[FastAPI, str]) -> None:
    jira: JiraGateway = facades(served).get(JIRA)
    with pytest.raises(JiraNotConnected, match="connect Atlassian"):
        await jira.issue("CET-88")

    await connected(client)
    issue = await jira.issue("cet-88")
    assert (issue.key, issue.status, issue.status_category, issue.priority) == (
        "CET-88",
        "Won't Do",
        "Done",
        "Medium",
    )
    assert issue.url == f"{SITE}/browse/CET-88"
    assert issue.updated_at is not None
    assert issue.updated_at.utcoffset() is not None
    assert ("getJiraIssue", {"cloudId": "shippo.atlassian.net", "issueIdOrKey": "CET-88"}) in CALLS

    with pytest.raises(NotFound):
        await jira.issue("NOPE-1")

    (mine,) = await jira.my_open_issues()
    assert (mine.key, mine.assignee, mine.project, mine.issue_type) == (
        "ATP-7823",
        "Cintia Oliveira Zago",
        "ATP",
        "Task",
    )
    assert any(
        name == "searchJiraIssuesUsingJql" and "currentUser()" in args["jql"]
        for name, args in CALLS
    )


async def test_s3_5_2_jira_fields_and_done_search(
    client: httpx.AsyncClient, served: tuple[FastAPI, str]
) -> None:
    jira: JiraGateway = facades(served).get(JIRA)
    await connected(client)
    fields = await jira.fields()
    assert (fields.copilot, fields.points) == ("customfield_11380", "customfield_10016")

    window = f'AND statusCategory = Done AND resolved >= "{last_month(1)[:10]}"'
    found = await jira.search(f"assignee = currentUser() {window}")
    found += await jira.search(f"cf[11380] = currentUser() {window}")
    by_key = {i.key: i for i in found}
    assert set(by_key) == {"ATP-9000", "ATP-9001", "ATP-9002"}
    task = by_key["ATP-9001"]
    assert (task.points, task.epic_link, task.copilots) == (3.0, "ATP-9000", ())
    assert task.resolved_at is not None
    story = by_key["ATP-9002"]
    assert (story.parent_key, story.copilots) == ("ATP-9000", ("Cintia Oliveira Zago",))
    assert [i.key for i in await jira.search('key in ("CET-77") AND statusCategory = Done')] == [
        "CET-77"
    ]
    assert all(name != "executeWrite" for name, _ in CALLS)


async def test_s3_5_5_my_atlassian_name_read_only(
    client: httpx.AsyncClient, served: tuple[FastAPI, str]
) -> None:
    jira: JiraGateway = facades(served).get(JIRA)
    await connected(client)
    assert await jira.me() == "Cintia Oliveira Zago"
    assert all(name != "executeWrite" for name, _ in CALLS)


async def test_m2_d17_runs_read_but_cannot_write_through_the_proxy(
    client: httpx.AsyncClient, served: tuple[FastAPI, str]
) -> None:
    await connected(client)
    servers: McpServers = facades(served).get(MCP_SERVERS)
    resolved = await servers.resolve(["atlassian"], "run-a")
    (atlassian,) = resolved.servers
    assert resolved.blocked_tools == frozenset(
        {"mcp__atlassian__addCommentToJiraIssue", "mcp__atlassian__executeWrite"}
    )
    assert atlassian.url is not None

    CALLS.clear()
    async with (
        httpx2.AsyncClient(timeout=30) as http,
        Client(streamable_http_client(atlassian.url, http_client=http)) as agent,
    ):
        read = await agent.call_tool(
            "getJiraIssue", {"cloudId": "shippo.atlassian.net", "issueIdOrKey": "CET-88"}
        )
        assert "CET-88" in str(read.content)
        for tool, args in (
            (
                "addCommentToJiraIssue",
                {"cloudId": "x", "issueIdOrKey": "CET-88", "commentBody": "hi"},
            ),
            ("executeWrite", {"name": "createJiraIssue"}),
            ("brandNewWriteTool", {}),  # unknown since the last check: blocked too
        ):
            with pytest.raises(Exception, match="read-only"):
                await agent.call_tool(tool, args)
    assert [name for name, _ in CALLS] == ["getJiraIssue"]
    await servers.release("run-a")
