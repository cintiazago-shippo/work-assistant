"""SQLAlchemy adapters for this module's ports."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.modules.incidents.application.ports import InvestigationRepository
from work_assistant.modules.incidents.domain.investigation import Investigation, InvestigationId
from work_assistant.modules.incidents.domain.sources import SourceRef
from work_assistant.modules.incidents.infrastructure.tables import investigations
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, NotFound
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork

T = investigations


class SqlInvestigationRepository:
    """Maps rows to aggregates by hand: the domain stays persistence-ignorant."""

    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, item: Investigation) -> None:
        item.version = 1
        await self._session.execute(insert(T).values(id=item.id.value, **_columns(item), version=1))
        self._uow.track(item)

    async def get(self, item_id: InvestigationId) -> Investigation:
        row = (
            (await self._session.execute(select(T).where(T.c.id == item_id.value)))
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise NotFound(f"investigation {item_id} not found")
        return self._track(_to_domain(row))

    async def save(self, item: Investigation, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != item.version:
            raise ConcurrencyConflict(
                f"investigation {item.id} is at version {item.version}, not {expected_version}"
            )
        if not item.pending_events:
            return
        result = await self._session.execute(
            update(T)
            .where(T.c.id == item.id.value, T.c.version == item.version)
            .values(**_columns(item), version=item.version + 1)
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"investigation {item.id} was changed concurrently")
        item.version += 1

    async def next_number(self) -> int:
        highest = (await self._session.execute(select(func.max(T.c.number)))).scalar()
        return int(highest or 0) + 1

    async def search(
        self, *, kinds: Sequence[str], severities: Sequence[str], statuses: Sequence[str]
    ) -> list[Investigation]:
        query = select(T)
        if kinds:
            query = query.where(T.c.kind.in_(kinds))
        if severities:
            query = query.where(T.c.severity.in_(severities))
        if statuses:
            query = query.where(T.c.status.in_(statuses))
        rows = (await self._session.execute(query.order_by(T.c.updated_at.desc()))).mappings()
        return [self._track(_to_domain(row)) for row in rows]

    def _track(self, item: Investigation) -> Investigation:
        self._uow.track(item)
        return item


def _columns(x: Investigation) -> dict[str, Any]:
    return {
        "number": x.number,
        "kind": x.kind,
        "title": x.title,
        "severity": x.severity,
        "status": x.status,
        "sources": [
            {"system": s.system, "key": s.key, "url": s.url, "label": s.label, "detail": s.detail}
            for s in x.sources
        ],
        "notes_md": x.notes_md,
        "root_cause_md": x.root_cause_md,
        "root_cause_unknown": x.root_cause_unknown,
        "opened_at": x.opened_at,
        "updated_at": x.updated_at,
        "resolved_at": x.resolved_at,
        "closed_at": x.closed_at,
    }


def _to_domain(row: Any) -> Investigation:
    return Investigation(
        InvestigationId(row["id"]),
        number=row["number"],
        kind=row["kind"],
        title=row["title"],
        severity=row["severity"],
        status=row["status"],
        sources=tuple(
            SourceRef(s["system"], s["key"], s["url"], s["label"], s.get("detail", ""))
            for s in row["sources"]
        ),
        notes_md=row["notes_md"],
        root_cause_md=row["root_cause_md"],
        root_cause_unknown=row["root_cause_unknown"],
        opened_at=row["opened_at"],
        updated_at=row["updated_at"],
        resolved_at=row["resolved_at"],
        closed_at=row["closed_at"],
        version=row["version"],
    )


class SqlIncidentsUnitOfWork(SqlAlchemyUnitOfWork):
    """Implements ``IncidentsUnitOfWork``: a transaction plus this module's repositories."""

    def __init__(self, db: Database, registry: EventRegistry, on_committed: Any = None) -> None:
        super().__init__(db, registry, on_committed)

    @property
    def investigations(self) -> InvestigationRepository:
        return SqlInvestigationRepository(self.session, self)
