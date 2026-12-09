"""Run workspaces (specs/04 §4, M2-D8). Git worktrees arrive with the Claude runtime (S2.2)."""

import asyncio
from pathlib import Path

from work_assistant.platform.agents.application.ports import RunFailure
from work_assistant.platform.agents.domain.profile import WorkspaceKind
from work_assistant.platform.agents.domain.run import AgentRun, Workspace


class LocalWorkspaceManager:
    """Implements ``WorkspaceManager`` under ``<home>`` (``~/.work-assistant``)."""

    def __init__(self, home: Path) -> None:
        self._home = home

    async def prepare(self, run: AgentRun) -> Workspace:
        workspace = run.workspace
        if workspace.kind is WorkspaceKind.NONE or workspace.path:
            return workspace
        if workspace.kind is WorkspaceKind.TEMP_DIR:
            path = self._home / "tmp" / str(run.id)
            await asyncio.to_thread(path.mkdir, parents=True, exist_ok=True)
            return Workspace(workspace.kind, path=str(path))
        raise RunFailure("git worktree runs are not available yet")
