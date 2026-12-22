"""S6.2b against fake incident.io and Slack servers: the real tool caller with an API key
(no sign-in), and Slack's sign-in with a pre-registered client ID and secret (no dynamic
registration), then reading a thread."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import keyring
import pytest

from tests.conftest import TEST_TOKEN
from tests.integration.platform.test_agent_runs import make_settings
from tests.support.fake_oauth_mcp import (
    INCIDENT_IO_KEY,
    SLACK_CLIENT,
    FakeOAuthState,
    incident_io_tools,
    running_fake_oauth_mcp,
    slack_tools,
)
from tests.unit.platform.agents.test_claude_access import MemoryKeyring
from work_assistant.app.main import create_app
from work_assistant.platform.integrations.application.ports import JiraNotConnected, OAuthTarget
from work_assistant.platform.integrations.domain.connection import ConnectionId
from work_assistant.platform.integrations.infrastructure.oauth import (
    KeychainOAuthTokens,
    SdkOAuthSignIn,
)
from work_assistant.platform.integrations.infrastructure.tool_caller import OAuthMcpToolCaller
from work_assistant.shared_kernel.infrastructure.db import Database


@pytest.fixture
def keychain() -> Iterator[MemoryKeyring]:
    previous = keyring.get_keyring()
    memory = MemoryKeyring()
    keyring.set_keyring(memory)
    yield memory
    keyring.set_keyring(previous)


async def test_incident_io_is_read_with_the_api_key() -> None:
    with running_fake_oauth_mcp(incident_io_tools, api_keys={INCIDENT_IO_KEY}) as fake:
        target = OAuthTarget(ConnectionId.new(), f"{fake.base_url}/mcp")
        caller = OAuthMcpToolCaller(timeout_s=10)
        answer = await caller.call(
            target,
            "incident_show",
            {"id": "221", "include": ["investigation"]},
            service="incident.io",
            text_ok=True,
            headers={"Authorization": f"Bearer {INCIDENT_IO_KEY}"},
        )
        assert isinstance(answer, dict)
        assert answer["incident"]["name"] == "Label purchase slow for UPS"
        assert "investigation" in answer["incident"]
        with pytest.raises(JiraNotConnected, match=r"incident\.io refused the key"):
            await caller.call(
                target,
                "incident_show",
                {"id": "221"},
                service="incident.io",
                headers={"Authorization": "Bearer wrong"},
            )
        assert fake.calls == ["incident_show"]


async def test_slack_signs_in_with_the_apps_client_and_reads_a_thread(
    keychain: MemoryKeyring,
) -> None:
    with running_fake_oauth_mcp(slack_tools, client=SLACK_CLIENT) as fake:
        cid = ConnectionId.new()
        tokens = KeychainOAuthTokens()
        await tokens.set_client_secret(cid, SLACK_CLIENT[1])
        target = OAuthTarget(cid, f"{fake.base_url}/mcp", client_id=SLACK_CLIENT[0])
        done = asyncio.Event()
        failures: list[str] = []

        async def success(_scopes: str | None) -> None:
            done.set()

        async def failure(reason: str) -> None:
            failures.append(reason)
            done.set()

        url = await SdkOAuthSignIn().start(target, on_success=success, on_failure=failure)
        assert url is not None
        assert f"client_id={SLACK_CLIENT[0]}" in url
        async with httpx.AsyncClient(follow_redirects=True, timeout=10) as browser:
            assert (await browser.get(url)).status_code == 200
        await asyncio.wait_for(done.wait(), 10)
        assert failures == []
        assert fake.registrations == 0

        answer = await OAuthMcpToolCaller(timeout_s=10).call(
            target,
            "slack_read_thread",
            {"channel_id": "C0CQ96HUQ76", "message_ts": "1797626665.616719", "limit": 200},
            service="Slack",
            text_ok=True,
        )
        assert isinstance(answer, dict)
        assert "Label purchase is timing out" in answer["messages"]
        assert fake.calls == ["slack_read_thread"]


@pytest.fixture
async def app_with_incident_io(
    db: Database, migrated: str, tmp_path: Path, keychain: MemoryKeyring
) -> AsyncIterator[tuple[httpx.AsyncClient, FakeOAuthState]]:
    """The app, its incident.io pointed at the fake (API key)."""
    with running_fake_oauth_mcp(incident_io_tools, api_keys={INCIDENT_IO_KEY}) as fake:
        settings = make_settings(migrated, tmp_path, incidentio_mcp_url=f"{fake.base_url}/mcp")
        application = create_app(settings)
        async with (
            application.router.lifespan_context(application),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=application),
                base_url="http://test",
                headers={"Authorization": f"Bearer {TEST_TOKEN}"},
                timeout=30,
            ) as client,
        ):
            yield client, fake


async def test_an_incident_io_link_is_collected_through_the_app(
    app_with_incident_io: tuple[httpx.AsyncClient, FakeOAuthState],
) -> None:
    client, fake = app_with_incident_io
    connect = await client.post(
        "/api/v1/integrations/incident-sources/incidentio:connect", json={"api_key": "x y"}
    )
    assert connect.status_code == 422
    connect = await client.post(
        "/api/v1/integrations/incident-sources/incidentio:connect",
        json={"api_key": INCIDENT_IO_KEY},
    )
    assert connect.status_code == 200, connect.text
    assert connect.json()["auth"] == "api_key"
    for _ in range(200):
        listed = (await client.get("/api/v1/integrations/incident-sources")).json()
        io = next(s for s in listed if s["system"] == "incidentio")
        if io["server"] and io["server"]["status"] == "connected":
            break
        await asyncio.sleep(0.05)
    assert {t["name"]: t["available"] for t in io["tools"]} == {
        "incident_show": True,
        "incident_update_list": True,
        "incident_timeline_list": True,
    }
    link = "https://app.incident.io/shippo/incidents/221"
    preview = (await client.post("/api/v1/incidents/sources:preview", json={"link": link})).json()
    assert (preview["title"], preview["severity"]) == ("Label purchase slow for UPS", "SEV2")

    item = (await client.post("/api/v1/incidents", json={"source": link})).json()
    for _ in range(200):
        signals = (await client.get(f"/api/v1/incidents/{item['id']}/signals")).json()
        if signals["sources"][0]["state"] not in ("pending", "collecting"):
            break
        await asyncio.sleep(0.05)
    assert signals["sources"][0]["state"] == "collected", signals["sources"][0]
    assert sorted(s["kind"] for s in signals["items"]) == [
        "ai_investigation", "incident", "timeline", "updates",
    ]  # fmt: skip
    assert "incident_update" not in fake.calls  # never a write
    opened = (await client.get(f"/api/v1/incidents/{item['id']}")).json()
    assert opened["title"] == "Label purchase slow for UPS"
