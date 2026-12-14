"""Real git repositories in a temp folder, for the repo scanner (TSK-FR-02)."""

import subprocess
from pathlib import Path

_IDENTITY = [
    "-c",
    "user.email=test@example.com",
    "-c",
    "user.name=Test",
    "-c",
    "commit.gpgsign=false",
]


def git(cwd: Path, *args: str) -> None:
    subprocess.run(  # noqa: S603 - test helper, fixed git commands
        ["git", *_IDENTITY, *args],  # noqa: S607
        cwd=cwd,
        check=True,
        capture_output=True,
    )


def make_repo(
    path: Path, *, branch: str = "main", origin: str | None = None, origin_head: str | None = None
) -> Path:
    """A repo with one commit on ``branch``; ``origin_head`` sets ``origin/HEAD``."""
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", branch)
    (path / "README.md").write_text(path.name)
    git(path, "add", "README.md")
    git(path, "commit", "-q", "-m", "init")
    if origin:
        git(path, "remote", "add", "origin", origin)
    if origin_head:
        git(path, "update-ref", f"refs/remotes/origin/{origin_head}", "HEAD")
        git(path, "symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{origin_head}")
    return path


def make_projects(root: Path) -> Path:
    """``rating`` (origin default ``develop``), ``shippo/label-service`` (``master``),
    ``manifestService``; plus things the scanner must skip."""
    make_repo(root / "rating", origin="git@github.com:goshippo/rating.git", origin_head="develop")
    make_repo(
        root / "shippo" / "label-service",
        branch="master",
        origin="https://github.com/goshippo/label-service.git",
    )
    make_repo(root / "manifestService")
    make_repo(root / ".cache" / "hidden-repo")
    make_repo(root / "deep" / "one" / "too-deep")
    (root / "notes").mkdir()
    (root / "link-to-rating").symlink_to(root / "rating")
    return root
