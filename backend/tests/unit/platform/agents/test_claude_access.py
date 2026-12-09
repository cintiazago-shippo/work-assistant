"""Claude access: token in the Keychain, the installed CLI (M2-D1)."""

import os
import stat
from collections.abc import Iterator
from pathlib import Path

import keyring
import pytest
from keyring.backend import KeyringBackend

from work_assistant.platform.agents.infrastructure.claude_access import (
    InstalledClaudeCli,
    KeychainClaudeCredentials,
    credential_kind,
    sdk_env,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self) -> None:
        super().__init__()  # type: ignore[no-untyped-call]
        self.items: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.items.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.items[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        self.items.pop((service, username), None)


@pytest.fixture
def keychain() -> Iterator[MemoryKeyring]:
    previous = keyring.get_keyring()
    memory = MemoryKeyring()
    keyring.set_keyring(memory)
    yield memory
    keyring.set_keyring(previous)


@pytest.mark.parametrize(
    ("token", "kind"), [("sk-ant-oat01-abc", "oauth_token"), ("sk-ant-api03-abc", "api_key")]
)
def test_token_kinds(token: str, kind: str) -> None:
    assert credential_kind(token) == kind


def test_other_text_is_not_a_token() -> None:
    with pytest.raises(InvalidValue, match="claude setup-token"):
        credential_kind("hello")


def test_tokens_are_saved_in_the_keychain(keychain: MemoryKeyring) -> None:
    credentials = KeychainClaudeCredentials(environ={})
    assert credentials.get() is None

    saved = credentials.save("  sk-ant-oat01-secret \n")

    assert (saved.kind, saved.source) == ("oauth_token", "keychain")
    assert keychain.items == {("Work Assistant", "claude-code-oauth-token"): "sk-ant-oat01-secret"}
    assert credentials.get() == saved
    credentials.clear()
    assert credentials.get() is None


def test_the_environment_wins(keychain: MemoryKeyring) -> None:
    KeychainClaudeCredentials(environ={}).save("sk-ant-oat01-keychain")

    from_env = KeychainClaudeCredentials(environ={"CLAUDE_CODE_OAUTH_TOKEN": "sk-ant-oat01-env"})

    assert from_env.get().value == "sk-ant-oat01-env"  # type: ignore[union-attr]
    assert from_env.get().source == "environment"  # type: ignore[union-attr]


def test_sdk_env_passes_only_the_chosen_credential() -> None:
    credentials = KeychainClaudeCredentials(environ={"ANTHROPIC_API_KEY": "sk-ant-api03-k"})
    credential = credentials.get()
    assert credential is not None
    assert sdk_env(credential) == {
        "ANTHROPIC_API_KEY": "sk-ant-api03-k",
        "CLAUDE_CODE_OAUTH_TOKEN": "",
    }


def fake_cli(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    cli = directory / "claude"
    cli.write_text("#!/bin/sh\necho '2.1.9 (Claude Code)'\n")
    cli.chmod(cli.stat().st_mode | stat.S_IEXEC)
    return cli


def test_finds_claude_on_the_path(tmp_path: Path) -> None:
    cli = fake_cli(tmp_path / "bin")

    found = InstalledClaudeCli(environ={"PATH": str(tmp_path / "bin")}).locate()

    assert found is not None
    assert (found.path, found.version) == (str(cli), "2.1.9 (Claude Code)")


def test_an_explicit_cli_wins_and_must_exist(tmp_path: Path) -> None:
    cli = fake_cli(tmp_path / "custom")

    assert InstalledClaudeCli(environ={"WA_CLAUDE_CLI": str(cli)}).locate() is not None
    assert InstalledClaudeCli(environ={"WA_CLAUDE_CLI": str(tmp_path / "nope")}).locate() is None


def test_nothing_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "work_assistant.platform.agents.infrastructure.claude_access.COMMON_DIRS", ()
    )
    assert InstalledClaudeCli(environ={"PATH": str(tmp_path)}).locate() is None
    assert os.environ  # (environment untouched)
