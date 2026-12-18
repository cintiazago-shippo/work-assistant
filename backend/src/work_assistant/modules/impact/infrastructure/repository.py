"""SQLAlchemy adapters for Impact's ports."""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

from sqlalchemy import RowMapping, Text, cast, delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.modules.impact.application.ports import (
    DeliveryRepository,
    ImportRunRepository,
    PresentingRepository,
    RatingCounts,
    ReviewRepository,
)
from work_assistant.modules.impact.domain.curation import Curation
from work_assistant.modules.impact.domain.delivery import (
    Delivery,
    DeliveryId,
    DeliverySource,
    TicketInfo,
    TicketRole,
)
from work_assistant.modules.impact.domain.import_run import ImportRun, ImportRunId
from work_assistant.modules.impact.domain.metrics import Flow, Size
from work_assistant.modules.impact.domain.rating import ComplexityLevel, Rating
from work_assistant.modules.impact.domain.review import MyReviewing, ReviewDone, ReviewDoneId
from work_assistant.modules.impact.infrastructure.tables import (
    deliveries,
    import_runs,
    reviews,
    settings,
    whats_next,
)
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork


class _Repo:
    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow


class SqlDeliveryRepository(_Repo):
    async def add(self, item: Delivery) -> None:
        item.version = 1
        await self._session.execute(
            insert(deliveries).values(id=item.id.value, **_delivery_columns(item))
        )
        self._uow.track(item)

    async def save(self, item: Delivery) -> None:
        if not item.pending_events:
            return
        result = await self._session.execute(
            update(deliveries)
            .where(deliveries.c.id == item.id.value, deliveries.c.version == item.version)
            .values(**{**_delivery_columns(item), "version": item.version + 1})
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"delivery {item.external_id} was changed concurrently")
        item.version += 1

    async def by_external_ids(self, external_ids: Sequence[str]) -> dict[str, Delivery]:
        if not external_ids:
            return {}
        query = select(deliveries).where(deliveries.c.external_id.in_(list(external_ids)))
        found = [_delivery(r) for r in (await self._session.execute(query)).mappings()]
        for item in found:
            self._uow.track(item)
        return {d.external_id: d for d in found}

    async def get(self, item_id: DeliveryId) -> Delivery | None:
        row = (
            (
                await self._session.execute(
                    select(deliveries).where(deliveries.c.id == item_id.value)
                )
            )
            .mappings()
            .first()
        )
        return self._tracked(row)

    async def by_rating_run(self, run_id: str) -> Delivery | None:
        query = select(deliveries).where(deliveries.c.rating_run_id == run_id)
        return self._tracked((await self._session.execute(query)).mappings().first())

    async def waiting_for_rating(self, limit: int) -> list[Delivery]:
        query = (
            select(deliveries)
            .where(
                deliveries.c.ai_level.is_(None),
                deliveries.c.rating_run_id.is_(None),
                deliveries.c.rating_error.is_(None),
            )
            .order_by(deliveries.c.merged_at.desc(), deliveries.c.id)
            .limit(limit)
        )
        found = [_delivery(r) for r in (await self._session.execute(query)).mappings()]
        for item in found:
            self._uow.track(item)
        return found

    async def being_rated(self) -> list[str]:
        query = select(deliveries.c.rating_run_id).where(deliveries.c.rating_run_id.is_not(None))
        return [r for r in (await self._session.execute(query)).scalars() if r]

    async def rating_counts(self) -> RatingCounts:
        c = deliveries.c
        running = c.rating_run_id.is_not(None)
        query = select(
            func.count().filter(c.ai_level.is_(None), ~running, c.rating_error.is_(None)),
            func.count().filter(running),
            func.count().filter(c.ai_level.is_not(None), ~running),
            func.count().filter(c.ai_level.is_(None), ~running, c.rating_error.is_not(None)),
        )
        waiting, rating, rated, failed = (await self._session.execute(query)).one()
        return RatingCounts(waiting=waiting, rating=rating, rated=rated, failed=failed)

    async def auto_rating_cost_since(self, start: datetime) -> float:
        c = deliveries.c
        query = select(func.coalesce(func.sum(c.rating_cost_usd), 0.0)).where(
            c.rating_run_auto.is_(True), c.rating_run_at >= start, c.rating_run_id.is_(None)
        )
        return float((await self._session.execute(query)).scalar_one())

    def _tracked(self, row: RowMapping | None) -> Delivery | None:
        if row is None:
            return None
        item = _delivery(row)
        self._uow.track(item)
        return item

    async def unlinked_prs(self, limit: int) -> list[Delivery]:
        query = (
            select(deliveries)
            .where(
                deliveries.c.source == DeliverySource.GITHUB_PR.value,
                deliveries.c.jira_keys.is_(None),
            )
            .order_by(deliveries.c.merged_at)
            .limit(limit)
        )
        return [_delivery(r) for r in (await self._session.execute(query)).mappings()]

    async def prs_for_keys(self, keys: Sequence[str]) -> list[Delivery]:
        if not keys:
            return []
        query = (
            select(deliveries)
            .where(deliveries.c.jira_keys.op("?|")(cast(list(keys), ARRAY(Text))))
            .order_by(deliveries.c.merged_at)
        )
        return [_delivery(r) for r in (await self._session.execute(query)).mappings()]

    async def known(self, external_ids: Sequence[str]) -> set[str]:
        if not external_ids:
            return set()
        query = select(deliveries.c.external_id).where(
            deliveries.c.external_id.in_(list(external_ids))
        )
        return set((await self._session.execute(query)).scalars())

    async def merged_between(self, start: datetime, end: datetime) -> list[Delivery]:
        return await self._between(DeliverySource.GITHUB_PR, start, end)

    async def resolved_between(self, start: datetime, end: datetime) -> list[Delivery]:
        return await self._between(DeliverySource.JIRA_ISSUE, start, end)

    async def _between(
        self, source: DeliverySource, start: datetime, end: datetime
    ) -> list[Delivery]:
        query = (
            select(deliveries)
            .where(
                deliveries.c.source == source.value,
                deliveries.c.merged_at >= start,
                deliveries.c.merged_at < end,
            )
            .order_by(deliveries.c.merged_at.desc())
        )
        return [_delivery(r) for r in (await self._session.execute(query)).mappings()]


def _delivery_columns(item: Delivery) -> dict[str, Any]:
    t = item.ticket
    return {
        "source": item.source.value,
        "external_id": item.external_id,
        "url": item.url,
        "title": item.title,
        "repo": item.repo,
        "author": item.author,
        "opened_at": item.opened_at,
        "merged_at": item.merged_at,
        "first_commit_at": item.first_commit_at,
        "base": item.base,
        "stacked": item.stacked,
        "additions": item.size.additions,
        "deletions": item.size.deletions,
        "files": item.size.files,
        "test_files": item.size.test_files,
        "cycle_time_s": item.flow.cycle_time_s,
        "review_rounds": item.flow.review_rounds,
        "review_comments": item.flow.review_comments,
        "reviewers": list(item.flow.reviewers),
        "imported_at": item.imported_at,
        "head_ref": item.head_ref,
        "jira_keys": None if item.jira_keys is None else list(item.jira_keys),
        "issue_type": t.issue_type if t else None,
        "priority": t.priority if t else None,
        "points": t.points if t else None,
        "project": t.project if t else None,
        "epic_key": t.epic_key if t else None,
        "epic_title": t.epic_title if t else None,
        "role": t.role.value if t else None,
        **_rating_columns(item.rating),
        "pinned": item.curation.pinned,
        "hidden": item.curation.hidden,
        "note": item.curation.note,
        "version": item.version,
    }


def _rating_columns(r: Rating) -> dict[str, Any]:
    return {
        "ai_level": r.ai_level.value if r.ai_level else None,
        "rating_reason": r.reason,
        "rating_model": r.model,
        "rated_at": r.rated_at,
        "my_level": r.my_level.value if r.my_level else None,
        "my_level_at": r.my_level_at,
        "rating_run_id": r.run_id,
        "rating_run_auto": r.run_auto,
        "rating_run_at": r.run_at,
        "rating_cost_usd": r.cost_usd,
        "rating_error": r.error,
    }


def _rating(row: RowMapping) -> Rating:
    return Rating(
        ai_level=ComplexityLevel(row["ai_level"]) if row["ai_level"] else None,
        reason=row["rating_reason"],
        model=row["rating_model"],
        rated_at=row["rated_at"],
        my_level=ComplexityLevel(row["my_level"]) if row["my_level"] else None,
        my_level_at=row["my_level_at"],
        run_id=row["rating_run_id"],
        run_auto=row["rating_run_auto"],
        run_at=row["rating_run_at"],
        cost_usd=row["rating_cost_usd"],
        error=row["rating_error"],
    )


def _delivery(row: RowMapping) -> Delivery:
    return Delivery(
        DeliveryId(row["id"]),
        source=DeliverySource(row["source"]),
        external_id=row["external_id"],
        url=row["url"],
        title=row["title"],
        repo=row["repo"],
        author=row["author"],
        opened_at=row["opened_at"],
        merged_at=row["merged_at"],
        first_commit_at=row["first_commit_at"],
        base=row["base"],
        stacked=row["stacked"],
        size=Size(row["additions"], row["deletions"], row["files"], row["test_files"]),
        flow=Flow(
            row["cycle_time_s"],
            row["review_rounds"],
            row["review_comments"],
            tuple(row["reviewers"]),
        ),
        imported_at=row["imported_at"],
        head_ref=row["head_ref"],
        jira_keys=None if row["jira_keys"] is None else tuple(row["jira_keys"]),
        ticket=TicketInfo(
            issue_type=row["issue_type"] or "",
            priority=row["priority"],
            points=row["points"],
            project=row["project"] or "",
            epic_key=row["epic_key"],
            epic_title=row["epic_title"],
            role=TicketRole(row["role"] or TicketRole.ASSIGNEE.value),
        )
        if row["source"] == DeliverySource.JIRA_ISSUE.value
        else None,
        rating=_rating(row),
        curation=Curation(pinned=row["pinned"], hidden=row["hidden"], note=row["note"]),
        version=row["version"],
    )


class SqlReviewRepository(_Repo):
    async def by_external_id(self, external_id: str) -> ReviewDone | None:
        query = select(reviews).where(reviews.c.external_id == external_id)
        row = (await self._session.execute(query)).mappings().one_or_none()
        if row is None:
            return None
        item = _review(row)
        self._uow.track(item)
        return item

    async def add(self, item: ReviewDone) -> None:
        item.version = 1
        await self._session.execute(
            insert(reviews).values(id=item.id.value, **_review_columns(item))
        )
        self._uow.track(item)

    async def save(self, item: ReviewDone) -> None:
        if not item.pending_events:
            return
        result = await self._session.execute(
            update(reviews)
            .where(reviews.c.id == item.id.value, reviews.c.version == item.version)
            .values(**{**_review_columns(item), "version": item.version + 1})
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"review {item.external_id} was changed concurrently")
        item.version += 1

    async def reviewed_between(self, start: datetime, end: datetime) -> list[ReviewDone]:
        query = (
            select(reviews)
            .where(reviews.c.first_review_at >= start, reviews.c.first_review_at < end)
            .order_by(reviews.c.first_review_at.desc())
        )
        return [_review(r) for r in (await self._session.execute(query)).mappings()]


def _review_columns(item: ReviewDone) -> dict[str, Any]:
    return {
        "external_id": item.external_id,
        "url": item.url,
        "title": item.title,
        "repo": item.repo,
        "author": item.author,
        "opened_at": item.opened_at,
        "states": ",".join(item.mine.states),
        "my_comments": item.mine.comments,
        "first_review_at": item.mine.first_review_at,
        "pr_state": item.pr_state,
        "pr_merged_at": item.pr_merged_at,
        "version": item.version,
    }


def _review(row: RowMapping) -> ReviewDone:
    return ReviewDone(
        ReviewDoneId(row["id"]),
        external_id=row["external_id"],
        url=row["url"],
        title=row["title"],
        repo=row["repo"],
        author=row["author"],
        opened_at=row["opened_at"],
        mine=MyReviewing(
            tuple(s for s in row["states"].split(",") if s),
            row["my_comments"],
            row["first_review_at"],
        ),
        pr_state=row["pr_state"],
        pr_merged_at=row["pr_merged_at"],
        version=row["version"],
    )


class SqlImportRunRepository(_Repo):
    async def get(self) -> ImportRun | None:
        row = (await self._session.execute(select(import_runs).limit(1))).mappings().one_or_none()
        if row is None:
            return None
        item = ImportRun(
            ImportRunId(row["id"]),
            cursor=row["cursor"],
            last_success_at=row["last_success_at"],
            last_error=row["last_error"],
            retry_at=row["retry_at"],
            prs=row["prs"],
            reviews=row["reviews"],
            tickets=row["tickets"],
            jira_cursor=row["jira_cursor"],
            jira_error=row["jira_error"],
            version=row["version"],
        )
        self._uow.track(item)
        return item

    async def add(self, item: ImportRun) -> None:
        item.version = 1
        await self._session.execute(
            insert(import_runs).values(id=item.id.value, **_run_columns(item))
        )
        self._uow.track(item)

    async def save(self, item: ImportRun) -> None:
        if not item.pending_events:
            return
        result = await self._session.execute(
            update(import_runs)
            .where(import_runs.c.id == item.id.value, import_runs.c.version == item.version)
            .values(**{**_run_columns(item), "version": item.version + 1})
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict("the import's state was changed concurrently")
        item.version += 1


def _run_columns(item: ImportRun) -> dict[str, Any]:
    return {
        "cursor": item.cursor,
        "last_success_at": item.last_success_at,
        "last_error": item.last_error,
        "retry_at": item.retry_at,
        "prs": item.prs,
        "reviews": item.reviews,
        "tickets": item.tickets,
        "jira_cursor": item.jira_cursor,
        "jira_error": item.jira_error,
        "version": item.version,
    }


class SqlPresentingRepository:
    """Implements ``PresentingRepository``: plain rows, no events (S3.5.5)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def name(self) -> str | None:
        query = select(settings.c.presenter_name).where(settings.c.id == 1)
        return (await self._session.execute(query)).scalar_one_or_none()

    async def set_name(self, name: str | None) -> None:
        stmt = pg_insert(settings).values(id=1, presenter_name=name)
        await self._session.execute(
            stmt.on_conflict_do_update(index_elements=["id"], set_={"presenter_name": name})
        )

    async def whats_next(self, first: date, last: date) -> str | None:
        query = select(whats_next.c.text).where(
            whats_next.c.first_day == first, whats_next.c.last_day == last
        )
        return (await self._session.execute(query)).scalar_one_or_none()

    async def set_whats_next(self, first: date, last: date, text: str | None) -> None:
        if text is None:
            await self._session.execute(
                delete(whats_next).where(
                    whats_next.c.first_day == first, whats_next.c.last_day == last
                )
            )
            return
        stmt = pg_insert(whats_next).values(first_day=first, last_day=last, text=text)
        await self._session.execute(
            stmt.on_conflict_do_update(
                index_elements=["first_day", "last_day"], set_={"text": text}
            )
        )


class SqlImpactUnitOfWork(SqlAlchemyUnitOfWork):
    """Implements ``ImpactUnitOfWork``."""

    def __init__(self, db: Database, registry: EventRegistry, on_committed: Any = None) -> None:
        super().__init__(db, registry, on_committed)

    @property
    def deliveries(self) -> DeliveryRepository:
        return SqlDeliveryRepository(self.session, self)

    @property
    def reviews(self) -> ReviewRepository:
        return SqlReviewRepository(self.session, self)

    @property
    def imports(self) -> ImportRunRepository:
        return SqlImportRunRepository(self.session, self)

    @property
    def presenting(self) -> PresentingRepository:
        return SqlPresentingRepository(self.session)
