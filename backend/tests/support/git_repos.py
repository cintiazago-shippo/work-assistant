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


def with_bare_origin(repo: Path, bare: Path) -> Path:
    """Gives ``repo`` a local bare ``origin`` with its branch pushed (S3.6 PR tests)."""
    subprocess.run(  # noqa: S603 - test helper
        ["git", "init", "-q", "--bare", str(bare)],  # noqa: S607
        check=True,
        capture_output=True,
    )
    git(repo, "remote", "remove", "origin") if _has_origin(repo) else None
    git(repo, "remote", "add", "origin", str(bare))
    git(repo, "push", "-q", "origin", "HEAD")
    git(repo, "fetch", "-q", "origin")
    return bare


def _has_origin(repo: Path) -> bool:
    done = subprocess.run(
        ["git", "remote"],  # noqa: S607
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return "origin" in done.stdout.split()


FAKE_GH = """#!/bin/sh
# A stand-in for gh (S3.6): records its arguments; "pr create" prints a PR link.
printf '%s\\n' "$*" >> "{log}"
case "$1 $2" in
  "pr list") [ -f "{existing}" ] && cat "{existing}"; exit 0 ;;
  "pr create")
    if [ -f "{fail}" ]; then echo "GraphQL: not allowed" >&2; exit 1; fi
    n=$(( $(grep -c '^pr create' "{log}") + 40 ))
    echo "https://github.com/goshippo/rating/pull/$n" ;;
esac
"""


def make_fake_gh(folder: Path) -> Path:
    """A fake ``gh`` in ``folder``; its calls go to ``folder/gh.log``. Create
    ``folder/existing`` (a PR link) to have ``pr list`` find a PR, ``folder/fail`` to make
    ``pr create`` fail."""
    folder.mkdir(parents=True, exist_ok=True)
    gh = folder / "gh"
    gh.write_text(
        FAKE_GH.format(log=folder / "gh.log", existing=folder / "existing", fail=folder / "fail")
    )
    gh.chmod(0o755)
    return gh
