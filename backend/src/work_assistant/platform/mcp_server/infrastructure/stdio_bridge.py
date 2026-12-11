"""``work-assistant-server mcp``: the app MCP server over stdio (M2-D18).

Claude Code starts this command and talks JSON-RPC over stdin/stdout (one message per
line). Each message is forwarded to the running app's HTTP endpoint with the token from
the Keychain, so every change goes through the app and its windows update live. Nothing
but JSON-RPC is ever written to stdout.
"""

import asyncio
import json
import sys
from collections.abc import Callable
from typing import Any, BinaryIO

import httpx

NOT_RUNNING = "Work Assistant isn't running — open it and try again"
SET_UP = (
    "Work Assistant's MCP token isn't set up yet — open Settings → Integrations → "
    "Use Work Assistant from Claude Code"
)
SERVER_ERROR = -32000
PARSE_ERROR = -32700
TIMEOUT_S = 60.0


def _error(request_id: Any, message: str, code: int = SERVER_ERROR) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _requests_in(message: Any) -> list[Any]:
    """Ids of the requests in a message (notifications and responses have none to answer)."""
    items = message if isinstance(message, list) else [message]
    return [m["id"] for m in items if isinstance(m, dict) and "method" in m and "id" in m]


class StdioBridge:
    def __init__(
        self,
        url: str,
        read_token: Callable[[], str | None],
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._url = url
        self._read_token = read_token
        self._client = httpx.AsyncClient(timeout=TIMEOUT_S, transport=transport)
        self._token: str | None = None
        self._protocol_version: str | None = None

    async def aclose(self) -> None:
        await self._client.aclose()

    async def forward(self, line: bytes) -> list[Any]:
        """Answers to write back for one incoming line (empty for notifications)."""
        try:
            message = json.loads(line)
        except ValueError:
            return [_error(None, "parse error", PARSE_ERROR)]
        ids = _requests_in(message)
        try:
            response = await self._post(message)
        except httpx.TransportError:
            return [_error(i, NOT_RUNNING) for i in ids]
        except _NoToken:
            return [_error(i, SET_UP) for i in ids]
        return self._answers(response, ids)

    def _answers(self, response: httpx.Response, ids: list[Any]) -> list[Any]:
        if response.status_code == 202 or not response.content:
            return []
        if response.status_code == 401:
            return [_error(i, SET_UP) for i in ids]
        try:
            answer = response.json()
        except ValueError:
            return [_error(i, f"Work Assistant answered HTTP {response.status_code}") for i in ids]
        self._remember_version(answer)
        return [answer]

    async def _post(self, message: Any) -> httpx.Response:
        response = await self._send(message, fresh_token=False)
        if response.status_code == 401:  # regenerated in Settings since: read it again
            response = await self._send(message, fresh_token=True)
        return response

    async def _send(self, message: Any, *, fresh_token: bool) -> httpx.Response:
        if self._token is None or fresh_token:
            self._token = await asyncio.to_thread(self._read_token)
        if not self._token:
            raise _NoToken
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json, text/event-stream",
        }
        if self._protocol_version is not None:
            headers["MCP-Protocol-Version"] = self._protocol_version
        return await self._client.post(self._url, json=message, headers=headers)

    def _remember_version(self, answer: Any) -> None:
        if isinstance(answer, dict):
            version = (answer.get("result") or {}).get("protocolVersion")
            if isinstance(version, str):
                self._protocol_version = version


class _NoToken(Exception):
    pass


async def run_bridge(
    bridge: StdioBridge, stdin: BinaryIO | None = None, stdout: BinaryIO | None = None
) -> None:
    source = stdin or sys.stdin.buffer
    sink = stdout or sys.stdout.buffer
    try:
        while line := await asyncio.to_thread(source.readline):
            if not line.strip():
                continue
            for answer in await bridge.forward(line):
                sink.write(json.dumps(answer, ensure_ascii=False).encode() + b"\n")
                sink.flush()
    finally:
        await bridge.aclose()
