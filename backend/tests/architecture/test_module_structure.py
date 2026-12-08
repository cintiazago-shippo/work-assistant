"""Every module follows the same shape (specs/01-architecture.md §3-4)."""

import inspect
from pathlib import Path
from typing import Any

import pytest

from work_assistant.app.module_registry import discover_modules
from work_assistant.shared_kernel.module import Module

PACKAGES = ["work_assistant.platform", "work_assistant.modules", "tests.support.modules"]
LAYERS = ["domain", "application", "infrastructure", "interface"]


def all_modules() -> list[Module[Any]]:
    return [m for package in PACKAGES for m in discover_modules(package)]


def test_the_example_module_is_found() -> None:
    assert "bookmarks" in {m.name for m in all_modules()}


@pytest.mark.parametrize("module", all_modules(), ids=lambda m: m.name)
def test_module_has_every_layer_and_a_facade(module: Module[Any]) -> None:
    root = Path(inspect.getfile(type(module))).parent
    for layer in LAYERS:
        assert (root / layer / "__init__.py").is_file(), f"{module.name} is missing {layer}/"
    assert (root / "api.py").is_file(), f"{module.name} is missing api.py (public facade)"


@pytest.mark.parametrize("module", all_modules(), ids=lambda m: m.name)
def test_modules_with_a_schema_have_migrations_and_metadata(module: Module[Any]) -> None:
    source = module.migrations()
    if module.schema is None:
        assert source is None
        return
    assert source is not None
    assert (source.script_location / "env.py").is_file()
    assert any((source.script_location / "versions").glob("0001_*.py"))
    metadata = module.metadata()
    assert metadata is not None
    assert {t.schema for t in metadata.tables.values()} == {module.schema}
