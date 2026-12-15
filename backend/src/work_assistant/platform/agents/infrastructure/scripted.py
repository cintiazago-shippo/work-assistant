"""The scripted runtime: replays a profile's script, no AI involved. Used by the "Demo"
profile (to try the agent screens) and by tests; it goes through the same policy and
approvals as a real agent.

Script steps (YAML):
    - say: "text"                       # assistant message
    - think: "text"                     # thinking summary
    - tool: Bash                        # a tool call, checked by the approval policy
      input: {command: "git push"}
      result: "pushed"
      exec: true                        # really run this Bash command in the workspace
                                        # (tests and demos that commit, S3.5)
    - cost: 0.05                        # running cost (USD) and one more turn
    - wait_message: true                # wait for a follow-up message, then echo it
    - fail: "reason"                    # end with a failure
    - summary: "text"                   # final summary (last step)
    - output: {...}                     # structured output (profiles with output_schema)
    - delay: 0.3                        # seconds between steps from here on
"""

import asyncio
from collections.abc import Mapping
from typing import Any

from work_assistant.platform.agents.application.ports import (
    RunFailure,
    RunResult,
    RunSession,
)
from work_assistant.platform.agents.domain.profile import Runtime
from work_assistant.platform.agents.domain.run import RunEventKind


class ScriptedRunner:
    def __init__(self, default_delay: float = 0.3) -> None:
        self._default_delay = default_delay

    @property
    def runtime(self) -> Runtime:
        return Runtime.SCRIPTED

    async def run(self, session: RunSession) -> RunResult:
        delay = self._default_delay
        cost, turns, summary = 0.0, 0, None
        output: dict[str, object] | None = None
        messages = session.messages()
        await self._start(session)
        await session.log(RunEventKind.MESSAGE, {"text": f"Instructions: {session.prompt}"})
        for raw in session.profile.script:
            step: dict[str, Any] = dict(raw)
            if "delay" in step:
                delay = float(step["delay"])
                continue
            if delay:
                await asyncio.sleep(delay)
            if "say" in step:
                await session.log(RunEventKind.MESSAGE, {"text": str(step["say"])})
            elif "think" in step:
                await session.log(RunEventKind.THINKING, {"text": str(step["think"])})
            elif "tool" in step:
                await self._tool(session, step)
            elif "cost" in step:
                cost += float(step["cost"])
                turns += 1
                await session.progress(
                    cost_usd=cost, turns=turns, session_id=f"scripted-{session.run_id}"
                )
            elif "wait_message" in step:
                text = await anext(messages)
                await session.log(RunEventKind.MESSAGE, {"text": f"Got it: {text}"})
            elif "fail" in step:
                raise RunFailure(str(step["fail"]))
            elif "summary" in step:
                summary = str(step["summary"])
            elif "output" in step:
                if not isinstance(step["output"], Mapping):
                    raise RunFailure("a scripted output must be a mapping")
                output = dict(step["output"])
        return RunResult(summary=summary, output=output)

    @staticmethod
    async def _start(session: RunSession) -> None:
        if session.resume_session:
            await session.log(
                RunEventKind.MESSAGE, {"text": f"Resumed from {session.resume_session}"}
            )

    async def _tool(self, session: RunSession, step: Mapping[str, Any]) -> None:
        tool = str(step["tool"])
        tool_input = dict(step.get("input") or {})
        await session.log(RunEventKind.TOOL_CALL, {"tool": tool, "input": tool_input})
        allowed, note = await session.authorize(tool, tool_input)
        if allowed and step.get("exec"):
            result = await self._exec(session, tool, tool_input)
            await session.log(RunEventKind.TOOL_RESULT, {"tool": tool, "output": result})
        elif allowed:
            result = str(step.get("result", "ok"))
            await session.log(RunEventKind.TOOL_RESULT, {"tool": tool, "output": result})
        else:
            reason = f"not allowed{': ' + note if note else ''}"
            await session.log(RunEventKind.TOOL_RESULT, {"tool": tool, "error": reason})

    @staticmethod
    async def _exec(session: RunSession, tool: str, tool_input: Mapping[str, Any]) -> str:
        """Run a scripted Bash command in the run's worktree, after the policy allowed it."""
        command = str(tool_input.get("command") or "")
        if tool != "Bash" or not command or not session.workspace.path:
            raise RunFailure("only a Bash command with a workspace can be executed")
        process = await asyncio.create_subprocess_exec(
            "bash",
            "-c",
            command,
            cwd=session.workspace.path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), 60)
        text = output.decode(errors="replace").strip()[:4000]
        if process.returncode:
            raise RunFailure(f"{command} failed: {text}")
        return text or "ok"
