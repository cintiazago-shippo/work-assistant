"""The Claude runtime (ADR-0002, M2-D6): runs a profile with the Claude Agent SDK.

- Every tool call goes through ``can_use_tool`` → the platform's approval policy (M2-D7).
  User and project Claude settings are *not* loaded (``setting_sources=[]``), so no allow
  rule elsewhere can bypass the policy; the repository's ``CLAUDE.md`` is added to the
  prompt instead (specs/04 §8).
- Messages, thinking, tool calls and results become lines of the run log.
- Follow-up messages are sent into the same session; the run ends when every message sent
  has its answer.
- Cost: our per-run budget is enforced on each result, and also given to the SDK
  (``max_budget_usd``) as a second guard.
"""

import asyncio
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ClaudeSDKError,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ThinkingBlock,
    ToolPermissionContext,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from work_assistant.platform.agents.application.ports import (
    ClaudeCliLocator,
    ClaudeCredentials,
    McpServerSpec,
    RunFailure,
    RunResult,
    RunSession,
)
from work_assistant.platform.agents.domain.profile import Runtime
from work_assistant.platform.agents.domain.run import RunEventKind
from work_assistant.platform.agents.infrastructure.claude_access import sdk_env
from work_assistant.shared_kernel.application.ports import JsonValue

MAX_TEXT = 8000
WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
MAX_CLAUDE_MD = 20_000


class SdkClient(Protocol):
    """The part of ``ClaudeSDKClient`` we use (a fake in tests)."""

    async def __aenter__(self) -> "SdkClient": ...

    async def __aexit__(self, *exc: object) -> None: ...

    async def query(self, prompt: str) -> None: ...

    def receive_messages(self) -> Any: ...


type ClientFactory = Callable[[ClaudeAgentOptions], SdkClient]


def _sdk_client(options: ClaudeAgentOptions) -> SdkClient:
    return ClaudeSDKClient(options)  # type: ignore[return-value]


class ClaudeSdkRunner:
    def __init__(
        self,
        credentials: ClaudeCredentials,
        cli: ClaudeCliLocator,
        client_factory: ClientFactory = _sdk_client,
    ) -> None:
        self._credentials = credentials
        self._cli = cli
        self._client_factory = client_factory

    @property
    def runtime(self) -> Runtime:
        return Runtime.CLAUDE

    async def run(self, session: RunSession) -> RunResult:
        credential = self._credentials.get()
        if credential is None:
            raise RunFailure(
                "Claude is not connected: run `claude setup-token` and paste the token in "
                "Settings → Claude"
            )
        cli = await asyncio.to_thread(self._cli.locate)
        if cli is None:
            raise RunFailure("Claude Code is not installed: install it from claude.com/code")

        profile = session.profile
        options = ClaudeAgentOptions(
            cwd=session.workspace.path,
            cli_path=cli.path,
            env=sdk_env(credential),
            setting_sources=[],
            permission_mode="default",
            can_use_tool=self._permission(session),
            mcp_servers=sdk_mcp_servers(session.mcp_servers),
            max_turns=profile.limits.max_turns,
            max_budget_usd=profile.limits.max_cost_usd,
            model=profile.model,
            stderr=lambda line: None,
            output_format=(
                {"type": "json_schema", "schema": dict(profile.output_schema)}
                if profile.output_schema is not None
                else None
            ),
            # The context documents (S3.4b) are readable next to the workspace.
            add_dirs=[session.context_dir] if session.context_dir else [],
            # A read-only profile (M3-D7) isn't offered tools that write at all.
            disallowed_tools=list(WRITE_TOOLS) if profile.read_only else [],
            # A follow-up to a finished run continues its conversation (M3-D25).
            resume=session.resume_session,
        )
        prompt = session.prompt
        if not session.resume_session:
            prompt += _repo_instructions(session.workspace.path)
        try:
            async with self._client_factory(options) as client:
                return await self._converse(client, session, prompt)
        except ClaudeSDKError as error:
            raise RunFailure(f"Claude Code stopped: {error}") from None

    async def _converse(self, client: SdkClient, session: RunSession, prompt: str) -> RunResult:
        sent = 1
        await client.query(prompt)

        async def forward_follow_ups() -> None:
            nonlocal sent
            async for text in session.messages():
                sent += 1
                await client.query(text)

        forwarder = asyncio.create_task(forward_follow_ups())
        answered, summary = 0, None
        output: dict[str, object] | None = None
        tools: dict[str, str] = {}
        try:
            async for message in client.receive_messages():
                if isinstance(message, ResultMessage):
                    answered += 1
                    await session.progress(
                        cost_usd=message.total_cost_usd or 0.0,
                        turns=message.num_turns,
                        session_id=message.session_id,
                    )
                    if message.is_error:
                        raise RunFailure(_result_error(message))
                    summary = message.result
                    if isinstance(message.structured_output, dict):
                        output = message.structured_output  # the last answer's wins
                    if answered >= sent:
                        break
                else:
                    await _log_message(session, message, tools)
        finally:
            forwarder.cancel()
        if session.profile.output_schema is not None and output is None:
            raise RunFailure("the agent didn't return output matching the profile's schema")
        return RunResult(summary=summary, output=output)

    @staticmethod
    def _permission(session: RunSession) -> Any:
        async def can_use_tool(
            tool: str, tool_input: dict[str, Any], context: ToolPermissionContext
        ) -> PermissionResultAllow | PermissionResultDeny:
            allowed, note = await session.authorize(tool, tool_input)
            if allowed:
                return PermissionResultAllow()
            return PermissionResultDeny(message=note or "Not allowed by the user.")

        return can_use_tool


async def _log_message(session: RunSession, message: object, tools: dict[str, str]) -> None:
    if isinstance(message, AssistantMessage):
        for block in message.content:
            if isinstance(block, TextBlock) and block.text.strip():
                await session.log(RunEventKind.MESSAGE, {"text": _cut(block.text)})
            elif isinstance(block, ThinkingBlock) and block.thinking.strip():
                await session.log(RunEventKind.THINKING, {"text": _cut(block.thinking, 2000)})
            elif isinstance(block, ToolUseBlock):
                tools[block.id] = block.name
                await session.log(
                    RunEventKind.TOOL_CALL, {"tool": block.name, "input": _input(block.input)}
                )
    elif isinstance(message, UserMessage) and isinstance(message.content, list):
        for block in message.content:
            if isinstance(block, ToolResultBlock):
                payload: dict[str, JsonValue] = {"tool": tools.get(block.tool_use_id, "tool")}
                key = "error" if block.is_error else "output"
                payload[key] = _cut(_result_text(block.content), 4000)
                await session.log(RunEventKind.TOOL_RESULT, payload)
    elif isinstance(message, SystemMessage) and message.subtype == "init":
        model = message.data.get("model")
        if model:
            await session.log(RunEventKind.MESSAGE, {"text": f"Started with {model}."})


def sdk_mcp_servers(servers: Sequence[McpServerSpec]) -> dict[str, Any]:
    """The run's MCP servers in the SDK's config shape (the CLI connects to them)."""
    config: dict[str, Any] = {}
    for server in servers:
        if server.transport == "stdio":
            config[server.name] = {
                "type": "stdio",
                "command": server.command or "",
                "args": list(server.args),
                "env": dict(server.env),
            }
        else:
            config[server.name] = {
                "type": server.transport,
                "url": server.url or "",
                "headers": dict(server.headers),
            }
    return config


def _repo_instructions(workspace: str | None) -> str:
    """The repository's own CLAUDE.md / AGENTS.md, appended to the prompt (specs/04 §8)."""
    if not workspace:
        return ""
    for name in ("CLAUDE.md", "AGENTS.md"):
        path = Path(workspace) / name
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")[:MAX_CLAUDE_MD]
            return f"\n\n# Instructions from the repository's {name}\n\n{text}"
    return ""


def _result_error(message: ResultMessage) -> str:
    if message.subtype == "error_max_turns":
        return f"stopped after {message.num_turns} turns (the profile's limit)"
    if message.subtype == "error_max_budget_usd":
        return "stopped at the run budget"
    if message.subtype == "error_max_structured_output_retries":
        errors = "; ".join(str(e) for e in (message.errors or []))[:500]
        return "the agent couldn't produce output matching the schema" + (
            f": {errors}" if errors else ""
        )
    return message.result or f"Claude ended with {message.subtype}"


def _result_text(content: object) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [str(c.get("text", "")) for c in content if isinstance(c, Mapping)]
        return "\n".join(p for p in parts if p)
    return str(content)


def _input(tool_input: Mapping[str, Any]) -> dict[str, JsonValue]:
    text = json.dumps(dict(tool_input), default=str)
    if len(text) <= MAX_TEXT:
        loaded: dict[str, JsonValue] = json.loads(text)
        return loaded
    return {"summary": _cut(text)}


def _cut(text: str, limit: int = MAX_TEXT) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"
