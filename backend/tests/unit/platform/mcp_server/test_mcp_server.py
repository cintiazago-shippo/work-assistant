"""App MCP server pieces without a database (M2-D18): tool contract, token, error mapping,
stdio bridge."""

import json
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from work_assistant.platform.mcp_server.application.use_cases import (
    ClaudeCodeCommandsHandler,
    McpServerConfig,
    McpTokens,
)
from work_assistant.platform.mcp_server.infrastructure.server import call_tool
from work_assistant.platform.mcp_server.infrastructure.stdio_bridge import (
    PARSE_ERROR,
    SET_UP,
    StdioBridge,
)
from work_assistant.shared_kernel.application.mcp_tools import McpTool, McpToolRegistry
from work_assistant.shared_kernel.domain.errors import NotFound


class Echo(BaseModel):
    text: str


async def echo(params: Echo) -> dict[str, Any]:
    return {"text": params.text}


def tool(name: str = "things_echo", handler: Any = echo) -> McpTool:
    return McpTool(name, "Echo", "Says it back.", Echo, handler, read_only=True)


# ------------------------------------------------------------------ tool contract


@pytest.mark.parametrize("name", ["echo", "Things_echo", "things-echo", "things_"])
def test_tool_names_look_like_area_verb(name: str) -> None:
    with pytest.raises(ValueError, match="area_verb"):
        tool(name)


def test_the_registry_refuses_duplicates_and_sorts() -> None:
    registry = McpToolRegistry()
    registry.register(tool("things_echo"), tool("alpha_echo"))
    with pytest.raises(ValueError, match="already registered"):
        registry.register(tool("things_echo"))
    assert [t.name for t in registry.all()] == ["alpha_echo", "things_echo"]
    assert registry.get("nope") is None


# ------------------------------------------------------------------ calls


async def test_a_call_returns_text_and_structured_content() -> None:
    result = await call_tool(tool(), {"text": "hi"})
    assert not result.is_error
    assert result.structured_content == {"text": "hi"}
    assert json.loads(result.content[0].text) == {"text": "hi"}  # type: ignore[union-attr]


async def test_bad_arguments_domain_errors_and_crashes_are_tool_errors() -> None:
    invalid = await call_tool(tool(), {})
    assert invalid.is_error
    assert "invalid arguments for things_echo: text: Field required" in invalid.content[0].text  # type: ignore[union-attr]

    async def missing(params: Echo) -> dict[str, Any]:
        raise NotFound("no todo like that")

    assert (await call_tool(tool(handler=missing), {"text": "x"})).content[0].text == (  # type: ignore[union-attr]
        "no todo like that"
    )

    async def crash(params: Echo) -> dict[str, Any]:
        raise RuntimeError("secret detail")

    crashed = await call_tool(tool(handler=crash), {"text": "x"})
    assert crashed.is_error
    assert "secret detail" not in crashed.content[0].text  # type: ignore[union-attr]


# ------------------------------------------------------------------ token


class MemoryStore:
    def __init__(self, token: str | None = None) -> None:
        self.token = token
        self.reads = 0

    async def get(self) -> str | None:
        self.reads += 1
        return self.token

    async def put(self, token: str) -> None:
        self.token = token


async def test_the_token_is_created_once_and_regenerate_revokes_the_old_one() -> None:
    store = MemoryStore()
    tokens = McpTokens(store)
    first = await tokens.current()
    assert len(first) >= 40
    assert await tokens.current() == first == store.token
    assert await tokens.verify(first)
    assert not await tokens.verify("nope")
    assert not await tokens.verify(None)

    second = await tokens.regenerate()
    assert second != first
    assert not await tokens.verify(first)
    assert await tokens.verify(second)


async def test_an_existing_token_is_reused_and_read_once() -> None:
    store = MemoryStore("kept")
    tokens = McpTokens(store)
    assert await tokens.verify("kept")
    assert await tokens.verify("kept")
    assert store.reads == 1


async def test_claude_code_commands_quote_the_executable() -> None:
    config = McpServerConfig(url="http://127.0.0.1:1/mcp", executable="/Apps/Work Assistant/wa")
    commands = await ClaudeCodeCommandsHandler(config, McpTokens(MemoryStore("t0k")))()
    assert (
        commands.stdio
        == "claude mcp add --scope user work-assistant -- '/Apps/Work Assistant/wa' mcp"
    )
    assert commands.http.endswith('--header "Authorization: Bearer t0k"')


# ------------------------------------------------------------------ stdio bridge


async def test_the_bridge_rereads_a_regenerated_token_once() -> None:
    tokens = iter(["old", "new"])
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["authorization"])
        if request.headers["authorization"] != "Bearer new":
            return httpx.Response(401)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {}})

    bridge = StdioBridge(
        "http://app/mcp", lambda: next(tokens), transport=httpx.MockTransport(handler)
    )
    try:
        line = b'{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}'
        assert await bridge.forward(line) == [{"jsonrpc": "2.0", "id": 1, "result": {}}]
    finally:
        await bridge.aclose()
    assert seen == ["Bearer old", "Bearer new"]


async def test_the_bridge_answers_bad_json_and_a_missing_token() -> None:
    bridge = StdioBridge(
        "http://app/mcp", lambda: None, transport=httpx.MockTransport(lambda r: httpx.Response(500))
    )
    try:
        [parse] = await bridge.forward(b"{not json")
        assert parse["error"]["code"] == PARSE_ERROR
        [setup] = await bridge.forward(b'{"jsonrpc": "2.0", "id": 4, "method": "tools/list"}')
        assert setup["error"]["message"] == SET_UP
        assert (
            await bridge.forward(b'{"jsonrpc": "2.0", "method": "notifications/initialized"}') == []
        )
    finally:
        await bridge.aclose()
