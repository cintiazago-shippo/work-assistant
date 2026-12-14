"""Finds git repositories under the repos root (``~/dev/projects``, D3, M3-D9).

A repo is a folder with a ``.git`` directory, at the top level or one level down (an
``org/`` folder of repos). Hidden folders, ``node_modules`` and symbolic links are skipped,
so every path found is inside the root. The base branch is the ``origin`` remote's default
(``origin/HEAD``), else ``main`` or ``master`` if they exist, else the current branch. The
result is kept in memory until refreshed.
"""

import asyncio
import re
from pathlib import Path

import structlog

from work_assistant.modules.tasks.application.ports import RepoScan
from work_assistant.modules.tasks.domain.repos import LocalRepo
from work_assistant.shared_kernel.application.ports import Clock

log = structlog.get_logger(__name__)

MAX_REPOS = 500
_PARALLEL = 8
_TIMEOUT_S = 10.0
_SKIP = frozenset({"node_modules", "__pycache__", "venv", "vendor"})
_GITHUB = re.compile(r"github\.com[:/](?P<owner>[\w.-]+)/(?P<name>[\w.-]+?)(?:\.git)?/?$")


async def _git(path: Path, *args: str) -> str | None:
    """Output of ``git -C <path> …``, or None if it failed or took too long."""
    try:
        process = await asyncio.create_subprocess_exec(
            "git",
            "-C",
            str(path),
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError:
        return None
    try:
        output, _ = await asyncio.wait_for(process.communicate(), _TIMEOUT_S)
    except TimeoutError:
        process.kill()
        return None
    text = output.decode(errors="replace").strip()
    return text if process.returncode == 0 and text else None


def _is_repo(folder: Path) -> bool:
    return (folder / ".git").is_dir()


def _folders(parent: Path) -> list[Path]:
    try:
        children = sorted(parent.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return []
    return [
        c
        for c in children
        if not c.name.startswith(".") and c.name not in _SKIP and not c.is_symlink() and c.is_dir()
    ]


def find_repo_folders(root: Path) -> list[Path]:
    """Blocking: repo folders at the top level of ``root`` or one level down."""
    found: list[Path] = []
    for child in _folders(root):
        if _is_repo(child):
            found.append(child)
        else:
            found.extend(g for g in _folders(child) if _is_repo(g))
        if len(found) >= MAX_REPOS:
            return found[:MAX_REPOS]
    return found


def github_remote(url: str | None) -> str | None:
    match = _GITHUB.search(url or "")
    return f"{match['owner']}/{match['name']}" if match else None


async def describe(folder: Path) -> LocalRepo:
    default = await _git(folder, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    branch = default.split("/", 1)[1] if default and "/" in default else None
    for candidate in ("main", "master"):
        if branch is None and await _git(
            folder, "rev-parse", "--verify", "--quiet", f"refs/heads/{candidate}"
        ):
            branch = candidate
    if branch is None:
        branch = await _git(folder, "branch", "--show-current") or "main"
    remote = github_remote(await _git(folder, "remote", "get-url", "origin"))
    return LocalRepo(path=str(folder), name=folder.name, base_branch=branch, remote=remote)


class GitRepoScanner:
    """Implements ``RepoScanner``."""

    def __init__(self, root: Path, clock: Clock) -> None:
        self._root = root.expanduser()
        self._clock = clock
        self._scan: RepoScan | None = None
        self._lock = asyncio.Lock()

    async def scan(self, *, refresh: bool = False) -> RepoScan:
        async with self._lock:
            if self._scan is None or refresh:
                self._scan = await self._run()
            return self._scan

    async def _run(self) -> RepoScan:
        root = self._root
        exists = await asyncio.to_thread(root.is_dir)
        folders = await asyncio.to_thread(find_repo_folders, root) if exists else []
        gate = asyncio.Semaphore(_PARALLEL)

        async def one(folder: Path) -> LocalRepo:
            async with gate:
                return await describe(folder)

        repos = tuple(await asyncio.gather(*(one(f) for f in folders)))
        log.info("tasks.repos_scanned", root=str(root), repos=len(repos))
        return RepoScan(str(root), exists, self._clock.now(), repos)
