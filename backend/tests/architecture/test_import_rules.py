"""The import-linter contracts really catch violations (not just pass on clean code)."""

import re
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
EXAMPLE = BACKEND / "tests" / "support" / "modules" / "bookmarks"


def lint_imports() -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["lint-imports", "--no-cache"],  # noqa: S607
        cwd=BACKEND,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def probe() -> Iterator[Path]:
    path = EXAMPLE / "domain" / "_arch_probe.py"
    yield path
    path.unlink(missing_ok=True)


def test_current_code_keeps_every_contract() -> None:
    result = lint_imports()

    assert result.returncode == 0, result.stdout


def test_domain_importing_a_framework_is_rejected(probe: Path) -> None:
    probe.write_text("import sqlalchemy  # noqa: F401\n")

    result = lint_imports()

    assert result.returncode == 1
    assert "Domain layers import no frameworks or I/O libraries" in _broken_lines(result.stdout)


def test_domain_importing_infrastructure_is_rejected(probe: Path) -> None:
    probe.write_text(
        "from tests.support.modules.bookmarks.infrastructure import tables  # noqa: F401\n"
    )

    result = lint_imports()

    assert result.returncode == 1
    assert "Modules and platform contexts" in _broken_lines(result.stdout)


def _broken_lines(output: str) -> str:
    """Names of BROKEN contracts. The report wraps long names, so lines are joined first."""
    section = output.split("Contracts\n", 1)[-1].split("Contracts:", 1)[0]
    flat = " ".join(line.strip() for line in section.splitlines() if not line.startswith("-"))
    results = re.findall(r"(.+?)\s*(KEPT|BROKEN)", flat)
    return "\n".join(name.strip() for name, status in results if status == "BROKEN")
