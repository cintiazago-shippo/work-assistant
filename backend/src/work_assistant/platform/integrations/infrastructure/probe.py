"""Health check of an MCP server with the MCP Python SDK: connect, list the tools, leave."""

import asyncio
import contextlib
import tempfile
from collections.abc import AsyncIterator, Iterable
from typing import Any

import httpx2
from mcp import Client, StdioServerParameters
from mcp.client.sse import sse_client
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from work_assistant.platform.integrations.application.ports import (
    GitHubCli,
    GitHubNotConnected,
    ProbeOutcome,
    ProbeTarget,
)
from work_assistant.platform.integrations.domain.connection import (
    TOKEN_SOURCE_HEADERS,
    HealthStatus,
    McpTool,
    TokenSource,
    Transport,
)
from work_assistant.platform.integrations.infrastructure.github_cli import GhTokenAuth
from work_assistant.platform.integrations.infrastructure.oauth import (
    NeedsSignIn,
    oauth_http_client,
)

TIMEOUT_S = 20.0
MAX_TOOLS = 500
MAX_STDERR = 400


class SdkMcpProbe:
    """Implements ``McpProbe``."""

    def __init__(self, gh: GitHubCli | None = None, timeout_s: float = TIMEOUT_S) -> None:
        self._gh = gh
        self._timeout_s = timeout_s

    async def check(self, target: ProbeTarget) -> ProbeOutcome:
        statuses: list[int] = []
        secrets = [*target.env.values(), *target.headers.values()]
        with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as errlog:
            try:
                async with asyncio.timeout(self._timeout_s):
                    tools = await self._tools(target, statuses, errlog)
            except Exception as error:
                if target.token_source is not None:
                    gh_problem = _gh_problem(error, statuses)
                    if gh_problem:
                        return ProbeOutcome(HealthStatus.FAILED, error=gh_problem)
                if 401 in statuses or _needs_sign_in(error):
                    return ProbeOutcome(
                        HealthStatus.NEEDS_SIGN_IN, error="the server asks to sign in"
                    )
                message = _describe(error, target, statuses, self._timeout_s)
                errlog.seek(0)
                stderr = errlog.read()[-MAX_STDERR:].strip()
                if stderr:
                    message += f" — {stderr}"
                return ProbeOutcome(HealthStatus.FAILED, error=_redact(message, secrets))
        return ProbeOutcome(HealthStatus.CONNECTED, tools=tools)

    async def _tools(self, target: ProbeTarget, statuses: list[int], errlog: Any) -> list[McpTool]:
        async with self._client(target, statuses, errlog) as client:
            tools: list[McpTool] = []
            cursor: str | None = None
            while len(tools) < MAX_TOOLS:
                page = await client.list_tools(cursor=cursor)
                tools += [_tool(t) for t in page.tools]
                cursor = page.next_cursor
                if not cursor:
                    break
            return tools[:MAX_TOOLS]

    @contextlib.asynccontextmanager
    async def _client(
        self, target: ProbeTarget, statuses: list[int], errlog: Any
    ) -> AsyncIterator[Client]:
        endpoint = target.endpoint
        if endpoint.transport is Transport.STDIO:
            params = StdioServerParameters(
                command=endpoint.command or "",
                args=list(endpoint.args),
                env=dict(target.env) or None,
                cwd=endpoint.cwd,
            )
            async with Client(stdio_client(params, errlog=errlog)) as client:
                yield client
            return

        async def record(response: httpx2.Response) -> None:
            statuses.append(response.status_code)

        hooks = {"response": [record]}
        if endpoint.transport is Transport.SSE:
            transport: Any = sse_client(
                endpoint.url or "",
                headers=dict(target.headers),
                timeout=self._timeout_s,
                httpx_client_factory=_factory(hooks),
            )
            async with Client(transport) as client:
                yield client
            return
        if target.token_source is TokenSource.GH:
            if self._gh is None:
                raise GitHubNotConnected("the GitHub CLI isn't set up in this app")
            async with (
                httpx2.AsyncClient(
                    auth=GhTokenAuth(self._gh),
                    headers={**target.headers, **TOKEN_SOURCE_HEADERS[TokenSource.GH]},
                    timeout=httpx2.Timeout(self._timeout_s),
                    event_hooks=hooks,
                ) as http,
                Client(streamable_http_client(endpoint.url or "", http_client=http)) as client,
            ):
                yield client
            return
        if target.oauth is not None:
            async with (
                oauth_http_client(
                    target.oauth,
                    headers=dict(target.headers),
                    timeout=httpx2.Timeout(self._timeout_s),
                    event_hooks=hooks,
                ) as (http, _),
                Client(streamable_http_client(endpoint.url or "", http_client=http)) as client,
            ):
                yield client
            return
        async with (
            httpx2.AsyncClient(
                headers=dict(target.headers),
                timeout=httpx2.Timeout(self._timeout_s),
                event_hooks=hooks,
            ) as http,
            Client(streamable_http_client(endpoint.url or "", http_client=http)) as client,
        ):
            yield client


def _factory(hooks: dict[str, Any]) -> Any:
    def create(
        headers: dict[str, str] | None = None,
        timeout: httpx2.Timeout | None = None,
        auth: httpx2.Auth | None = None,
    ) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(headers=headers, timeout=timeout, auth=auth, event_hooks=hooks)

    return create


def _tool(tool: Any) -> McpTool:
    annotations = getattr(tool, "annotations", None)
    read_only = bool(getattr(annotations, "read_only_hint", False))
    description = " ".join((tool.description or "").split())[:300]
    return McpTool(tool.name, description, read_only)


def _gh_problem(error: BaseException, statuses: list[int]) -> str | None:
    for leaf in _leaves(error):
        if isinstance(leaf, GitHubNotConnected):
            return str(leaf)
    if 401 in statuses:
        return "GitHub refused gh's token: run `gh auth refresh` (or `gh auth login`)"
    return None


def _needs_sign_in(error: BaseException) -> bool:
    return any(isinstance(leaf, NeedsSignIn) for leaf in _leaves(error))


def _leaves(error: BaseException) -> Iterable[BaseException]:
    if isinstance(error, BaseExceptionGroup):
        for inner in error.exceptions:
            yield from _leaves(inner)
    else:
        yield error


def _describe(
    error: BaseException, target: ProbeTarget, statuses: list[int], timeout_s: float
) -> str:
    leaf = next(iter(_leaves(error)), error)
    endpoint = target.endpoint
    if isinstance(error, TimeoutError) or isinstance(leaf, TimeoutError):
        return f"no answer within {timeout_s:.0f} s"
    if isinstance(leaf, FileNotFoundError) and endpoint.transport is Transport.STDIO:
        return (
            f"couldn't start {endpoint.command}: not found. Use its full path "
            "(e.g. /opt/homebrew/bin/npx)"
        )
    failed = [s for s in statuses if s >= 400]
    if failed:
        return f"the server answered HTTP {failed[-1]}"
    if isinstance(leaf, httpx2.ConnectError):
        return f"couldn't reach {endpoint.url}"
    text = str(leaf) or type(leaf).__name__
    return f"{type(leaf).__name__}: {text}" if text != type(leaf).__name__ else text


def _redact(text: str, secrets: Iterable[str]) -> str:
    for value in secrets:
        if len(value) >= 4:
            text = text.replace(value, "•••")
    return text
