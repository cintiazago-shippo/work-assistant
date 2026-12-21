"""Calls a tool on a signed-in MCP server from the backend (S2.7: the Jira gateway; S6.2:
the read-only reader for incident sources)."""

import asyncio
import json
from collections.abc import Mapping, Sequence

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from work_assistant.platform.integrations.application.ports import (
    JiraNotConnected,
    McpToolError,
    OAuthTarget,
)
from work_assistant.platform.integrations.infrastructure.oauth import (
    NeedsSignIn,
    oauth_http_client,
)

TIMEOUT_S = 30.0
#: A result over this is cut (S6.2: 200 KB a call).
MAX_TEXT = 200_000


class OAuthMcpToolCaller:
    """Implements ``McpToolCaller``: a short MCP session per call, with the stored tokens
    (refreshed when needed); never opens a browser."""

    def __init__(self, timeout_s: float = TIMEOUT_S) -> None:
        self._timeout_s = timeout_s

    async def call(
        self,
        target: OAuthTarget,
        tool: str,
        arguments: Mapping[str, object],
        *,
        service: str = "Atlassian",
        aliases: Mapping[str, Sequence[str]] | None = None,
        text_ok: bool = False,
    ) -> object:
        try:
            async with asyncio.timeout(self._timeout_s):
                async with (
                    oauth_http_client(target, timeout=httpx2.Timeout(self._timeout_s)) as (
                        http,
                        provider,
                    ),
                ):
                    if provider is None:
                        raise JiraNotConnected(f"sign in to {service} in Settings → Integrations")
                    async with Client(streamable_http_client(target.url, http_client=http)) as c:
                        args = dict(arguments)
                        if aliases is not None:
                            args = await _fit(c, tool, args, aliases)
                        result = await c.call_tool(tool, args)
        except (JiraNotConnected, McpToolError):
            raise
        except Exception as error:
            leaf: BaseException = error
            while isinstance(leaf, BaseExceptionGroup) and leaf.exceptions:
                leaf = leaf.exceptions[0]
            if isinstance(leaf, McpToolError):
                raise leaf from None
            if isinstance(leaf, NeedsSignIn):
                raise JiraNotConnected(
                    f"sign in to {service} again in Settings → Integrations"
                ) from None
            if isinstance(leaf, TimeoutError):
                raise JiraNotConnected(
                    f"{service} didn't answer within {self._timeout_s:.0f} s"
                ) from None
            raise JiraNotConnected(f"couldn't reach {service}: {type(leaf).__name__}") from None
        text = "".join(getattr(part, "text", "") for part in result.content)
        if result.is_error:
            raise McpToolError(text[:500] or "the tool failed")
        try:
            return json.loads(text)  # Atlassian answers JSON text: {"data": …}
        except ValueError:
            pass
        structured = getattr(result, "structured_content", None)
        if structured is not None:
            return structured
        if text_ok:
            return {"text": text[:MAX_TEXT]}
        raise McpToolError(f"{tool} didn't answer JSON")


async def _fit(
    client: Client, tool: str, args: dict[str, object], aliases: Mapping[str, Sequence[str]]
) -> dict[str, object]:
    """Rename arguments to the names the tool's input schema uses (the first that it has)."""
    listed = await client.list_tools()
    found = next((t for t in listed.tools if t.name == tool), None)
    if found is None:
        raise McpToolError(f"the server has no tool {tool}")
    properties = set((found.input_schema or {}).get("properties", {}) or {})
    if not properties:
        return args
    fitted: dict[str, object] = {}
    for name, value in args.items():
        if name in properties:
            fitted[name] = value
            continue
        other = next((a for a in aliases.get(name, ()) if a in properties), None)
        if other is not None:
            fitted[other] = value
        # an argument the tool doesn't take is left out
    return fitted
