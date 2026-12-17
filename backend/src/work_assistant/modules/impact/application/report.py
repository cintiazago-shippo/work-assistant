"""What the Impact page reads (F8 IMP-FR-11, 12, 17; S3.5.1 subset). Read only."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from statistics import median

from work_assistant.modules.impact.application.importer import ImportGitHubHandler
from work_assistant.modules.impact.application.ports import ImpactUnitOfWork
from work_assistant.modules.impact.domain.delivery import Delivery
from work_assistant.modules.impact.domain.review import ReviewDone
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import InvalidValue

type UowFactory = Callable[[], ImpactUnitOfWork]

MAX_DAYS = 400


@dataclass(frozen=True)
class Period:
    first: date
    last: date  # inclusive

    def __post_init__(self) -> None:
        if self.last < self.first:
            raise InvalidValue("the period ends before it starts")
        if (self.last - self.first).days > MAX_DAYS:
            raise InvalidValue(f"a period is at most {MAX_DAYS} days")

    def previous(self) -> "Period":
        """The same number of days just before (the page sends calendar months itself)."""
        days = (self.last - self.first).days + 1
        return Period(self.first - timedelta(days=days), self.first - timedelta(days=1))


@dataclass(frozen=True)
class DeliveryView:
    id: str
    external_id: str
    url: str
    title: str
    repo: str
    opened_at: datetime
    merged_at: datetime
    stacked: bool
    additions: int
    deletions: int
    files: int
    test_files: int
    cycle_time_s: int | None
    review_rounds: int
    review_comments: int
    reviewers: list[str]

    @staticmethod
    def of(d: Delivery) -> "DeliveryView":
        return DeliveryView(
            id=str(d.id),
            external_id=d.external_id,
            url=d.url,
            title=d.title,
            repo=d.repo,
            opened_at=d.opened_at,
            merged_at=d.merged_at,
            stacked=d.stacked,
            additions=d.size.additions,
            deletions=d.size.deletions,
            files=d.size.files,
            test_files=d.size.test_files,
            cycle_time_s=d.flow.cycle_time_s,
            review_rounds=d.flow.review_rounds,
            review_comments=d.flow.review_comments,
            reviewers=list(d.flow.reviewers),
        )


@dataclass(frozen=True)
class ReviewView:
    id: str
    external_id: str
    url: str
    title: str
    repo: str
    author: str
    states: list[str]
    comments: int
    first_review_at: datetime
    first_response_s: int
    pr_state: str

    @staticmethod
    def of(r: ReviewDone) -> "ReviewView":
        return ReviewView(
            id=str(r.id),
            external_id=r.external_id,
            url=r.url,
            title=r.title,
            repo=r.repo,
            author=r.author,
            states=list(r.mine.states),
            comments=r.mine.comments,
            first_review_at=r.mine.first_review_at,
            first_response_s=r.first_response_s,
            pr_state=r.pr_state,
        )


@dataclass(frozen=True)
class Numbers:
    prs_merged: int
    prs_reviewed: int
    repos: int
    additions: int
    deletions: int
    files: int
    #: Share of changed files that are tests, 0-100; None without files.
    tests_pct: int | None
    median_cycle_time_s: int | None
    median_review_rounds: float | None


@dataclass(frozen=True)
class Summary:
    first: date
    last: date
    numbers: Numbers
    previous_first: date | None = None
    previous_last: date | None = None
    previous: Numbers | None = None


@dataclass(frozen=True)
class ImportStatus:
    running: bool
    step: str | None
    last_success_at: datetime | None
    last_error: str | None
    retry_at: datetime | None
    #: What the last successful run added.
    prs: int
    reviews: int
    #: False until the first import finished.
    backfilled: bool


def numbers(deliveries: list[Delivery], reviews: list[ReviewDone]) -> Numbers:
    files = sum(d.size.files for d in deliveries)
    cycle = [d.flow.cycle_time_s for d in deliveries if d.flow.cycle_time_s is not None]
    return Numbers(
        prs_merged=len(deliveries),
        prs_reviewed=len(reviews),
        repos=len({d.repo for d in deliveries}),
        additions=sum(d.size.additions for d in deliveries),
        deletions=sum(d.size.deletions for d in deliveries),
        files=files,
        tests_pct=round(100 * sum(d.size.test_files for d in deliveries) / files)
        if files
        else None,
        median_cycle_time_s=int(median(cycle)) if cycle else None,
        median_review_rounds=float(median(d.flow.review_rounds for d in deliveries))
        if deliveries
        else None,
    )


class _Reader:
    def __init__(self, *, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def _range(self, period: Period) -> tuple[datetime, datetime]:
        tz = self._clock.user_timezone()
        start = datetime.combine(period.first, time(0), tz).astimezone(UTC)
        end = datetime.combine(period.last + timedelta(days=1), time(0), tz).astimezone(UTC)
        return start, end

    async def _deliveries(self, period: Period) -> list[Delivery]:
        async with self._uow() as uow:
            return await uow.deliveries.merged_between(*self._range(period))

    async def _reviews(self, period: Period) -> list[ReviewDone]:
        async with self._uow() as uow:
            return await uow.reviews.reviewed_between(*self._range(period))


class ListDeliveriesHandler(_Reader):
    async def __call__(self, period: Period) -> list[DeliveryView]:
        return [DeliveryView.of(d) for d in await self._deliveries(period)]


class ListReviewsHandler(_Reader):
    async def __call__(self, period: Period) -> list[ReviewView]:
        return [ReviewView.of(r) for r in await self._reviews(period)]


class SummaryHandler(_Reader):
    """Counts and medians, with the previous period when asked (IMP-FR-11, 12)."""

    async def __call__(
        self, period: Period, *, compare: bool = True, previous: Period | None = None
    ) -> Summary:
        current = numbers(await self._deliveries(period), await self._reviews(period))
        if not compare:
            return Summary(period.first, period.last, current)
        before = previous or period.previous()
        return Summary(
            period.first,
            period.last,
            current,
            before.first,
            before.last,
            numbers(await self._deliveries(before), await self._reviews(before)),
        )


class ImportStatusHandler:
    def __init__(self, *, uow: UowFactory, importer: ImportGitHubHandler) -> None:
        self._uow = uow
        self._importer = importer

    async def __call__(self) -> ImportStatus:
        async with self._uow() as uow:
            run = await uow.imports.get()
        progress = self._importer.progress
        return ImportStatus(
            running=progress.running,
            step=progress.step,
            last_success_at=run.last_success_at if run else None,
            last_error=run.last_error if run else None,
            retry_at=run.retry_at if run else None,
            prs=run.prs if run else 0,
            reviews=run.reviews if run else 0,
            backfilled=bool(run and run.backfilled),
        )


class RefreshHandler:
    """*Refresh*: starts the import now, in the background; ignored while one runs."""

    def __init__(self, *, importer: ImportGitHubHandler, status: ImportStatusHandler) -> None:
        self._importer = importer
        self._status = status

    async def __call__(self) -> ImportStatus:
        self._importer.start()
        return await self._status()
