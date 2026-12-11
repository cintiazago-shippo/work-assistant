"""Ports of the app MCP server."""

from typing import Protocol


class TokenStore(Protocol):
    """Where the stable token is kept (the Keychain, SEC-NFR-02)."""

    async def get(self) -> str | None: ...

    async def put(self, token: str) -> None: ...
