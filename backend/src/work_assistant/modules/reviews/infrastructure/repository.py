"""SQLAlchemy adapters for this module's ports."""

from typing import Any
from uuid import UUID

from sqlalchemy import and_, delete, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.modules.reviews.application.ports import (
    AiReviewRepository,
    DraftRepository,
    ReviewRequestRepository,
)
from work_assistant.modules.reviews.domain.ai_review import (
    AiReview,
    AiReviewId,
    AiState,
    Finding,
    Outcome,
)
from work_assistant.modules.reviews.domain.diff import DiffLines
from work_assistant.modules.reviews.domain.draft import DraftComment, DraftCommentId
from work_assistant.modules.reviews.domain.review_request import (
    Ci,
    PrFacts,
    PrRef,
    ReviewRequest,
    ReviewRequestId,
    Snooze,
)
from work_assistant.modules.reviews.infrastructure.tables import ai_reviews as a
from work_assistant.modules.reviews.infrastructure.tables import draft_comments as d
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
        "submitted_at": item.submitted_at,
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
        submitted_at=row["submitted_at"],
        version=row["version"],
    )


class SqlAiReviewRepository:
    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, review: AiReview) -> None:
        review.version = 1
        await self._session.execute(
            insert(a).values(id=review.id.value, **_ai_columns(review), version=1)
        )
        self._uow.track(review)

    async def save(self, review: AiReview) -> None:
        if not review.pending_events:
            return
        result = await self._session.execute(
            update(a)
            .where(a.c.id == review.id.value, a.c.version == review.version)
            .values(**_ai_columns(review), version=review.version + 1)
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"AI review {review.id} was changed concurrently")
        review.version += 1

    async def latest(self, request_id: str) -> AiReview | None:
        return (await self.latest_for([request_id])).get(request_id)

    async def latest_for(self, request_ids: list[str]) -> dict[str, AiReview]:
        if not request_ids:
            return {}
        ids = [ReviewRequestId.parse(i).value for i in request_ids]
        rows = (
            await self._session.execute(
                select(a)
                .where(a.c.request_id.in_(ids))
                .distinct(a.c.request_id)
                .order_by(a.c.request_id, a.c.started_at.desc(), a.c.id.desc())
            )
        ).mappings()
        found = [self._track(_ai_to_domain(r)) for r in rows]
        return {r.request_id: r for r in found}

    async def by_run(self, run_id: str) -> AiReview | None:
        row = (
            (await self._session.execute(select(a).where(a.c.run_id == run_id)))
            .mappings()
            .one_or_none()
        )
        return self._track(_ai_to_domain(row)) if row else None

    def _track(self, review: AiReview) -> AiReview:
        self._uow.track(review)
        return review


def _ai_columns(r: AiReview) -> dict[str, Any]:
    return {
        "request_id": ReviewRequestId.parse(r.request_id).value,
        "run_id": r.run_id,
        "head_sha": r.head_sha,
        "state": r.state.value,
        "checkout": r.checkout,
        "checkout_note": (r.checkout_note or None) and r.checkout_note[:300],
        "diff": {
            path: {"new": [list(x) for x in d.new], "old": [list(x) for x in d.old]}
            for path, d in r.diff.items()
        },
        "model": r.model,
        "summary": r.summary,
        "risk": r.risk,
        "risk_reason": r.risk_reason,
        "findings": [
            {
                "id": f.id,
                "file": f.file,
                "line": f.line,
                "side": f.side,
                "severity": f.severity,
                "category": f.category,
                "message": f.message,
                "suggested_comment": f.suggested_comment,
                "on_diff": f.on_diff,
            }
            for f in r.findings
        ],
        "cost_usd": r.cost_usd,
        "started_at": r.started_at,
        "finished_at": r.finished_at,
        "error": r.error,
        "outcomes": {k: {"state": o.state, "draft_id": o.draft_id} for k, o in r.outcomes.items()},
    }


def _ai_to_domain(row: Any) -> AiReview:
    request: UUID = row["request_id"]
    return AiReview(
        AiReviewId(row["id"]),
        request_id=str(ReviewRequestId(request)),
        run_id=row["run_id"],
        head_sha=row["head_sha"],
        state=AiState(row["state"]),
        checkout=row["checkout"],
        checkout_note=row["checkout_note"],
        diff={
            path: DiffLines(
                tuple((x[0], x[1]) for x in d["new"]), tuple((x[0], x[1]) for x in d["old"])
            )
            for path, d in row["diff"].items()
        },
        started_at=row["started_at"],
        model=row["model"],
        summary=row["summary"],
        risk=row["risk"],
        risk_reason=row["risk_reason"],
        findings=tuple(Finding(**f) for f in row["findings"]),
        cost_usd=row["cost_usd"],
        finished_at=row["finished_at"],
        error=row["error"],
        outcomes={k: Outcome(v["state"], v.get("draft_id")) for k, v in row["outcomes"].items()},
        version=row["version"],
    )


class SqlDraftRepository:
    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, draft: DraftComment) -> None:
        draft.version = 1
        await self._session.execute(
            insert(d).values(id=draft.id.value, **_draft_columns(draft), version=1)
        )
        self._uow.track(draft)

    async def save(self, draft: DraftComment) -> None:
        if not draft.pending_events:
            return
        result = await self._session.execute(
            update(d)
            .where(d.c.id == draft.id.value, d.c.version == draft.version)
            .values(**_draft_columns(draft), version=draft.version + 1)
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict("that comment was changed elsewhere: reload it")
        draft.version += 1

    async def remove(self, draft: DraftComment) -> None:
        await self._session.execute(delete(d).where(d.c.id == draft.id.value))

    async def get(self, request_id: str, draft_id: DraftCommentId) -> DraftComment:
        row = (
            (
                await self._session.execute(
                    select(d).where(
                        d.c.id == draft_id.value,
                        d.c.request_id == ReviewRequestId.parse(request_id).value,
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise NotFound(f"draft comment {draft_id} not found")
        return self._track(_draft_to_domain(row))

    async def for_request(self, request_id: str) -> list[DraftComment]:
        rows = (
            await self._session.execute(
                select(d)
                .where(d.c.request_id == ReviewRequestId.parse(request_id).value)
                .order_by(d.c.file, d.c.line.nulls_first(), d.c.created_at)
            )
        ).mappings()
        return [self._track(_draft_to_domain(r)) for r in rows]

    async def counts(self, request_ids: list[str]) -> dict[str, int]:
        if not request_ids:
            return {}
        ids = [ReviewRequestId.parse(i).value for i in request_ids]
        rows = await self._session.execute(
            select(d.c.request_id, func.count())
            .where(d.c.request_id.in_(ids))
            .group_by(d.c.request_id)
        )
        return {str(ReviewRequestId(r[0])): int(r[1]) for r in rows}

    def _track(self, draft: DraftComment) -> DraftComment:
        self._uow.track(draft)
        return draft


def _draft_columns(x: DraftComment) -> dict[str, Any]:
    return {
        "request_id": ReviewRequestId.parse(x.request_id).value,
        "file": x.file[:1000],
        "line": x.line,
        "side": x.side,
        "body": x.body,
        "finding_id": x.finding_id,
        "head_sha": x.head_sha,
        "line_text": x.line_text,
        "created_at": x.created_at,
        "updated_at": x.updated_at,
    }


def _draft_to_domain(row: Any) -> DraftComment:
    return DraftComment(
        DraftCommentId(row["id"]),
        request_id=str(ReviewRequestId(row["request_id"])),
        file=row["file"],
        line=row["line"],
        side=row["side"],
        body=row["body"],
        finding_id=row["finding_id"],
        head_sha=row["head_sha"],
        line_text=row["line_text"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        version=row["version"],
    )


class SqlReviewsUnitOfWork(SqlAlchemyUnitOfWork):
    """Implements ``ReviewsUnitOfWork``: a transaction plus this module's repositories."""

    def __init__(self, db: Database, registry: EventRegistry, on_committed: Any = None) -> None:
        super().__init__(db, registry, on_committed)

    @property
    def reviews(self) -> ReviewRequestRepository:
        return SqlReviewRequestRepository(self.session, self)

    @property
    def ai_reviews(self) -> AiReviewRepository:
        return SqlAiReviewRepository(self.session, self)

    @property
    def drafts(self) -> DraftRepository:
        return SqlDraftRepository(self.session, self)
