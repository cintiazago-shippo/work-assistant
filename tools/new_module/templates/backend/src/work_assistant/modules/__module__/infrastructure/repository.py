"""SQLAlchemy adapters for this module's ports."""

from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.modules.{{module}}.application.ports import {{Entity}}Repository
from work_assistant.modules.{{module}}.domain.{{entity}} import {{Entity}}, {{Entity}}Id
from work_assistant.modules.{{module}}.infrastructure.tables import {{module}}
from work_assistant.shared_kernel.domain.errors import NotFound
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork


class Sql{{Entity}}Repository:
    """Maps rows to aggregates by hand: the domain stays persistence-ignorant."""

    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, item: {{Entity}}) -> None:
        item.version = 1
        await self._session.execute(
            insert({{module}}).values(
                id=item.id.value, title=item.title, created_at=item.created_at, version=item.version
            )
        )
        self._uow.track(item)

    async def get(self, item_id: {{Entity}}Id) -> {{Entity}}:
        query = select({{module}}).where({{module}}.c.id == item_id.value)
        row = (await self._session.execute(query)).mappings().one_or_none()
        if row is None:
            raise NotFound(f"{{entity}} {item_id} not found")
        return self._track(_to_domain(row))

    async def latest(self, limit: int) -> list[{{Entity}}]:
        query = select({{module}}).order_by({{module}}.c.created_at.desc()).limit(limit)
        rows = (await self._session.execute(query)).mappings()
        return [self._track(_to_domain(row)) for row in rows]

    def _track(self, item: {{Entity}}) -> {{Entity}}:
        self._uow.track(item)
        return item


def _to_domain(row: Any) -> {{Entity}}:  # noqa: ANN401
    return {{Entity}}(
        {{Entity}}Id(row["id"]),
        title=row["title"],
        created_at=row["created_at"],
        version=row["version"],
    )


class Sql{{Module}}UnitOfWork(SqlAlchemyUnitOfWork):
    """Implements ``{{Module}}UnitOfWork``: a transaction plus this module's repositories."""

    def __init__(
        self, db: Database, registry: EventRegistry, on_committed: Any = None  # noqa: ANN401
    ) -> None:
        super().__init__(db, registry, on_committed)

    @property
    def {{module}}(self) -> {{Entity}}Repository:
        return Sql{{Entity}}Repository(self.session, self)
