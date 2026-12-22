"""S6.5 P3: the app runs the reproducer's test again — only allowed runners, no shell."""

import subprocess
from pathlib import Path

from work_assistant.modules.incidents.infrastructure.investigator import WorktreeReproChecker


def repo(tmp_path: Path) -> Path:
    (tmp_path / "test_bug.py").write_text(
        "def test_quotes_once():\n    calls = 3\n    assert calls == 1, 'quote called 3 times'\n"
    )
    for args in (
        ["init", "-q"],
        ["add", "."],
        ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "test"],
    ):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)  # noqa: S603, S607 - test repo
    return tmp_path


async def test_runs_an_allowed_runner_and_reads_the_head(tmp_path: Path) -> None:
    path = repo(tmp_path)
    result = await WorktreeReproChecker().run(
        str(path), "pytest test_bug.py -q -p no:cacheprovider"
    )
    assert result.exit_code == 1
    assert "quote called 3 times" in result.output
    assert result.commit is not None
    assert len(result.commit) == 40


async def test_refuses_other_commands_and_shell_tricks(tmp_path: Path) -> None:
    checker = WorktreeReproChecker()
    for command in ("rm -rf .", "bash -c 'pytest'", "pytest; rm -rf .", "'unclosed"):
        result = await checker.run(str(tmp_path), command)
        assert result.exit_code is None, command  # "pytest;" isn't a runner: no shell, no chaining


async def test_stops_after_the_time_limit(tmp_path: Path) -> None:
    path = repo(tmp_path)
    (path / "test_slow.py").write_text("import time\n\ndef test_slow():\n    time.sleep(5)\n")
    result = await WorktreeReproChecker(timeout_s=0.5).run(str(path), "pytest test_slow.py -q")
    assert result.exit_code is None
    assert "stopped after" in result.output
