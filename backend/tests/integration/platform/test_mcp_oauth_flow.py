"""The OAuth sign-in against a fake New Relic-like server (M2-D11, M2-D14): the MCP SDK's
real flow — discovery, registration, PKCE, loopback redirect, token, refresh."""

import asyncio
import json
from collections.abc import Iterator

import httpx
import keyring
import pytest

from tests.support.fake_oauth_mcp import FakeOAuthState, running_fake_oauth_mcp
from tests.unit.platform.agents.test_claude_access import MemoryKeyring
from work_assistant.platform.integrations.application.ports import OAuthTarget, ProbeTarget
from work_assistant.platform.integrations.domain.connection import (
    ConnectionId,
    Endpoint,
    HealthStatus,
    Transport,
)
from work_assistant.platform.integrations.infrastructure.oauth import (
    KeychainOAuthTokens,
    SdkOAuthSignIn,
    keychain_account,
)
from work_assistant.platform.integrations.infrastructure.probe import SdkMcpProbe
from work_assistant.shared_kernel.domain.errors import InvalidValue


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


class Outcome:
    def __init__(self) -> None:
        self.done = asyncio.Event()
        self.scopes: str | None = None
        self.failure: str | None = None

    async def success(self, scopes: str | None) -> None:
        self.scopes = scopes
        self.done.set()

    async def failure_(self, reason: str) -> None:
        self.failure = reason
        self.done.set()


async def browser(url: str) -> httpx.Response:
    """Plays the user approving in the browser: follow the redirects to the loopback."""
    async with httpx.AsyncClient(follow_redirects=True, timeout=10) as client:
        return await client.get(url)


def target(fake: FakeOAuthState, cid: ConnectionId) -> OAuthTarget:
    return OAuthTarget(cid, f"{fake.base_url}/mcp")


def probe_target(fake: FakeOAuthState, cid: ConnectionId) -> ProbeTarget:
    return ProbeTarget(
        Endpoint(Transport.HTTP, url=f"{fake.base_url}/mcp"), oauth=target(fake, cid)
    )


async def sign_in(fake: FakeOAuthState, cid: ConnectionId, flows: SdkOAuthSignIn) -> Outcome:
    outcome = Outcome()
    url = await flows.start(
        target(fake, cid), on_success=outcome.success, on_failure=outcome.failure_
    )
    assert url is not None
    assert url.startswith(f"{fake.base_url}/authorize?")
    page = await browser(url)
    assert page.status_code == 200
    assert "Signed in to Work Assistant" in page.text
    await asyncio.wait_for(outcome.done.wait(), 10)
    return outcome


async def test_m2_d14_sign_in_asks_only_for_read_scopes(
    fake: FakeOAuthState, keychain: MemoryKeyring
) -> None:
    cid = ConnectionId.new()
    outcome = await sign_in(fake, cid, SdkOAuthSignIn())

    assert outcome.failure is None
    assert fake.requested_scopes == ["observability:read offline_access"]
    assert outcome.scopes == "observability:read offline_access"
    stored = json.loads(keychain.items[("Work Assistant", keychain_account(cid))])
    assert stored["tokens"]["refresh_token"]
    assert stored["client"]["client_id"].startswith("client-")
    assert stored["as_metadata"]["token_endpoint"] == f"{fake.base_url}/token"


async def test_a_signed_in_server_is_checked_with_its_token(
    fake: FakeOAuthState, keychain: MemoryKeyring
) -> None:
    cid = ConnectionId.new()
    probe = SdkMcpProbe()
    before = await probe.check(probe_target(fake, cid))
    assert before.status is HealthStatus.NEEDS_SIGN_IN
    assert fake.registrations == 0  # a check never registers a client

    await sign_in(fake, cid, SdkOAuthSignIn())
    after = await probe.check(probe_target(fake, cid))
    assert after.status is HealthStatus.CONNECTED, after.error
    assert {t.name: t.read_only for t in after.tools} == {
        "run_nrql_query": True,
        "create_alert": False,
    }


async def test_an_expired_token_is_refreshed_after_a_restart(
    fake: FakeOAuthState, keychain: MemoryKeyring
) -> None:
    cid = ConnectionId.new()
    fake.token_lifetime = 1
    await sign_in(fake, cid, SdkOAuthSignIn())
    fake.token_lifetime = 3600
    await asyncio.sleep(1.2)

    # A new probe = a new provider, as after restarting the app.
    checked = await SdkMcpProbe().check(probe_target(fake, cid))

    assert checked.status is HealthStatus.CONNECTED, checked.error
    assert fake.refreshes == 1
    assert fake.registrations == 1


async def test_signing_out_or_a_revoked_refresh_token_needs_sign_in_again(
    fake: FakeOAuthState, keychain: MemoryKeyring
) -> None:
    cid = ConnectionId.new()
    await sign_in(fake, cid, SdkOAuthSignIn())
    fake.revoke_all()
    revoked = await SdkMcpProbe().check(probe_target(fake, cid))
    assert revoked.status is HealthStatus.NEEDS_SIGN_IN

    await sign_in(fake, cid, SdkOAuthSignIn())
    await KeychainOAuthTokens().forget(cid)
    signed_out = await SdkMcpProbe().check(probe_target(fake, cid))
    assert signed_out.status is HealthStatus.NEEDS_SIGN_IN
    assert fake.registrations == 1  # the registration is kept

    await KeychainOAuthTokens().delete(cid)
    assert keychain.items == {}


async def test_cancel_and_timeout(fake: FakeOAuthState, keychain: MemoryKeyring) -> None:
    cid = ConnectionId.new()
    flows = SdkOAuthSignIn()
    outcome = Outcome()
    await flows.start(target(fake, cid), on_success=outcome.success, on_failure=outcome.failure_)
    assert await flows.cancel(cid)
    assert outcome.failure == "sign-in cancelled"
    assert not await flows.cancel(cid)

    # The flow can time out before or after the sign-in URL is ready (a loaded machine is
    # slower than 0.5 s): before, start() raises; after, on_failure gets the reason.
    slow = SdkOAuthSignIn(timeout_s=0.5)
    late = Outcome()
    try:
        await slow.start(target(fake, cid), on_success=late.success, on_failure=late.failure_)
    except InvalidValue as error:
        failure: str | None = str(error)
    else:
        await asyncio.wait_for(late.done.wait(), 5)
        failure = late.failure
    assert failure is not None
    assert "didn't finish" in failure


async def test_a_pre_registered_client_id_is_used(
    fake: FakeOAuthState, keychain: MemoryKeyring
) -> None:
    cid = ConnectionId.new()
    flows = SdkOAuthSignIn()
    outcome = Outcome()
    url = await flows.start(
        OAuthTarget(cid, f"{fake.base_url}/mcp", client_id="pre-registered"),
        on_success=outcome.success,
        on_failure=outcome.failure_,
    )
    assert url is not None
    assert "client_id=pre-registered" in url
    assert fake.registrations == 0
    await flows.cancel(cid)


async def test_an_unreachable_server_cannot_start(keychain: MemoryKeyring) -> None:
    with pytest.raises(InvalidValue):
        await SdkOAuthSignIn(start_timeout_s=5).start(
            OAuthTarget(ConnectionId.new(), "http://127.0.0.1:1/mcp"),
            on_success=Outcome().success,
            on_failure=Outcome().failure_,
        )
