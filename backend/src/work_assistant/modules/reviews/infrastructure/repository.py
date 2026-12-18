"""SQLAlchemy adapters for this module's ports."""

from typing import Any

from sqlalchemy import and_, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.modules.reviews.application.ports import ReviewRequestRepository
from work_assistant.modules.reviews.domain.review_request import (
    Ci,
    PrFacts,
    PrRef,
    ReviewRequest,
    ReviewRequestId,
    Snooze,
)
from work_assistant.modules.reviews.infrastructure.tables import review_requests as t
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, NotFound
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork


class SqlReviewRequestRepository:
    """Maps rows to aggregates by hand: the domain stays persistence-ignorant."""

    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, item: ReviewRequest) -> None:
        item.version = 1
        await self._session.execute(
            insert(t).values(id=item.id.value, **_columns(item), version=item.version)
        )
        self._uow.track(item)

    async def save(self, item: ReviewRequest) -> None:
        if not item.pending_events:
            return
        result = await self._session.execute(
            update(t)
            .where(t.c.id == item.id.value, t.c.version == item.version)
            .values(**_columns(item), version=item.version + 1)
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"review request {item.pr} was changed concurrently")
        item.version += 1

    async def get(self, item_id: ReviewRequestId) -> ReviewRequest:
        row = (
            (await self._session.execute(select(t).where(t.c.id == item_id.value)))
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise NotFound(f"review request {item_id} not found")
        return self._track(_to_domain(row))

    async def by_prs(self, prs: list[PrRef]) -> dict[PrRef, ReviewRequest]:
        if not prs:
            return {}
        match = or_(
            *(and_(t.c.owner == p.owner, t.c.repo == p.repo, t.c.number == p.number) for p in prs)
        )
        rows = (await self._session.execute(select(t).where(match))).mappings()
        found = [self._track(_to_domain(r)) for r in rows]
        return {r.pr: r for r in found}

    async def active(self) -> list[ReviewRequest]:
        rows = (await self._session.execute(select(t).where(t.c.active))).mappings()
        return [self._track(_to_domain(r)) for r in rows]

    def _track(self, item: ReviewRequest) -> ReviewRequest:
        self._uow.track(item)
        return item


def _columns(item: ReviewRequest) -> dict[str, Any]:
    f = item.facts
    return {
        "owner": item.pr.owner,
        "repo": item.pr.repo,
        "number": item.pr.number,
        "url": f.url,
        "title": f.title[:500],
        "author": f.author,
        "author_is_bot": f.author_is_bot,
        "draft": f.draft,
        "labels": list(f.labels),
        "additions": f.additions,
        "deletions": f.deletions,
        "changed_files": f.changed_files,
        "head_sha": f.head_sha,
        "head_branch": f.head_branch[:300],
        "ci": f.ci.value,
        "stacked": f.stacked,
        "to_me": f.to_me,
        "teams": list(f.teams),
        "requested_at": item.requested_at,
        "active": item.active,
        "status": item.status,
        "snooze_until": item.snooze.until if item.snooze else None,
        "snooze_head_sha": item.snooze.head_sha if item.snooze else None,
        "order_key": item.order_key,
        "synced_at": item.synced_at,
        "created_at": item.created_at,
    }


def _to_domain(row: Any) -> ReviewRequest:
    snooze = (
        Snooze(until=row["snooze_until"], head_sha=row["snooze_head_sha"])
        if row["snooze_until"] or row["snooze_head_sha"]
        else None
    )
    return ReviewRequest(
        ReviewRequestId(row["id"]),
        pr=PrRef(row["owner"], row["repo"], row["number"]),
        facts=PrFacts(
            url=row["url"],
            title=row["title"],
            author=row["author"],
            author_is_bot=row["author_is_bot"],
            draft=row["draft"],
            labels=tuple(row["labels"]),
            additions=row["additions"],
            deletions=row["deletions"],
            changed_files=row["changed_files"],
            head_sha=row["head_sha"],
            head_branch=row["head_branch"],
            ci=Ci(row["ci"]),
            stacked=row["stacked"],
            to_me=row["to_me"],
            teams=tuple(row["teams"]),
        ),
        requested_at=row["requested_at"],
        active=row["active"],
        status=row["status"],
        snooze=snooze,
        order_key=row["order_key"],
        synced_at=row["synced_at"],
        created_at=row["created_at"],
        version=row["version"],
    )


class SqlReviewsUnitOfWork(SqlAlchemyUnitOfWork):
    """Implements ``ReviewsUnitOfWork``: a transaction plus this module's repositories."""

    def __init__(self, db: Database, registry: EventRegistry, on_committed: Any = None) -> None:
        super().__init__(db, registry, on_committed)

    @property
    def reviews(self) -> ReviewRequestRepository:
        return SqlReviewRequestRepository(self.session, self)
