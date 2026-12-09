"""Agent profiles from YAML (specs/04 §3)."""

from pathlib import Path

import pytest

from work_assistant.platform.agents.domain.profile import Runtime, WorkspaceKind
from work_assistant.platform.agents.infrastructure.profiles import BUILT_IN, YamlProfileCatalog
from work_assistant.shared_kernel.domain.errors import InvalidValue, NotFound


def catalog(*dirs: Path) -> YamlProfileCatalog:
    return YamlProfileCatalog(list(dirs), default_run_budget_usd=5.0)


def test_built_in_profiles_load() -> None:
    profiles = catalog(BUILT_IN)

    assert [p.id for p in profiles.all()] == ["demo", "general"]
    general = profiles.get("general")
    assert (general.runtime, general.workspace) == (Runtime.CLAUDE, WorkspaceKind.GIT_WORKTREE)
    assert general.limits.max_cost_usd == 5.0  # default run budget (M2-D4)
    assert "make check" in general.shell_allowlist
    assert profiles.get("demo").limits.max_cost_usd == 1


def test_my_profiles_add_or_replace_and_bad_ones_are_skipped(tmp_path: Path) -> None:
    (tmp_path / "general.yaml").write_text(
        "id: general\nname: My general\nprompt: hi\nruntime: claude\n"
    )
    (tmp_path / "broken.yaml").write_text("id: Bad Id\nname: x\nprompt: y\n")
    (tmp_path / "not-yaml.yaml").write_text(": : :")

    profiles = catalog(BUILT_IN, tmp_path)

    assert profiles.get("general").name == "My general"
    assert [p.id for p in profiles.all()] == ["demo", "general"]
    with pytest.raises(NotFound):
        profiles.get("broken")


def test_prompts_are_rendered_strictly() -> None:
    profiles = catalog(BUILT_IN)
    general = profiles.get("general")

    prompt = profiles.render(
        general, {"instructions": "Fix CET-1", "title": "Fix", "workspace": "/w"}
    )

    assert "git worktree at /w" in prompt
    assert prompt.rstrip().endswith("Fix CET-1")
    with pytest.raises(InvalidValue, match="template"):
        profiles.render(general, {"instructions": "x"})  # title and workspace missing
