"""SQLAlchemy adapters for the activity log ports."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.platform.activity.application.ports import (
    ActivityFilter,
    ActivityRepository,
)
from work_assistant.platform.activity.domain.entry import ActivityEntry, ActivityEntryId
from work_assistant.platform.activity.infrastructure.tables import entries
from work_assistant.shared_kernel.application.pagination import (
    Page,
    PageRequest,
    decode_cursor,
    encode_cursor,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.values import WorkItemRef
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork


class SqlActivityRepository:
    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, entry: ActivityEntry) -> bool:
        entry.version = 1
        statement = (
            insert(entries)
            .values(**_row(entry))
            .on_conflict_do_nothing(index_elements=[entries.c.source_event_id])
            .returning(entries.c.id)
        )
        inserted = (await self._session.execute(statement)).first() is not None
        if inserted:
            self._uow.track(entry)  # only a new entry emits ActivityRecorded
        return inserted

    async def page(self, where: ActivityFilter, page: PageRequest) -> Page[ActivityEntry]:
        query = _where(select(entries), where)
        if page.cursor is not None:
            position = decode_cursor(page.cursor)
            try:
                at = datetime.fromisoformat(position["at"])
                last_id = UUID(position["id"])
            except (KeyError, TypeError, ValueError) as exc:
                raise InvalidValue("invalid cursor") from exc
            query = query.where(tuple_(entries.c.occurred_at, entries.c.id) < tuple_(at, last_id))
        query = query.order_by(entries.c.occurred_at.desc(), entries.c.id.desc())
        rows = (await self._session.execute(query.limit(page.limit + 1))).mappings().all()
        items = [_entry(r) for r in rows[: page.limit]]
        next_cursor = None
        if len(rows) > page.limit:
            last = items[-1]
            position = {"at": last.occurred_at.isoformat(), "id": str(last.id.value)}
            next_cursor = encode_cursor(position)
        return Page(items, next_cursor)

    async def all_in(self, where: ActivityFilter) -> list[ActivityEntry]:
        query = _where(select(entries), where).order_by(entries.c.occurred_at, entries.c.id)
        return [_entry(r) for r in (await self._session.execute(query)).mappings()]

    async def count_by_kind(self, where: ActivityFilter) -> dict[str, int]:
        query = _where(select(entries.c.kind, func.count()), where).group_by(entries.c.kind)
        return dict((await self._session.execute(query)).all())


def _where[T: Any](query: Select[T], where: ActivityFilter) -> Select[T]:
    conditions: list[ColumnElement[bool]] = []
    if where.start is not None:
        conditions.append(entries.c.occurred_at >= where.start)
    if where.end is not None:
        conditions.append(entries.c.occurred_at < where.end)
    if where.kinds:
        conditions.append(entries.c.kind.in_(list(where.kinds)))
    return query.where(and_(*conditions)) if conditions else query


def _row(entry: ActivityEntry) -> dict[str, Any]:
    return {
        "id": entry.id.value,
        "source_event_id": entry.source_event_id,
        "source_event_type": entry.source_event_type,
        "kind": entry.kind,
        "item_module": entry.item.module,
        "item_type": entry.item.type,
        "item_id": entry.item.id,
        "summary": entry.summary,
        "metadata": dict(entry.metadata),
        "occurred_at": entry.occurred_at,
        "recorded_at": entry.recorded_at,
        "version": entry.version,
    }


def _entry(row: Mapping[str, Any]) -> ActivityEntry:
    return ActivityEntry(
        ActivityEntryId(row["id"]),
        source_event_id=row["source_event_id"],
        source_event_type=row["source_event_type"],
        kind=row["kind"],
        item=WorkItemRef(row["item_module"], row["item_type"], row["item_id"]),
        summary=row["summary"],
        metadata=row["metadata"],
        occurred_at=row["occurred_at"],
        recorded_at=row["recorded_at"],
        version=row["version"],
    )


class SqlActivityUnitOfWork(SqlAlchemyUnitOfWork):
    """Implements ``ActivityUnitOfWork``."""

    def __init__(self, db: Database, registry: EventRegistry, on_committed: Any = None) -> None:
        super().__init__(db, registry, on_committed)

    @property
    def activity(self) -> ActivityRepository:
        return SqlActivityRepository(self.session, self)
