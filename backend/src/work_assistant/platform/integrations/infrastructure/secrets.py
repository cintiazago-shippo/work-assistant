"""Connection secrets in the macOS Keychain (SEC-NFR-02): one item per connection, holding
``{"env": {...}, "headers": {...}}`` as JSON. Service "Work Assistant", account
``mcp:<connection-id>``."""

import asyncio
import json

import keyring
import keyring.errors
import structlog

from work_assistant.platform.integrations.application.ports import Secrets
from work_assistant.platform.integrations.domain.connection import ConnectionId
from work_assistant.shared_kernel.domain.errors import InvariantViolation

log = structlog.get_logger(__name__)

KEYCHAIN_SERVICE = "Work Assistant"


def _account(connection_id: ConnectionId) -> str:
    return f"mcp:{connection_id}"


class KeychainSecretStore:
    """Implements ``SecretStore`` with ``keyring`` (the Keychain on macOS)."""

    async def get(self, connection_id: ConnectionId) -> Secrets:
        try:
            raw = await asyncio.to_thread(
                keyring.get_password, KEYCHAIN_SERVICE, _account(connection_id)
            )
        except keyring.errors.KeyringError as error:
            log.warning("integrations.keychain_unavailable", error=str(error))
            return Secrets()
        if not raw:
            return Secrets()
        try:
            data = json.loads(raw)
            return Secrets(env=dict(data.get("env", {})), headers=dict(data.get("headers", {})))
        except (ValueError, AttributeError):
            log.warning("integrations.keychain_item_unreadable", connection=str(connection_id))
            return Secrets()

    async def put(self, connection_id: ConnectionId, secrets: Secrets) -> None:
        if secrets.empty:
            await self.delete(connection_id)
            return
        payload = json.dumps({"env": dict(secrets.env), "headers": dict(secrets.headers)})
        try:
            await asyncio.to_thread(
                keyring.set_password, KEYCHAIN_SERVICE, _account(connection_id), payload
            )
        except keyring.errors.KeyringError as error:
            raise InvariantViolation(
                f"couldn't save the secrets in the Keychain: {error}"
            ) from None

    async def delete(self, connection_id: ConnectionId) -> None:
        try:
            await asyncio.to_thread(
                keyring.delete_password, KEYCHAIN_SERVICE, _account(connection_id)
            )
        except keyring.errors.PasswordDeleteError:
            pass  # nothing stored
        except keyring.errors.KeyringError as error:
            log.warning("integrations.keychain_delete_failed", error=str(error))
