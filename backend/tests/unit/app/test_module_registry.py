import textwrap
from pathlib import Path

import pytest

from work_assistant.app.module_registry import (
    ModuleLoadError,
    discover_installed,
    discover_modules,
    select_enabled,
)

VALID_MODULE = """
from work_assistant.shared_kernel.module import Module
from dependency_injector import containers

class C(containers.DeclarativeContainer):
    pass

class M(Module[C]):
    name = "{name}"
    schema = {schema}

    def create_container(self, core):
        return C()

MODULE = M()
"""


def make_package(root: Path, pkg: str, modules: dict[str, str | None]) -> str:
    """Create ``pkg/<name>/module.py`` for each entry (None = no module.py)."""
    (root / pkg).mkdir()
    (root / pkg / "__init__.py").write_text("")
    for folder, source in modules.items():
        (root / pkg / folder).mkdir()
        (root / pkg / folder / "__init__.py").write_text("")
        if source is not None:
            (root / pkg / folder / "module.py").write_text(textwrap.dedent(source))
    return pkg


@pytest.fixture
def tmp_pkg_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.syspath_prepend(str(tmp_path))
    return tmp_path


def test_discovers_modules_sorted_by_name(tmp_pkg_root: Path) -> None:
    pkg = make_package(
        tmp_pkg_root,
        "okmods",
        {
            "zeta": VALID_MODULE.format(name="zeta", schema="None"),
            "alpha": VALID_MODULE.format(name="alpha", schema='"alpha"'),
            "_private": None,
        },
    )

    assert [m.name for m in discover_modules(pkg)] == ["alpha", "zeta"]


@pytest.mark.parametrize(
    ("folder", "source", "message"),
    [
        ("nomodule", None, "has no module.py"),
        ("nomodvar", "X = 1\n", "must define MODULE"),
        ("wrongname", VALID_MODULE.format(name="other", schema="None"), "declares name"),
        ("badschema", VALID_MODULE.format(name="badschema", schema='"x"'), "must own schema"),
        ("core", VALID_MODULE.format(name="core", schema='"core"'), "reserved"),
    ],
)
def test_invalid_modules_are_rejected(
    tmp_pkg_root: Path, folder: str, source: str | None, message: str
) -> None:
    pkg = make_package(tmp_pkg_root, f"bad_{folder}", {folder: source})

    with pytest.raises(ModuleLoadError, match=message):
        discover_modules(pkg)


def test_select_enabled() -> None:
    modules = discover_modules("tests.support.modules")

    assert select_enabled(modules, None) == modules
    assert select_enabled(modules, []) == []
    assert [m.name for m in select_enabled(modules, ["bookmarks"])] == ["bookmarks"]
    with pytest.raises(ModuleLoadError, match="unknown modules"):
        select_enabled(modules, ["nope"])


def test_platform_contexts_are_installed_with_the_feature_modules() -> None:
    platform, features = discover_installed("tests.support.modules")

    assert "activity" in [m.name for m in platform]
    assert [m.name for m in features] == ["bookmarks"]


def test_feature_modules_cannot_reuse_a_platform_name(tmp_pkg_root: Path) -> None:
    pkg = make_package(
        tmp_pkg_root,
        "clash",
        {"activity": VALID_MODULE.format(name="activity", schema='"activity"')},
    )

    with pytest.raises(ModuleLoadError, match="already used by platform contexts: activity"):
        discover_installed(pkg)
