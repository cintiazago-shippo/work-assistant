"""The git repo scanner on real repos (TSK-FR-02, M3-D9)."""

import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.support.git_repos import make_projects, make_repo
from work_assistant.modules.tasks.infrastructure.repo_scanner import GitRepoScanner, github_remote
from work_assistant.shared_kernel.testing import FixedClock

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
NOW = datetime(2026, 12, 14, 19, 0, tzinfo=UTC)


async def test_tsk_fr_02_finds_repos_one_level_down_with_their_base_branch(tmp_path: Path) -> None:
    root = make_projects(tmp_path / "projects")
    scan = await GitRepoScanner(root, FixedClock(NOW)).scan()

    assert scan.root_exists
    assert scan.scanned_at == NOW
    assert [(r.name, r.base_branch, r.remote) for r in scan.repos] == [
        ("manifestService", "main", None),
        ("rating", "develop", "goshippo/rating"),  # origin's default
        ("label-service", "master", "goshippo/label-service"),
    ]
    assert scan.find(str(root / "shippo" / "label-service")) is not None
    # hidden folders, symlinks and repos two levels down are skipped
    assert all(
        ".cache" not in r.path and "link-to" not in r.path and "too-deep" not in r.path
        for r in scan.repos
    )


async def test_the_scan_is_kept_until_refreshed(tmp_path: Path) -> None:
    root = make_projects(tmp_path / "projects")
    scanner = GitRepoScanner(root, FixedClock(NOW))
    first = await scanner.scan()
    make_repo(root / "address")

    assert await scanner.scan() is first
    assert "address" in [r.name for r in (await scanner.scan(refresh=True)).repos]


async def test_a_missing_root_has_no_repos(tmp_path: Path) -> None:
    scan = await GitRepoScanner(tmp_path / "nowhere", FixedClock(NOW)).scan()
    assert (scan.root_exists, scan.repos) == (False, ())


@pytest.mark.parametrize(
    ("url", "remote"),
    [
        ("git@github.com:goshippo/api.git", "goshippo/api"),
        ("https://github.com/goshippo/api", "goshippo/api"),
        ("https://gitlab.com/x/y.git", None),
        (None, None),
    ],
)
def test_github_remotes_become_owner_slash_name(url: str | None, remote: str | None) -> None:
    assert github_remote(url) == remote
