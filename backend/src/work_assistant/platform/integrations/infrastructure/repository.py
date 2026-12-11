"""SQLAlchemy adapter for the connection repository."""

from typing import Any
from uuid import UUID

from sqlalchemy import RowMapping, delete, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.platform.integrations.application.ports import ConnectionRepository
from work_assistant.platform.integrations.domain.connection import (
    ConnectionId,
    ConnectionSpec,
    Endpoint,
    Health,
    HealthStatus,
    McpConnection,
    McpTool,
    OAuthSettings,
    Source,
    SourceKind,
    TokenSource,
    Transport,
)
from work_assistant.platform.integrations.infrastructure.tables import mcp_connections as t
from work_assistant.shared_kernel.domain.errors import (
    ConcurrencyConflict,
    InvariantViolation,
    NotFound,
)
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork


def _taken(name: str) -> InvariantViolation:
    return InvariantViolation(f"a server called {name!r} already exists: pick another name")


class SqlConnectionRepository:
    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, connection: McpConnection) -> None:
        if await self._owner_of(connection.name) is not None:
            raise _taken(connection.name)
        connection.version = 1
        try:
            async with self._session.begin_nested():
                await self._session.execute(
                    insert(t).values(id=connection.id.value, **_columns(connection))
                )
        except IntegrityError:
            raise _taken(connection.name) from None
        self._uow.track(connection)

    async def get(self, connection_id: ConnectionId) -> McpConnection:
        row = (
            (await self._session.execute(select(t).where(t.c.id == connection_id.value)))
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise NotFound(f"no MCP server with id {connection_id}")
        return self._track(_to_domain(row))

    async def by_name(self, name: str) -> McpConnection | None:
        row = (
            (await self._session.execute(select(t).where(t.c.name == name)))
            .mappings()
            .one_or_none()
        )
        return self._track(_to_domain(row)) if row else None

    async def by_source(self, source: Source) -> McpConnection | None:
        if not source.imported:
            return None
        query = select(t).where(
            t.c.source_kind == source.kind.value,
            t.c.source_name == source.name,
            t.c.source_path.is_(None) if source.path is None else t.c.source_path == source.path,
        )
        row = (await self._session.execute(query.limit(1))).mappings().one_or_none()
        return self._track(_to_domain(row)) if row else None

    async def all(self) -> list[McpConnection]:
        rows = (await self._session.execute(select(t).order_by(t.c.name))).mappings()
        return [self._track(_to_domain(r)) for r in rows]

    async def save(self, connection: McpConnection, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != connection.version:
            raise ConcurrencyConflict(
                f"{connection.name} is at version {connection.version}, not {expected_version}"
            )
        if not connection.pending_events:
            return
        owner = await self._owner_of(connection.name)
        if owner is not None and owner != connection.id.value:
            raise _taken(connection.name)
        result = await self._session.execute(
            update(t)
            .where(t.c.id == connection.id.value, t.c.version == connection.version)
            .values(**{**_columns(connection), "version": connection.version + 1})
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"{connection.name} was changed concurrently")
        connection.version += 1

    async def remove(self, connection: McpConnection) -> None:
        await self._session.execute(delete(t).where(t.c.id == connection.id.value))
        self._uow.track(connection)

    async def _owner_of(self, name: str) -> UUID | None:
        return (await self._session.execute(select(t.c.id).where(t.c.name == name))).scalar()

    def _track(self, connection: McpConnection) -> McpConnection:
        self._uow.track(connection)
        return connection


def _columns(c: McpConnection) -> dict[str, Any]:
    spec, endpoint, health = c.spec, c.spec.endpoint, c.health
    return {
        "name": spec.name,
        "transport": endpoint.transport.value,
        "command": endpoint.command,
        "args": list(endpoint.args),
        "cwd": endpoint.cwd,
        "url": endpoint.url,
        "env_names": list(spec.env_names),
        "header_names": list(spec.header_names),
        "oauth_enabled": spec.oauth.enabled,
        "oauth_client_id": spec.oauth.client_id,
        "oauth_scopes": spec.oauth.scopes,
        "token_source": spec.token_source.value if spec.token_source else None,
        "read_only": spec.read_only,
        "source_kind": c.source.kind.value,
        "source_path": c.source.path,
        "source_name": c.source.name,
        "enabled": c.enabled,
        "health_status": health.status.value,
        "checked_at": health.checked_at,
        "tools": [
            {"name": tool.name, "description": tool.description, "read_only": tool.read_only}
            for tool in health.tools
        ],
        "error": health.error,
        "created_at": c.created_at,
        "updated_at": c.updated_at,
        "version": c.version,
    }


def _to_domain(row: RowMapping) -> McpConnection:
    spec = ConnectionSpec(
        name=row["name"],
        endpoint=Endpoint(
            Transport(row["transport"]),
            command=row["command"],
            args=tuple(row["args"]),
            cwd=row["cwd"],
            url=row["url"],
        ),
        env_names=tuple(row["env_names"]),
        header_names=tuple(row["header_names"]),
        oauth=OAuthSettings(row["oauth_enabled"], row["oauth_client_id"], row["oauth_scopes"]),
        token_source=TokenSource(row["token_source"]) if row["token_source"] else None,
        read_only=row["read_only"],
    )
    return McpConnection(
        ConnectionId(row["id"]),
        spec=spec,
        source=Source(SourceKind(row["source_kind"]), row["source_path"], row["source_name"]),
        enabled=row["enabled"],
        health=Health(
            HealthStatus(row["health_status"]),
            row["checked_at"],
            tuple(
                McpTool(x["name"], x.get("description", ""), bool(x.get("read_only")))
                for x in row["tools"]
            ),
            row["error"],
        ),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        version=row["version"],
    )


class SqlIntegrationsUnitOfWork(SqlAlchemyUnitOfWork):
    """Implements ``IntegrationsUnitOfWork``."""

    def __init__(self, db: Database, registry: EventRegistry, on_committed: Any = None) -> None:
        super().__init__(db, registry, on_committed)

    @property
    def connections(self) -> ConnectionRepository:
        return SqlConnectionRepository(self.session, self)
