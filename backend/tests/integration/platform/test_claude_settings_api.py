"""Settings → Claude over HTTP (M2-D1): status, save, test, remove."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import keyring
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from tests.conftest import TEST_TOKEN
from tests.unit.platform.agents.fakes import FakeCli
from tests.unit.platform.agents.test_claude_access import MemoryKeyring
from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings
from work_assistant.platform.agents.application.ports import (
    ClaudeCli,
    ClaudeCredential,
    ProbeResult,
)
from work_assistant.platform.agents.infrastructure.claude_access import (
    KeychainClaudeCredentials,
)
from work_assistant.shared_kernel.infrastructure.db import Database

CLAUDE = "/api/v1/agents/claude"


class FakeProbe:
    def __init__(self) -> None:
        self.calls: list[tuple[ClaudeCredential, ClaudeCli]] = []

    async def probe(self, credential: ClaudeCredential, cli: ClaudeCli) -> ProbeResult:
        self.calls.append((credential, cli))
        return ProbeResult(True, "Claude answered.", "claude-sonnet-4-5")


@pytest.fixture
def keychain() -> Iterator[MemoryKeyring]:
    previous = keyring.get_keyring()
    memory = MemoryKeyring()
    keyring.set_keyring(memory)
    yield memory
    keyring.set_keyring(previous)


@pytest.fixture
async def app(db: Database, migrated: str, tmp_path: Path) -> AsyncIterator[FastAPI]:
    application = create_app(
        Settings(
            session_token=SecretStr(TEST_TOKEN),
            database_url=migrated,
            log_json=False,
            data_dir=tmp_path,
            _env_file=None,
        )
    )
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app: FastAPI, keychain: MemoryKeyring) -> AsyncIterator[httpx.AsyncClient]:
    [agents] = [m for m in app.state.application.modules if m.module.name == "agents"]
    access = agents.container.claude_access()
    access._credentials = KeychainClaudeCredentials(environ={})  # no tokens from this machine
    access._cli = FakeCli()
    access._probe = FakeProbe()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://t",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
    ) as c:
        yield c


async def test_connect_test_and_remove(client: httpx.AsyncClient, keychain: MemoryKeyring) -> None:
    status = (await client.get(CLAUDE)).json()
    assert status == {
        "connected": False,
        "source": None,
        "kind": None,
        "cli_path": "/usr/local/bin/claude",
        "cli_version": "2.1.0",
    }
    not_yet = (await client.post(f"{CLAUDE}:test")).json()
    assert not_yet == {"ok": False, "message": "Claude is not connected yet.", "model": None}

    saved = await client.put(f"{CLAUDE}/token", json={"token": "sk-ant-oat01-secret"})
    assert saved.status_code == 200
    assert saved.json()["connected"] is True
    assert (saved.json()["source"], saved.json()["kind"]) == ("keychain", "oauth_token")
    assert "sk-ant-oat01-secret" in keychain.items.values()
    assert "secret" not in saved.text  # the token never comes back

    tested = await client.post(f"{CLAUDE}:test")
    assert tested.status_code == 200
    assert tested.json() == {
        "ok": True,
        "message": "Claude answered.",
        "model": "claude-sonnet-4-5",
    }

    removed = (await client.delete(f"{CLAUDE}/token")).json()
    assert removed["connected"] is False
    assert keychain.items == {}


async def test_a_wrong_token_is_a_problem(client: httpx.AsyncClient) -> None:
    response = await client.put(f"{CLAUDE}/token", json={"token": "not-a-claude-token"})

    assert response.status_code == 422
    assert "claude setup-token" in response.json()["detail"]


async def test_summary_and_profiles_routes(client: httpx.AsyncClient) -> None:
    summary = (await client.get("/api/v1/agents/summary")).json()
    assert summary["waiting_approvals"] == 0
    profiles = (await client.get("/api/v1/agents/profiles")).json()
    assert {p["id"] for p in profiles} >= {"demo", "general"}
