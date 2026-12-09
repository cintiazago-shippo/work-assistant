"""The Claude runtime adapter with a fake SDK client (ADR-0002, M2-D6/D7)."""

from pathlib import Path

import pytest
from claude_agent_sdk import ClaudeAgentOptions

from tests.unit.platform.agents.fakes import (
    OAUTH,
    FakeCli,
    FakeClient,
    FakeCredentials,
    RecordingSession,
    result,
    text,
    tool_result,
    tool_use,
)
from work_assistant.platform.agents.application.ports import (
    ClaudeCredential,
    McpServerSpec,
    RunFailure,
)
from work_assistant.platform.agents.infrastructure.claude_runtime import ClaudeSdkRunner


def runner_with(
    turns: list[list[object]], clients: list[FakeClient], **kwargs: object
) -> ClaudeSdkRunner:
    def factory(options: ClaudeAgentOptions) -> FakeClient:
        client = FakeClient(options, turns)
        clients.append(client)
        return client

    return ClaudeSdkRunner(
        kwargs.get("credentials", FakeCredentials(OAUTH)),  # type: ignore[arg-type]
        kwargs.get("cli", FakeCli()),  # type: ignore[arg-type]
        client_factory=factory,
    )


async def test_messages_tools_and_the_result_become_the_run_log() -> None:
    clients: list[FakeClient] = []
    runner = runner_with(
        [
            [
                text("Let me run the tests."),
                tool_use("t1", "Bash", command="pytest -q"),
                tool_result("t1", "3 passed"),
                result("All tests pass.", cost=0.12),
            ]
        ],
        clients,
    )
    session = RecordingSession()

    outcome = await runner.run(session)

    assert outcome.summary == "All tests pass."
    assert session.lines == [
        ("message", {"text": "Let me run the tests."}),
        ("tool_call", {"tool": "Bash", "input": {"command": "pytest -q"}}),
        ("tool_result", {"tool": "Bash", "output": "3 passed"}),
    ]
    assert session.progress_calls == [(0.12, 2, "session-1")]
    assert session.asked == ["pytest -q"]  # every tool call goes through the policy


async def test_options_use_only_our_policy_and_the_login_token(tmp_path: Path) -> None:
    (tmp_path / "CLAUDE.md").write_text("Run make check before committing.")
    clients: list[FakeClient] = []
    runner = runner_with([[result()]], clients)

    await runner.run(RecordingSession(workspace=str(tmp_path)))

    options = clients[0].options
    assert options.setting_sources == []  # no allow rules from ~/.claude or the repo
    assert options.permission_mode == "default"
    assert options.cwd == str(tmp_path)
    assert options.cli_path == "/usr/local/bin/claude"
    assert options.env["CLAUDE_CODE_OAUTH_TOKEN"] == "sk-ant-oat01-test"
    assert options.env["ANTHROPIC_API_KEY"] == ""
    assert options.max_budget_usd == 5.0
    assert clients[0].queries[0].startswith("Fix the test")
    assert "Run make check before committing." in clients[0].queries[0]


async def test_an_api_key_is_passed_as_such() -> None:
    clients: list[FakeClient] = []
    key = ClaudeCredential("api_key", "sk-ant-api03-x", "environment")
    runner = runner_with([[result()]], clients, credentials=FakeCredentials(key))

    await runner.run(RecordingSession())

    assert clients[0].options.env["ANTHROPIC_API_KEY"] == "sk-ant-api03-x"


async def test_a_denied_tool_is_told_to_claude() -> None:
    clients: list[FakeClient] = []
    runner = runner_with(
        [[tool_use("t1", "Bash", command="git push origin wa/x"), result("Not pushed.")]],
        clients,
    )
    session = RecordingSession(answers={"git push origin wa/x": False})

    await runner.run(session)

    [answer] = clients[0].permission_answers
    assert answer.message == "no thanks"  # type: ignore[attr-defined]
    assert ("tool_result", {"tool": "Bash", "error": "denied: no thanks"}) in session.lines


async def test_follow_ups_are_sent_and_answered_before_the_run_ends() -> None:
    clients: list[FakeClient] = []
    runner = runner_with(
        [[text("Working"), result("first")], [text("Also done"), result("second")]], clients
    )
    session = RecordingSession(follow_ups=["Also update the README"])

    outcome = await runner.run(session)

    assert clients[0].queries[1:] == ["Also update the README"]
    assert outcome.summary == "second"


@pytest.mark.parametrize(
    ("subtype", "message"),
    [("error_max_turns", "stopped after 2 turns"), ("error_during_execution", "boom")],
)
async def test_errors_fail_the_run(subtype: str, message: str) -> None:
    runner = runner_with([[result("boom", subtype=subtype)]], [])

    with pytest.raises(RunFailure, match=message):
        await runner.run(RecordingSession())


async def test_without_a_token_or_the_cli_the_run_says_what_to_do() -> None:
    with pytest.raises(RunFailure, match="claude setup-token"):
        await runner_with([], [], credentials=FakeCredentials(None)).run(RecordingSession())
    with pytest.raises(RunFailure, match="not installed"):
        await runner_with([], [], cli=FakeCli(None)).run(RecordingSession())


async def test_m2_d13_the_runs_mcp_servers_are_given_to_claude() -> None:
    clients: list[FakeClient] = []
    servers = (
        McpServerSpec("linear", "stdio", command="npx", args=("linear-mcp",), env={"K": "v"}),
        McpServerSpec("nr", "http", url="https://mcp.newrelic.com/mcp/", headers={"Api-Key": "x"}),
    )
    await runner_with([[result()]], clients).run(RecordingSession(mcp_servers=servers))

    assert clients[0].options.mcp_servers == {
        "linear": {"type": "stdio", "command": "npx", "args": ["linear-mcp"], "env": {"K": "v"}},
        "nr": {"type": "http", "url": "https://mcp.newrelic.com/mcp/", "headers": {"Api-Key": "x"}},
    }
