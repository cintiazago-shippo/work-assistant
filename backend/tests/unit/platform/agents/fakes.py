"""Fakes for the Claude runtime: a scripted SDK client and a recording run session."""

import asyncio
from collections.abc import AsyncIterator, Mapping
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    PermissionResultAllow,
    ResultMessage,
    TextBlock,
    ToolPermissionContext,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from work_assistant.platform.agents.application.ports import (
    ClaudeCli,
    ClaudeCredential,
    McpServerSpec,
)
from work_assistant.platform.agents.domain.policy import PolicyDecision, decide
from work_assistant.platform.agents.domain.profile import AgentProfile, Runtime
from work_assistant.platform.agents.domain.run import Workspace


def text(value: str) -> AssistantMessage:
    return AssistantMessage(content=[TextBlock(value)], model="claude-test")


def tool_use(tool_id: str, name: str, **tool_input: Any) -> AssistantMessage:
    return AssistantMessage(content=[ToolUseBlock(tool_id, name, tool_input)], model="claude-test")


def tool_result(tool_id: str, output: str, error: bool = False) -> UserMessage:
    return UserMessage(content=[ToolResultBlock(tool_id, output, error)])


def result(
    summary: str = "Done",
    cost: float = 0.1,
    subtype: str = "success",
    structured_output: object = None,
    errors: list[str] | None = None,
) -> ResultMessage:
    return ResultMessage(
        structured_output=structured_output,
        errors=errors,
        subtype=subtype,
        duration_ms=1,
        duration_api_ms=1,
        is_error=subtype != "success",
        num_turns=2,
        session_id="session-1",
        total_cost_usd=cost,
        result=summary,
    )


class FakeClient:
    """Plays a list of messages per query. A ``ToolUseBlock`` goes through ``can_use_tool``
    first, like the real CLI; if denied, the tool result says so."""

    def __init__(self, options: ClaudeAgentOptions, turns: list[list[object]]) -> None:
        self.options = options
        self.turns = list(turns)
        self.queries: list[str] = []
        self.permission_answers: list[object] = []
        self._outbox: asyncio.Queue[object] = asyncio.Queue()

    async def __aenter__(self) -> "FakeClient":
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def query(self, prompt: str) -> None:
        self.queries.append(prompt)
        script: list[object] = self.turns.pop(0) if self.turns else [result()]
        asyncio.get_running_loop().create_task(self._play(script))

    async def _play(self, script: list[object]) -> None:
        for message in script:
            await asyncio.sleep(0.005)  # like the real CLI, answers take a moment
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, ToolUseBlock) and self.options.can_use_tool:
                        await self._outbox.put(message)
                        answer = await self.options.can_use_tool(
                            block.name, block.input, ToolPermissionContext(tool_use_id=block.id)
                        )
                        self.permission_answers.append(answer)
                        if not isinstance(answer, PermissionResultAllow):
                            await self._outbox.put(
                                tool_result(block.id, f"denied: {answer.message}", error=True)
                            )
                        break
                else:
                    await self._outbox.put(message)
                continue
            await self._outbox.put(message)

    async def receive_messages(self) -> AsyncIterator[object]:
        while True:
            yield await self._outbox.get()


class FakeCredentials:
    def __init__(self, credential: ClaudeCredential | None) -> None:
        self.credential = credential

    def get(self) -> ClaudeCredential | None:
        return self.credential

    def save(self, token: str) -> ClaudeCredential:
        raise NotImplementedError

    def clear(self) -> None:
        self.credential = None


INSTALLED = ClaudeCli("/usr/local/bin/claude", "2.1.0")


class FakeCli:
    def __init__(self, cli: ClaudeCli | None = INSTALLED) -> None:
        self.cli = cli

    def locate(self) -> ClaudeCli | None:
        return self.cli


OAUTH = ClaudeCredential("oauth_token", "sk-ant-oat01-test", "keychain")

GENERAL = AgentProfile(
    id="general",
    name="General",
    description="",
    runtime=Runtime.CLAUDE,
    prompt="{{ instructions }}",
    shell_allowlist=("pytest",),
)


class RecordingSession:
    """A ``RunSession`` that records the log and answers approvals as told."""

    def __init__(
        self,
        workspace: str | None = "/w",
        answers: dict[str, bool] | None = None,
        follow_ups: list[str] | None = None,
        profile: AgentProfile = GENERAL,
        mcp_servers: tuple[McpServerSpec, ...] = (),
        *,
        resume_session: str | None = None,
    ) -> None:
        self.mcp_servers = mcp_servers
        self.resume_session = resume_session
        self.lines: list[tuple[str, Mapping[str, object]]] = []
        self.asked: list[str] = []
        self.progress_calls: list[tuple[float, int, str | None]] = []
        self._answers = answers or {}
        self._follow_ups = follow_ups or []
        self._profile = profile
        self._workspace = Workspace(profile.workspace, path=workspace)

    @property
    def run_id(self) -> str:
        return "run_1"

    @property
    def profile(self) -> AgentProfile:
        return self._profile

    @property
    def prompt(self) -> str:
        return "Fix the test"

    @property
    def workspace(self) -> Workspace:
        return self._workspace

    context_dir: str | None = None

    async def log(self, kind: str, payload: Mapping[str, Any]) -> None:
        self.lines.append((kind, payload))

    def decide(self, tool: str, tool_input: Mapping[str, object]) -> PolicyDecision:
        return decide(tool, tool_input, workspace=self._workspace.path)

    async def authorize(
        self, tool: str, tool_input: Mapping[str, object]
    ) -> tuple[bool, str | None]:
        command = str(tool_input.get("command", tool))
        self.asked.append(command)
        return self._answers.get(command, True), "no thanks"

    async def progress(self, *, cost_usd: float, turns: int, session_id: str | None) -> None:
        self.progress_calls.append((cost_usd, turns, session_id))

    async def messages(self) -> AsyncIterator[str]:
        for text_ in self._follow_ups:
            await asyncio.sleep(0)
            yield text_
        await asyncio.Event().wait()  # then nothing more
