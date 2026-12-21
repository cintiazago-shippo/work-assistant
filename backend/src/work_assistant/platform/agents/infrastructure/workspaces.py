"""Run workspaces (specs/04 §4, M2-D8): code runs work in their own git worktree under
``~/.work-assistant/worktrees/<run-id>``, on a new branch ``wa/<title>-<id>`` from the
repository's default branch — never in my checkout.

Read-only runs (planner, M3-D16) get ``~/.work-assistant/worktrees/<run-id>/<repo>``: a
*detached* worktree of each repo at its base branch — no branch, nothing to push."""

import asyncio
import os
import re
import shutil
from pathlib import Path

import structlog

from work_assistant.platform.agents.application.ports import RunFailure
from work_assistant.platform.agents.domain.profile import WorkspaceKind
from work_assistant.platform.agents.domain.run import AgentRun, RepoRef, Workspace, repo_folders

log = structlog.get_logger(__name__)


def branch_name(title: str, run_id: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].strip("-") or "run"
    return f"wa/{slug}-{run_id[-6:]}"


async def _git(*args: str, cwd: str | None = None, limit_s: float = 60) -> tuple[int, str]:
    process = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), limit_s)
    except TimeoutError:
        process.kill()
        return 124, f"git {' '.join(args)} timed out"
    return process.returncode or 0, output.decode(errors="replace").strip()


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
        if workspace.kind is WorkspaceKind.GIT_WORKTREE_READONLY:
            return await self._read_only(run, workspace)
        return await self._worktree(run, workspace)

    async def _read_only(self, run: AgentRun, workspace: Workspace) -> Workspace:
        root = self._home / "worktrees" / str(run.id)
        await asyncio.to_thread(root.mkdir, parents=True, exist_ok=True)
        points = [await self._start_point(r.path, r.base_branch) for r in workspace.repos]
        if workspace.start_point:  # one repo, at a commit the caller fetched (S5.3)
            top, _, base = points[0]
            points[0] = (top, workspace.start_point, base)
        resolved = [RepoRef(top, base) for top, _, base in points]
        made: list[RepoRef] = []
        for (top, start, base), folder in zip(points, repo_folders(resolved), strict=True):
            code, output = await _git(
                "worktree", "add", "--detach", str(root / folder), start, cwd=top
            )
            if code != 0:
                await self._undo(root, made)
                raise RunFailure(f"could not check out {top} at {base}: {output}")
            made.append(RepoRef(top, base))
        log.info("agents.readonly_worktrees_created", run_id=str(run.id), path=str(root))
        first, *rest = resolved
        return Workspace(
            workspace.kind,
            repo_path=first.path,
            base_branch=first.base_branch,
            path=str(root),
            extra_repos=tuple(rest),
        )

    async def _undo(self, root: Path, made: list[RepoRef]) -> None:
        if made:
            first, *rest = made
            kind = WorkspaceKind.GIT_WORKTREE_READONLY
            await self.remove(
                Workspace(kind, repo_path=first.path, path=str(root), extra_repos=tuple(rest))
            )
        else:
            await asyncio.to_thread(shutil.rmtree, root, ignore_errors=True)

    async def _start_point(self, repo_path: str, base: str | None) -> tuple[str, str, str]:
        """``(top level, start ref, base branch)``: the latest remote state when it can."""
        path = await asyncio.to_thread(os.path.expanduser, repo_path)
        code, top = await _git("rev-parse", "--show-toplevel", cwd=path)
        if code != 0:
            raise RunFailure(f"{repo_path} is not a git repository")
        base = base or await self._default_branch(top)
        # Best effort: the latest remote state. Offline, the last fetched one still beats a
        # local branch, which may not exist (the base often lives only on the remote).
        await _git("fetch", "origin", base, cwd=top, limit_s=120)
        remote, _ = await _git("rev-parse", "--verify", "--quiet", f"origin/{base}", cwd=top)
        return top, (f"origin/{base}" if remote == 0 else base), base

    async def _worktree(self, run: AgentRun, workspace: Workspace) -> Workspace:
        top, start, base = await self._start_point(workspace.repo_path or "", workspace.base_branch)
        branch = workspace.branch or branch_name(run.title, str(run.id))
        if (await _git("check-ref-format", "--branch", branch, cwd=top))[0] != 0:
            raise RunFailure(f"{branch!r} is not a valid branch name")
        path = self._home / "worktrees" / str(run.id)
        await asyncio.to_thread(path.parent.mkdir, parents=True, exist_ok=True)
        exists = (await _git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=top))[
            0
        ] == 0
        if exists:
            # A step run again (S3.5): its branch as it is, with the commits made so far.
            args: tuple[str, ...] = ("worktree", "add", str(path), branch)
        else:
            if workspace.start_point:
                # The previous step's local branch (M3-D2): worktrees share the repo's refs.
                start = workspace.start_point
                code, _ = await _git("rev-parse", "--verify", "--quiet", start, cwd=top)
                if code != 0:
                    raise RunFailure(f"{start} doesn't exist in {top}: it can't start from it")
            args = ("worktree", "add", "-b", branch, str(path), start)
        code, output = await _git(*args, cwd=top)
        if code != 0:
            raise RunFailure(f"could not create the worktree: {output}")
        log.info("agents.worktree_created", run_id=str(run.id), path=str(path), branch=branch)
        return Workspace(
            workspace.kind,
            repo_path=top,
            base_branch=base,
            branch=branch,
            path=str(path),
            start_point=workspace.start_point,
        )

    async def remove(self, workspace: Workspace) -> None:
        if not workspace.path:
            return
        path, home = await asyncio.to_thread(
            lambda: (Path(workspace.path or "").resolve(), self._home.resolve())
        )
        if not path.is_relative_to(home):  # only what we created
            raise RunFailure(f"{path} is not a workspace of this app")
        if workspace.kind is WorkspaceKind.GIT_WORKTREE_READONLY:
            for repo, folder in zip(workspace.repos, repo_folders(workspace.repos), strict=True):
                await _git("worktree", "remove", "--force", str(path / folder), cwd=repo.path)
                await _git("worktree", "prune", cwd=repo.path)
            await asyncio.to_thread(shutil.rmtree, path, ignore_errors=True)
            return
        if workspace.kind is WorkspaceKind.GIT_WORKTREE and workspace.repo_path:
            code, output = await _git(
                "worktree", "remove", "--force", str(path), cwd=workspace.repo_path
            )
            if code == 0 or not await asyncio.to_thread(path.exists):
                await _git("worktree", "prune", cwd=workspace.repo_path)
                return
            log.warning("agents.worktree_remove_failed", path=str(path), output=output)
        await asyncio.to_thread(shutil.rmtree, path, ignore_errors=True)

    # ------------------------------------------------------------------ context (S3.4b)

    def _context(self, run_id: str) -> Path:
        return self._home / "runs" / run_id / "context"

    async def adopt_context(self, folder: str, run_id: str) -> str:
        source, home = await asyncio.to_thread(
            lambda: (Path(folder).resolve(), self._home.resolve())
        )
        if not source.is_relative_to(home) or not await asyncio.to_thread(source.is_dir):
            raise RunFailure(f"{folder} is not a context folder of this app")
        target = self._context(run_id)
        await asyncio.to_thread(target.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(shutil.move, str(source), str(target))
        return str(target)

    def context_path(self, run_id: str) -> str | None:
        path = self._context(run_id)
        return str(path) if path.is_dir() else None

    async def remove_context(self, run_id: str) -> None:
        await asyncio.to_thread(shutil.rmtree, self._home / "runs" / run_id, ignore_errors=True)

    @staticmethod
    async def _default_branch(repo: str) -> str:
        code, ref = await _git("symbolic-ref", "--short", "refs/remotes/origin/HEAD", cwd=repo)
        if code == 0 and ref.startswith("origin/"):
            return ref.removeprefix("origin/")
        code, current = await _git("branch", "--show-current", cwd=repo)
        return current if code == 0 and current else "main"
