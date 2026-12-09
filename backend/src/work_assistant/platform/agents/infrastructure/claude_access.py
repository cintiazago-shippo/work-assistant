"""Claude access for agents (M2-D1): the token in the macOS Keychain, the Claude Code CLI
installed on this Mac, and a connection test."""

import asyncio
import contextlib
import os
import shutil
import subprocess
from pathlib import Path

import keyring
import keyring.errors
import structlog
from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKError,
    ResultMessage,
    query,
)

from work_assistant.platform.agents.application.ports import (
    ClaudeCli,
    ClaudeCredential,
    ProbeResult,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue

log = structlog.get_logger(__name__)

KEYCHAIN_SERVICE = "Work Assistant"
KEYCHAIN_ACCOUNT = "claude-code-oauth-token"


def credential_kind(token: str) -> str:
    """``sk-ant-oat…`` comes from ``claude setup-token``; ``sk-ant-api…`` is an API key."""
    if token.startswith("sk-ant-oat"):
        return "oauth_token"
    if token.startswith("sk-ant-api"):
        return "api_key"
    raise InvalidValue(
        "that doesn't look like a Claude token: run `claude setup-token` and paste what it prints"
    )


class KeychainClaudeCredentials:
    """Implements ``ClaudeCredentials``. The environment wins (handy in development)."""

    def __init__(self, environ: dict[str, str] | None = None) -> None:
        self._environ = os.environ if environ is None else environ

    def get(self) -> ClaudeCredential | None:
        if token := self._environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
            return ClaudeCredential("oauth_token", token, "environment")
        if key := self._environ.get("ANTHROPIC_API_KEY"):
            return ClaudeCredential("api_key", key, "environment")
        try:
            stored = keyring.get_password(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT)
        except keyring.errors.KeyringError as error:
            log.warning("agents.keychain_unavailable", error=str(error))
            return None
        if not stored:
            return None
        return ClaudeCredential(credential_kind(stored), stored, "keychain")

    def save(self, token: str) -> ClaudeCredential:
        token = token.strip()
        kind = credential_kind(token)
        try:
            keyring.set_password(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT, token)
        except keyring.errors.KeyringError as error:
            raise InvalidValue(f"could not save to the Keychain: {error}") from None
        return ClaudeCredential(kind, token, "keychain")

    def clear(self) -> None:
        with contextlib.suppress(keyring.errors.PasswordDeleteError):
            keyring.delete_password(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT)


#: Where Claude Code is usually installed. Apps started from the Dock get a short PATH.
COMMON_DIRS = (
    "~/.claude/local",
    "~/.local/bin",
    "/opt/homebrew/bin",
    "/usr/local/bin",
    "~/.npm-global/bin",
    "~/.volta/bin",
)


class InstalledClaudeCli:
    """Implements ``ClaudeCliLocator``: ``WA_CLAUDE_CLI``, else ``claude`` on PATH or in the
    usual install places. The SDK's own bundled copy (430 MB) is not shipped in the app."""

    def __init__(self, environ: dict[str, str] | None = None) -> None:
        self._environ = os.environ if environ is None else environ

    def locate(self) -> ClaudeCli | None:
        explicit = self._environ.get("WA_CLAUDE_CLI")
        if explicit:
            return ClaudeCli(explicit, _version(explicit)) if Path(explicit).is_file() else None
        dirs = [
            *self._environ.get("PATH", "").split(os.pathsep),
            *(os.path.expanduser(d) for d in COMMON_DIRS),
        ]
        found = shutil.which("claude", path=os.pathsep.join(d for d in dirs if d))
        return ClaudeCli(found, _version(found)) if found else None


def _version(cli: str) -> str | None:
    try:
        result = subprocess.run(  # noqa: S603 - our own path to the claude CLI
            [cli, "--version"], capture_output=True, text=True, timeout=15, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip().split("\n")[0] or None


def sdk_env(credential: ClaudeCredential) -> dict[str, str]:
    """Environment for the Claude Code process: only the credential we chose."""
    if credential.kind == "api_key":
        return {"ANTHROPIC_API_KEY": credential.value, "CLAUDE_CODE_OAUTH_TOKEN": ""}
    return {"CLAUDE_CODE_OAUTH_TOKEN": credential.value, "ANTHROPIC_API_KEY": ""}


class SdkClaudeProbe:
    """Implements ``ClaudeProbe`` with a one-turn, no-tools request."""

    async def probe(self, credential: ClaudeCredential, cli: ClaudeCli) -> ProbeResult:

        options = ClaudeAgentOptions(
            cli_path=cli.path,
            env=sdk_env(credential),
            max_turns=1,
            tools=[],
            setting_sources=[],
        )
        model: str | None = None
        try:
            async with asyncio.timeout(90):
                async for message in query(prompt="Reply with the word OK.", options=options):
                    if isinstance(message, AssistantMessage):
                        model = message.model
                    if isinstance(message, ResultMessage):
                        if message.is_error:
                            return ProbeResult(False, message.result or message.subtype, model)
                        return ProbeResult(True, "Claude answered.", model)
        except TimeoutError:
            return ProbeResult(False, "no answer from Claude after 90 s", model)
        except ClaudeSDKError as error:
            return ProbeResult(False, str(error), model)
        return ProbeResult(False, "Claude ended without an answer", model)
