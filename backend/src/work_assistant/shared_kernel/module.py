"""The contract every module implements (specs/01-architecture.md §4).

A feature module lives in ``work_assistant/modules/<name>/`` (a platform context in
``work_assistant/platform/<name>/``) and exposes ``MODULE`` in its
``module.py``. Adding a module never requires editing other modules or the app: the
registry discovers it, and ``app/bootstrap.py`` wires what it declares here.

Every extension point has a default, so new extension points (agent profiles,
MCP tools, dashboard widgets, search providers) can be added later without breaking
existing modules.
"""

import inspect
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

from dependency_injector import containers
from fastapi import APIRouter
from sqlalchemy import MetaData

from work_assistant.shared_kernel.application.facades import FacadeKey
from work_assistant.shared_kernel.application.jobs import JobDefinition
from work_assistant.shared_kernel.application.mcp_tools import McpTool
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.infrastructure.core_container import CoreContainer
from work_assistant.shared_kernel.infrastructure.migrator import MigrationSource

__all__ = ["EventSubscription", "JobDefinition", "McpTool", "Module"]


@dataclass(frozen=True)
class EventSubscription[E: DomainEvent]:
    """A handler this module wants called for committed events of ``event_type``.

    Handlers must be idempotent: delivery is at-least-once.
    """

    event_type: type[E]
    handler: Callable[[E], Awaitable[None]]


class Module[C: containers.DeclarativeContainer](ABC):
    #: Folder name, snake_case. Routes are mounted under ``/api/v1/<name>``.
    name: ClassVar[str]
    #: Postgres schema this module owns (must equal ``name``), or None if it has no tables.
    schema: ClassVar[str | None] = None
    #: Paths (relative to the module's prefix) that check their own credentials instead of
    #: the session token, e.g. the MCP proxy's per-run keys (M2-D15). Keep it rare.
    self_authenticated_paths: ClassVar[tuple[str, ...]] = ()

    @abstractmethod
    def create_container(self, core: CoreContainer) -> C:
        """Build this module's dependency container on top of the core services."""

    def metadata(self) -> MetaData | None:
        """SQLAlchemy metadata of this module's tables (for migrations autogenerate)."""
        return None

    def migrations(self) -> MigrationSource | None:
        """Alembic history in ``<module>/infrastructure/migrations/`` for ``schema``."""
        if self.schema is None:
            return None
        location = Path(inspect.getfile(type(self))).parent / "infrastructure" / "migrations"
        return MigrationSource(self.schema, location, self.metadata())

    def routers(self, container: C) -> Sequence[APIRouter]:
        return ()

    def event_types(self) -> Sequence[type[DomainEvent]]:
        """Events this module emits; registered so the outbox can store them."""
        return ()

    def event_handlers(self, container: C) -> Sequence[EventSubscription[Any]]:
        return ()

    def jobs(self, container: C) -> Sequence[JobDefinition]:
        """Background and scheduled jobs. Names must start with ``<name>.``."""
        return ()

    def facades(self, container: C) -> Mapping[FacadeKey[Any], object]:
        """Public queries offered to other modules: ``{key from api.py: implementation}``.

        Consumers resolve them with ``core.facades().get(KEY)``.
        """
        return {}

    def mcp_tools(self, container: C) -> Sequence[McpTool]:
        """Tools offered through the app's own MCP server (04 §7), e.g. ``todos_add``."""
        return ()

    async def on_startup(self, container: C) -> None:  # noqa: B027 - optional hook
        """Called once the database is migrated and the job worker runs (e.g. resume work)."""

    async def on_shutdown(self, container: C) -> None:  # noqa: B027 - optional hook
        """Called before the job worker and the database stop (e.g. checkpoint work)."""
