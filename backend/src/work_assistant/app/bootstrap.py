"""Composition root: the only place that wires infrastructure to ports.

``bootstrap()`` builds the core container, loads the enabled modules, registers their
events and handlers, and returns everything ``create_app`` needs.
"""

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from dependency_injector import containers
from fastapi import APIRouter

from work_assistant.app.module_registry import (
    DEFAULT_PACKAGE,
    ModuleLoadError,
    discover_installed,
    select_enabled,
)
from work_assistant.app.settings import Settings
from work_assistant.shared_kernel.application.jobs import JobDefinition
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_stream import prune_outbox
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
    """Core first, then every *installed* module (enabled or not), in the given order.

    Disabled modules are still migrated so their schema stays consistent when re-enabled.
    """
    sources = [core_migration_source()]
    sources.extend(s for m in modules if (s := m.migrations()) is not None)
    return sources


def bootstrap(settings: Settings, modules_package: str = DEFAULT_PACKAGE) -> Application:
    core = CoreContainer()
    core.config.from_dict(
        {
            "database_url": settings.database_url,
            "timezone": settings.timezone,
            "clock_offset_hours": settings.test_now_offset if settings.env == "test" else 0.0,
            "jobs_concurrency": settings.jobs_concurrency,
            "jira_base_url": settings.jira_base_url,
            "data_dir": str(settings.data_dir),
            "port": settings.port,
            "executable": settings.executable,
            "github_api_url": settings.github_api_url,
            "github_mcp_url": settings.github_mcp_url,
            "atlassian_mcp_url": settings.atlassian_mcp_url,
            "newrelic_mcp_url": settings.newrelic_mcp_url,
            "incidentio_mcp_url": settings.incidentio_mcp_url,
            "slack_mcp_url": settings.slack_mcp_url,
            "agents_max_parallel": settings.agents_max_parallel,
            "agents_daily_budget_usd": settings.agents_daily_budget_usd,
            "agents_run_budget_usd": settings.agents_run_budget_usd,
            "repos_root": settings.repos_root,
            "day_starts_at": settings.day_starts_at,
            "github_orgs": [o.strip() for o in settings.github_orgs.split(",") if o.strip()],
            "impact_backfill_months": settings.impact_backfill_months,
            "impact_rating_daily_usd": settings.impact_rating_daily_usd,
        }
    )

    platform, features = discover_installed(modules_package)
    installed = platform + features
    # Platform contexts are always on; ``enabled_modules`` only selects feature modules.
    enabled = platform + select_enabled(features, settings.enabled_modules)

    registry = core.event_registry()
    bus = core.event_bus()
    job_queue = core.job_queue()
    facades = core.facades()
    mcp_tools = core.mcp_tools()
    for job in core_jobs(core.database()):
        job_queue.register(job)
    loaded: list[LoadedModule] = []
    for module in enabled:
        container = module.create_container(core)
        registry.register(*module.event_types())
        for key, implementation in module.facades(container).items():
            facades.register(key, implementation)
        for subscription in module.event_handlers(container):
            bus.subscribe(subscription.event_type, subscription.handler)
        for job in module.jobs(container):
            if not job.name.startswith(f"{module.name}."):
                raise ModuleLoadError(
                    f"job {job.name!r} of module {module.name!r} must start with '{module.name}.'"
                )
            job_queue.register(job)
        mcp_tools.register(*module.mcp_tools(container))
        loaded.append(LoadedModule(module, container, list(module.routers(container))))

    return Application(core=core, modules=loaded, installed=installed)


OUTBOX_RETENTION = timedelta(days=7)


def core_jobs(db: Database | None) -> list[JobDefinition]:
    """Housekeeping jobs owned by the core (not by a module)."""
    if db is None:
        return []

    async def prune(timestamp: int) -> None:  # cron jobs receive it
        await prune_outbox(db, older_than=OUTBOX_RETENTION)

    # Daily at 03:15 in the user's timezone: delivered events older than 7 days.
    return [JobDefinition("core.prune_outbox", prune, cron="15 3 * * *")]
