"""Calls a tool on a signed-in MCP server from the backend (S2.7: the Jira gateway)."""

import asyncio
import json
from collections.abc import Mapping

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


class OAuthMcpToolCaller:
    """Implements ``McpToolCaller``: a short MCP session per call, with the stored tokens
    (refreshed when needed); never opens a browser."""

    def __init__(self, timeout_s: float = TIMEOUT_S) -> None:
        self._timeout_s = timeout_s

    async def call(self, target: OAuthTarget, tool: str, arguments: Mapping[str, object]) -> object:
        try:
            async with asyncio.timeout(self._timeout_s):
                async with (
                    oauth_http_client(target, timeout=httpx2.Timeout(self._timeout_s)) as (
                        http,
                        provider,
                    ),
                ):
                    if provider is None:
                        raise JiraNotConnected("sign in to Atlassian in Settings → Integrations")
                    async with Client(streamable_http_client(target.url, http_client=http)) as c:
                        result = await c.call_tool(tool, dict(arguments))
        except (JiraNotConnected, McpToolError):
            raise
        except Exception as error:
            leaf: BaseException = error
            while isinstance(leaf, BaseExceptionGroup) and leaf.exceptions:
                leaf = leaf.exceptions[0]
            if isinstance(leaf, NeedsSignIn):
                raise JiraNotConnected(
                    "sign in to Atlassian again in Settings → Integrations"
                ) from None
            if isinstance(leaf, TimeoutError):
                raise JiraNotConnected(
                    f"Atlassian didn't answer within {self._timeout_s:.0f} s"
                ) from None
            raise JiraNotConnected(f"couldn't reach Atlassian: {type(leaf).__name__}") from None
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
        raise McpToolError(f"{tool} didn't answer JSON")
