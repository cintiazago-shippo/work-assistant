"""SQLAlchemy adapters for Impact's ports."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import RowMapping, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.modules.impact.application.ports import (
    DeliveryRepository,
    ImportRunRepository,
    ReviewRepository,
)
from work_assistant.modules.impact.domain.delivery import Delivery, DeliveryId, DeliverySource
from work_assistant.modules.impact.domain.import_run import ImportRun, ImportRunId
from work_assistant.modules.impact.domain.metrics import Flow, Size
from work_assistant.modules.impact.domain.review import MyReviewing, ReviewDone, ReviewDoneId
from work_assistant.modules.impact.infrastructure.tables import deliveries, import_runs, reviews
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
            insert(deliveries).values(
                id=item.id.value,
                source=item.source.value,
                external_id=item.external_id,
                url=item.url,
                title=item.title,
                repo=item.repo,
                author=item.author,
                opened_at=item.opened_at,
                merged_at=item.merged_at,
                first_commit_at=item.first_commit_at,
                base=item.base,
                stacked=item.stacked,
                additions=item.size.additions,
                deletions=item.size.deletions,
                files=item.size.files,
                test_files=item.size.test_files,
                cycle_time_s=item.flow.cycle_time_s,
                review_rounds=item.flow.review_rounds,
                review_comments=item.flow.review_comments,
                reviewers=list(item.flow.reviewers),
                imported_at=item.imported_at,
                version=item.version,
            )
        )
        self._uow.track(item)

    async def known(self, external_ids: Sequence[str]) -> set[str]:
        if not external_ids:
            return set()
        query = select(deliveries.c.external_id).where(
            deliveries.c.external_id.in_(list(external_ids))
        )
        return set((await self._session.execute(query)).scalars())

    async def merged_between(self, start: datetime, end: datetime) -> list[Delivery]:
        query = (
            select(deliveries)
            .where(deliveries.c.merged_at >= start, deliveries.c.merged_at < end)
            .order_by(deliveries.c.merged_at.desc())
        )
        return [_delivery(r) for r in (await self._session.execute(query)).mappings()]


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
        "version": item.version,
    }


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
