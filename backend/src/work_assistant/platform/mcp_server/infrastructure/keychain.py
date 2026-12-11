"""The app MCP server's token in the Keychain: service "Work Assistant", account
``app-mcp:token`` (SEC-NFR-02). The stdio bridge reads it from there too."""

import asyncio

import keyring
import keyring.errors

from work_assistant.shared_kernel.domain.errors import InvariantViolation

KEYCHAIN_SERVICE = "Work Assistant"
TOKEN_ACCOUNT = "app-mcp:token"  # noqa: S105 - the Keychain account name


def read_token() -> str | None:
    """Blocking read, for the stdio bridge."""
    try:
        return keyring.get_password(KEYCHAIN_SERVICE, TOKEN_ACCOUNT) or None
    except keyring.errors.KeyringError:
        return None


class KeychainTokenStore:
    async def get(self) -> str | None:
        try:
            return (
                await asyncio.to_thread(keyring.get_password, KEYCHAIN_SERVICE, TOKEN_ACCOUNT)
                or None
            )
        except keyring.errors.KeyringError as error:
            raise InvariantViolation(f"couldn't read the Keychain: {error}") from None

    async def put(self, token: str) -> None:
        try:
            await asyncio.to_thread(keyring.set_password, KEYCHAIN_SERVICE, TOKEN_ACCOUNT, token)
        except keyring.errors.KeyringError as error:
            raise InvariantViolation(f"couldn't save the token in the Keychain: {error}") from None
