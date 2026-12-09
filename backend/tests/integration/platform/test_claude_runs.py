"""The exit criterion of M2 with a real git worktree and a scripted Claude client:
run the general profile on a repository, approve the push, finish (M2-D6..D8)."""

import asyncio
import subprocess
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from claude_agent_sdk import ClaudeAgentOptions
from fastapi import FastAPI
from pydantic import SecretStr

from tests.conftest import TEST_TOKEN
from tests.unit.platform.agents.fakes import (
    OAUTH,
    FakeCli,
    FakeClient,
    FakeCredentials,
    result,
    text,
    tool_result,
    tool_use,
)
from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings
from work_assistant.platform.agents.domain.profile import Runtime
from work_assistant.platform.agents.infrastructure.claude_runtime import ClaudeSdkRunner
from work_assistant.shared_kernel.infrastructure.db import Database

RUNS = "/api/v1/agents/runs"


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(  # noqa: S603 - test helper, fixed git commands
        ["git", *args],  # noqa: S607
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A clone of a bare 'origin' with a main branch."""
    origin, clone = tmp_path / "origin.git", tmp_path / "api"
    git("init", "--bare", "-b", "main", str(origin), cwd=tmp_path)
    git("clone", str(origin), str(clone), cwd=tmp_path)
    for key, value in (("user.email", "t@t"), ("user.name", "T")):
        git("config", key, value, cwd=clone)
    (clone / "README.md").write_text("# api\n")
    (clone / "CLAUDE.md").write_text("Run make check.\n")
    git("add", ".", cwd=clone)
    git("commit", "-m", "init", cwd=clone)
    git("push", "origin", "main", cwd=clone)
    return clone


@pytest.fixture
async def app(db: Database, migrated: str, tmp_path: Path) -> AsyncIterator[FastAPI]:
    application = create_app(
        Settings(
            session_token=SecretStr(TEST_TOKEN),
            database_url=migrated,
            log_json=False,
            timezone="America/Sao_Paulo",
            data_dir=tmp_path / "home",
            _env_file=None,
        )
    )
    async with application.router.lifespan_context(application):
        yield application


async def test_general_profile_in_a_worktree_asks_before_pushing(
    app: FastAPI, repo: Path, tmp_path: Path
) -> None:
    clients: list[FakeClient] = []

    def claude(options: ClaudeAgentOptions) -> FakeClient:
        branch = git("branch", "--show-current", cwd=Path(str(options.cwd)))
        client = FakeClient(
            options,
            [
                [
                    text("I'll add a usage section."),
                    tool_use("t1", "Edit", file_path="README.md"),
                    tool_result("t1", "edited"),
                    tool_use("t2", "Bash", command=f"git push -u origin {branch}"),
                    tool_result("t2", "pushed"),
                    result("Added a usage section and pushed.", cost=0.3),
                ]
            ],
        )
        clients.append(client)
        return client

    [agents] = [m for m in app.state.application.modules if m.module.name == "agents"]
    agents.container.supervisor()._runners[Runtime.CLAUDE] = ClaudeSdkRunner(
        FakeCredentials(OAUTH),
        FakeCli(),
        client_factory=claude,
    )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://t",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
    ) as client:
        started = await client.post(
            RUNS,
            json={
                "profile": "general",
                "title": "Add usage docs",
                "instructions": "Add a usage section to the README",
                "repo_path": str(repo),
            },
        )
        run_id = started.json()["id"]

        async def current() -> dict[str, Any]:
            body: dict[str, Any] = (await client.get(f"{RUNS}/{run_id}")).json()
            return body

        for _ in range(200):
            if (await current())["status"] == "waiting_approval":
                break
            await asyncio.sleep(0.025)
        waiting = await current()
        assert waiting["status"] == "waiting_approval", waiting

        # A real worktree on a new branch from origin/main, outside my checkout.
        workspace = waiting["workspace"]
        assert workspace["path"] == str(tmp_path / "home" / "worktrees" / run_id)
        assert workspace["branch"].startswith("wa/add-usage-docs-")
        assert workspace["base_branch"] == "main"
        assert workspace["path"] in git("worktree", "list", cwd=repo)
        assert git("branch", "--show-current", cwd=repo) == "main"  # my checkout untouched

        # The edit inside the worktree went through without asking; the push asks.
        [approval] = waiting["approvals"]
        assert approval["action"] == "git push"
        assert approval["detail"] == f"git push -u origin {workspace['branch']}"
        assert "Run make check." in clients[0].queries[0]  # the repo's CLAUDE.md

        await client.post(
            f"{RUNS}/{run_id}/approvals/{approval['id']}:answer", json={"approved": True}
        )
        for _ in range(200):
            if (await current())["status"] == "succeeded":
                break
            await asyncio.sleep(0.025)
        done = await current()
        assert (done["status"], done["summary"], done["cost_usd"]) == (
            "succeeded",
            "Added a usage section and pushed.",
            0.3,
        )

        # Discard: the worktree goes, the branch stays.
        discarded = (await client.post(f"{RUNS}/{run_id}:discard")).json()
        assert discarded["workspace"]["path"] is None
        assert discarded["workspace"]["branch"] == workspace["branch"]
        assert not await asyncio.to_thread(Path(workspace["path"]).exists)
        assert workspace["path"] not in git("worktree", "list", cwd=repo)
        assert workspace["branch"] in git("branch", "--list", workspace["branch"], cwd=repo)


async def test_a_folder_that_is_not_a_repository_fails_clearly(
    app: FastAPI, tmp_path: Path
) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://t",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
    ) as client:
        started = await client.post(
            RUNS,
            json={"profile": "general", "instructions": "x", "repo_path": str(tmp_path)},
        )
        run_id = started.json()["id"]
        for _ in range(200):
            run = (await client.get(f"{RUNS}/{run_id}")).json()
            if run["status"] == "failed":
                break
            await asyncio.sleep(0.025)
        assert run["status_reason"] == f"{tmp_path} is not a git repository"
