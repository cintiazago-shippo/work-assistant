"""Composition root: the only place that wires infrastructure to ports.

``bootstrap()`` builds the core container, loads the enabled modules, registers their
events and handlers, and returns everything ``create_app`` needs.
"""

from dataclasses import dataclass, field
from typing import Any

from dependency_injector import containers
from fastapi import APIRouter

from work_assistant.app.module_registry import DEFAULT_PACKAGE, discover_modules, select_enabled
from work_assistant.app.settings import Settings
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.infrastructure.migrator import (
    MigrationSource,
    core_migration_source,
)
from work_assistant.shared_kernel.module import Module


@dataclass
class LoadedModule:
    module: Module[Any]
    container: containers.DeclarativeContainer
    routers: list[APIRouter] = field(default_factory=list)


@dataclass
class Application:
    core: CoreContainer
    modules: list[LoadedModule]
    installed: list[Module[Any]]

    def migration_sources(self) -> list[MigrationSource]:
        return migration_sources_for(self.installed)


def migration_sources_for(modules: list[Module[Any]]) -> list[MigrationSource]:
    """Core first, then every *installed* module (enabled or not), by name.

    Disabled modules are still migrated so their schema stays consistent when re-enabled.
    """
    sources = [core_migration_source()]
    sources.extend(s for m in modules if (s := m.migrations()) is not None)
    return sources


def bootstrap(settings: Settings, modules_package: str = DEFAULT_PACKAGE) -> Application:
    core = CoreContainer()
    core.config.from_dict({"database_url": settings.database_url, "timezone": settings.timezone})

    installed = discover_modules(modules_package)
    enabled = select_enabled(installed, settings.enabled_modules)

    registry = core.event_registry()
    bus = core.event_bus()
    loaded: list[LoadedModule] = []
    for module in enabled:
        container = module.create_container(core)
        registry.register(*module.event_types())
        for subscription in module.event_handlers(container):
            bus.subscribe(subscription.event_type, subscription.handler)
        loaded.append(LoadedModule(module, container, list(module.routers(container))))

    return Application(core=core, modules=loaded, installed=installed)
