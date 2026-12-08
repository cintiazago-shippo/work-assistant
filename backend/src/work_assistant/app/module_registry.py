"""Discovers modules: every package in ``work_assistant/modules/`` (feature modules) and
``work_assistant/platform/`` (platform contexts) with a ``module.py`` that defines ``MODULE``."""

import importlib
import pkgutil
import re
from collections.abc import Sequence
from typing import Any

from work_assistant.shared_kernel.module import Module

DEFAULT_PACKAGE = "work_assistant.modules"
PLATFORM_PACKAGE = "work_assistant.platform"
_NAME = re.compile(r"^[a-z][a-z0-9_]*$")


class ModuleLoadError(Exception):
    pass


def discover_modules(package: str = DEFAULT_PACKAGE) -> list[Module[Any]]:
    """All installed modules, sorted by name. Raises ``ModuleLoadError`` on mistakes."""
    pkg = importlib.import_module(package)
    found: list[Module[Any]] = []
    for info in sorted(pkgutil.iter_modules(pkg.__path__), key=lambda i: i.name):
        if not info.ispkg or info.name.startswith("_"):
            continue
        try:
            definition = importlib.import_module(f"{package}.{info.name}.module")
        except ModuleNotFoundError as exc:
            raise ModuleLoadError(f"{package}.{info.name} has no module.py") from exc
        module = getattr(definition, "MODULE", None)
        if not isinstance(module, Module):
            raise ModuleLoadError(f"{package}.{info.name}.module must define MODULE = <Module>")
        _validate(module, info.name)
        found.append(module)
    _check_reserved_schemas(found)
    return found


def discover_installed(
    modules_package: str = DEFAULT_PACKAGE,
) -> tuple[list[Module[Any]], list[Module[Any]]]:
    """``(platform contexts, feature modules)``. Names are unique across both."""
    platform = discover_modules(PLATFORM_PACKAGE)
    features = discover_modules(modules_package)
    clashes = sorted({m.name for m in platform} & {m.name for m in features})
    if clashes:
        names = ", ".join(clashes)
        raise ModuleLoadError(f"module names already used by platform contexts: {names}")
    return platform, features


def select_enabled(
    modules: Sequence[Module[Any]], enabled: Sequence[str] | None
) -> list[Module[Any]]:
    """``enabled=None`` means every installed module."""
    if enabled is None:
        return list(modules)
    known = {m.name for m in modules}
    unknown = sorted(set(enabled) - known)
    if unknown:
        raise ModuleLoadError(f"unknown modules in enabled_modules: {', '.join(unknown)}")
    return [m for m in modules if m.name in enabled]


def _validate(module: Module[Any], folder: str) -> None:
    name = getattr(type(module), "name", None)
    if name != folder:
        raise ModuleLoadError(f"module in folder {folder!r} declares name {name!r}")
    if not _NAME.match(folder):
        raise ModuleLoadError(f"module name {folder!r} must be snake_case")
    if module.schema is not None and module.schema != module.name:
        raise ModuleLoadError(
            f"module {folder!r} must own schema {folder!r}, not {module.schema!r}"
        )


def _check_reserved_schemas(modules: Sequence[Module[Any]]) -> None:
    # Schemas equal folder names, so they are unique; only reserved names need a check.
    reserved = {"core", "public"}
    for m in modules:
        if m.name in reserved:
            raise ModuleLoadError(f"module name {m.name!r} is reserved")
