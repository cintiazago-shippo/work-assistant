"""``GitPullRequests`` with real git, a bare origin and a fake gh (S3.6, M3-D28)."""

import asyncio
import subprocess
from pathlib import Path

import pytest

from tests.support.git_repos import git, make_fake_gh, make_repo, with_bare_origin
from work_assistant.modules.tasks.infrastructure.pull_requests import GitPullRequests
from work_assistant.shared_kernel.domain.errors import InvalidValue


def remote_branches(bare: Path) -> list[str]:
    done = subprocess.run(
        ["git", "for-each-ref", "--format=%(refname:short)", "refs/heads"],  # noqa: S607
        cwd=bare,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.split()


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, Path, Path]:
    repo = make_repo(tmp_path / "rating")
    bare = with_bare_origin(repo, tmp_path / "origin.git")
    git(repo, "checkout", "-q", "-b", "wa/CET-88-1-keys")
    (repo / "keys.py").write_text("KEY = 1\n")
    git(repo, "add", "keys.py")
    git(repo, "commit", "-q", "-m", "feat: key by carrier")
    git(repo, "checkout", "-q", "-b", "wa/CET-88-2-warm")
    (repo / "warm.py").write_text("WARM = 1\n")
    git(repo, "add", "warm.py")
    git(repo, "commit", "-q", "-m", "feat: warm up")
    git(repo, "checkout", "-q", "main")
    gh = make_fake_gh(tmp_path / "bin")
    return repo, bare, gh


async def test_changes_against_the_base_and_a_stacked_base(repo: tuple[Path, Path, Path]) -> None:
    path, _, gh = repo
    prs = GitPullRequests({"WA_GH_CLI": str(gh), "PATH": "/usr/bin:/bin"})
    one = await prs.changes(str(path), "wa/CET-88-1-keys", "main")
    assert [c.subject for c in one.commits] == ["feat: key by carrier"]
    assert "keys.py" in one.diff_stat
    two = await prs.changes(str(path), "wa/CET-88-2-warm", "wa/CET-88-1-keys")
    assert [c.subject for c in two.commits] == ["feat: warm up"]
    assert "keys.py" not in two.diff_stat
    assert await prs.default_branch(str(path)) == "main"


async def test_m3_d28_push_then_a_draft_pr(repo: tuple[Path, Path, Path]) -> None:
    path, bare, gh = repo
    prs = GitPullRequests({"WA_GH_CLI": str(gh), "PATH": "/usr/bin:/bin"})

    opened = await prs.open(
        str(path), head="wa/CET-88-1-keys", base="main", title="feat: keys", body="## What\nx"
    )

    assert opened.number == 41
    assert opened.url == "https://github.com/goshippo/rating/pull/41"
    assert "wa/CET-88-1-keys" in await asyncio.to_thread(remote_branches, bare)
    calls = (gh.parent / "gh.log").read_text().splitlines()
    create = next(c for c in calls if c.startswith("pr create"))
    assert create.startswith("pr create --draft --base main --head wa/CET-88-1-keys --title")
    assert "--body-file" in create


async def test_an_open_pr_for_the_branch_is_reused(repo: tuple[Path, Path, Path]) -> None:
    path, _, gh = repo
    (gh.parent / "existing").write_text("https://github.com/goshippo/rating/pull/7\n")
    prs = GitPullRequests({"WA_GH_CLI": str(gh), "PATH": "/usr/bin:/bin"})
    opened = await prs.open(str(path), head="wa/CET-88-1-keys", base="main", title="t", body="")
    assert (opened.number, opened.url) == (7, "https://github.com/goshippo/rating/pull/7")
    assert not any(
        c.startswith("pr create") for c in (gh.parent / "gh.log").read_text().splitlines()
    )


async def test_failures_say_why(repo: tuple[Path, Path, Path]) -> None:
    path, _, gh = repo
    prs = GitPullRequests({"WA_GH_CLI": str(gh), "PATH": "/usr/bin:/bin"})
    with pytest.raises(InvalidValue, match="only a step's wa/"):
        await prs.open(str(path), head="main", base="main", title="t", body="")
    (gh.parent / "fail").write_text("")
    with pytest.raises(InvalidValue, match="gh pr create failed: GraphQL: not allowed"):
        await prs.open(str(path), head="wa/CET-88-1-keys", base="main", title="t", body="")
    with pytest.raises(InvalidValue, match="git push failed"):
        await prs.open(str(path), head="wa/nope", base="main", title="t", body="")


def remote_sha(bare: Path, branch: str) -> str:
    done = subprocess.run(  # noqa: S603
        ["git", "rev-parse", branch],  # noqa: S607
        cwd=bare,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


async def test_m3_d33_a_rebased_branch_is_pushed_only_with_force_with_lease(
    repo: tuple[Path, Path, Path],
) -> None:
    path, bare, gh = repo
    prs = GitPullRequests({"WA_GH_CLI": str(gh), "PATH": "/usr/bin:/bin"})
    await prs.open(str(path), head="wa/CET-88-2-warm", base="main", title="t", body="")
    assert not await prs.rewritten(str(path), "wa/CET-88-2-warm")

    # Rebase step 2 onto main, dropping step 1's commit.
    git(path, "checkout", "-q", "wa/CET-88-2-warm")
    git(path, "rebase", "-q", "--onto", "main", "wa/CET-88-1-keys")
    git(path, "checkout", "-q", "main")
    assert await prs.rewritten(str(path), "wa/CET-88-2-warm")

    with pytest.raises(InvalidValue, match="was rewritten"):
        await prs.open(str(path), head="wa/CET-88-2-warm", base="main", title="t", body="")
    await prs.open(
        str(path), head="wa/CET-88-2-warm", base="main", title="t", body="", force_with_lease=True
    )
    local = await asyncio.to_thread(remote_sha, path, "wa/CET-88-2-warm")
    assert await asyncio.to_thread(remote_sha, bare, "wa/CET-88-2-warm") == local


async def test_m3_d32_retarget_and_m3_d34_delete_merged_branches(
    repo: tuple[Path, Path, Path],
) -> None:
    path, _, gh = repo
    prs = GitPullRequests({"WA_GH_CLI": str(gh), "PATH": "/usr/bin:/bin"})
    await prs.retarget(str(path), 124, "main")
    assert "pr edit 124 --base main" in (gh.parent / "gh.log").read_text()

    # Not merged into the checked-out branch: git branch -d refuses it.
    assert not await prs.delete_branch(str(path), "wa/CET-88-1-keys")
    git(path, "merge", "-q", "--ff-only", "wa/CET-88-1-keys")
    assert await prs.delete_branch(str(path), "wa/CET-88-1-keys")
    assert not await prs.delete_branch(str(path), "main")  # never a non-step branch
