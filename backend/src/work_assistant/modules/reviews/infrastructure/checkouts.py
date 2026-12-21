"""``LocalCheckouts``: the PR's repo cloned under ``WA_REPOS_ROOT`` and its head fetched (S5.3,
M5-D3). Read-only for the clone: ``git fetch`` adds objects, nothing else changes (no branch,
no ref of ours is left behind)."""

import asyncio
import os
import re
import time
from pathlib import Path

import structlog

from work_assistant.modules.reviews.application.ports import Checkout
from work_assistant.modules.reviews.domain.review_request import PrRef

log = structlog.get_logger(__name__)

#: How deep under the root clones are looked for (``shippo/label-service`` is two levels).
MAX_DEPTH = 2
#: The clones found are kept this long.
SCAN_TTL_S = 24 * 3600.0
FETCH_TIMEOUT_S = 120.0
_GITHUB_REMOTE = re.compile(
    r"^(?:git@github\.com:|ssh://git@github\.com/|https://github\.com/)"
    r"(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?/?$"
)


def github_repo(remote_url: str) -> tuple[str, str] | None:
    """``(owner, repo)`` in lower case for a GitHub remote, else None."""
    match = _GITHUB_REMOTE.match(remote_url.strip())
    return (match["owner"].lower(), match["repo"].lower()) if match else None


async def _git(*args: str, cwd: Path, limit_s: float = 30) -> tuple[int, str]:
    process = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    try:
        out, _ = await asyncio.wait_for(process.communicate(), limit_s)
    except TimeoutError:
        process.kill()
        await process.wait()
        return 124, "timed out"
    return process.returncode or 0, out.decode(errors="replace").strip()


class GitCheckouts:
    """Implements ``LocalCheckouts``."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._clones: tuple[dict[tuple[str, str], Path], float] | None = None

    async def fetch(self, pr: PrRef) -> Checkout:
        clone = (await self._scan()).get((pr.owner.lower(), pr.repo.lower()))
        if clone is None:
            shown = str(self._root).replace(str(Path.home()), "~", 1)
            return Checkout(note=f"no clone of {pr.owner}/{pr.repo} under {shown}")
        code, out = await _git(
            "fetch",
            "--no-tags",
            "origin",
            f"pull/{pr.number}/head",
            cwd=clone,
            limit_s=FETCH_TIMEOUT_S,
        )
        if code != 0:
            log.info("reviews.fetch_failed", pr=str(pr), output=out[-500:])
            return Checkout(note=f"couldn't fetch the PR into {clone.name}")
        code, sha = await _git("rev-parse", "FETCH_HEAD^{commit}", cwd=clone)
        if code != 0:
            return Checkout(note=f"couldn't fetch the PR into {clone.name}")
        return Checkout(repo_path=str(clone), commit=sha)

    async def _scan(self) -> dict[tuple[str, str], Path]:
        if self._clones and self._clones[1] > time.monotonic():
            return self._clones[0]
        root = await asyncio.to_thread(self._root.expanduser)
        candidates = await asyncio.to_thread(_git_dirs, root)
        clones: dict[tuple[str, str], Path] = {}
        for path in candidates:
            code, url = await _git("config", "--get", "remote.origin.url", cwd=path)
            repo = github_repo(url) if code == 0 else None
            if repo and repo not in clones:
                clones[repo] = path
        self._clones = (clones, time.monotonic() + SCAN_TTL_S)
        return clones


def _git_dirs(root: Path) -> list[Path]:
    """Folders with a ``.git`` up to ``MAX_DEPTH`` below ``root``; hidden ones and links
    skipped."""
    found: list[Path] = []

    def walk(folder: Path, depth: int) -> None:
        try:
            children = sorted(p for p in folder.iterdir() if p.is_dir() and not p.is_symlink())
        except OSError:
            return
        for child in children:
            if child.name.startswith("."):
                continue
            if (child / ".git").exists():
                found.append(child)
            elif depth < MAX_DEPTH:
                walk(child, depth + 1)

    walk(root, 1)
    return found
