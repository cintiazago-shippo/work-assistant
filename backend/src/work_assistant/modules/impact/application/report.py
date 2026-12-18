"""What the Impact page reads (F8 IMP-FR-11, 12, 17; S3.5.1 subset). Read only."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from statistics import median

from work_assistant.modules.impact.application.importer import ImportGitHubHandler
from work_assistant.modules.impact.application.ports import AppReader, AppTask, ImpactUnitOfWork
from work_assistant.modules.impact.application.rating import RateBatchHandler
from work_assistant.modules.impact.domain.delivery import Delivery
from work_assistant.modules.impact.domain.rating import Rating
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
class RatingView:
    """A delivery's complexity (S3.5.3): ``level`` is mine if set, else the AI's."""

    level: str | None
    #: unrated | rating | rated | failed
    state: str
    ai_level: str | None
    reason: str | None
    model: str | None
    cost_usd: float
    rated_at: datetime | None
    my_level: str | None
    error: str | None

    @staticmethod
    def of(r: Rating) -> "RatingView":
        return RatingView(
            level=r.level.value if r.level else None,
            state=r.state.value,
            ai_level=r.ai_level.value if r.ai_level else None,
            reason=r.reason,
            model=r.model,
            cost_usd=r.cost_usd,
            rated_at=r.rated_at,
            my_level=r.my_level.value if r.my_level else None,
            error=r.error,
        )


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
    jira_keys: list[str] = field(default_factory=list)
    task: "TaskRef | None" = None
    rating: RatingView | None = None
    version: int = 0

    @staticmethod
    def of(d: Delivery, task: "TaskRef | None" = None) -> "DeliveryView":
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
            jira_keys=list(d.jira_keys or ()),
            task=task,
            rating=RatingView.of(d.rating),
            version=d.version,
        )


@dataclass(frozen=True)
class TaskRef:
    """A task in the app, done (S3.5.2)."""

    id: str
    title: str


@dataclass(frozen=True)
class LinkedPr:
    external_id: str
    title: str
    url: str
    additions: int
    deletions: int


@dataclass(frozen=True)
class TicketView:
    id: str
    key: str
    url: str
    title: str
    issue_type: str
    priority: str | None
    points: float | None
    project: str
    epic_key: str | None
    epic_title: str | None
    #: assignee | copilot | via_pr (M3.5-D12)
    role: str
    resolved_at: datetime
    prs: list[LinkedPr]
    task: TaskRef | None
    rating: RatingView | None = None
    version: int = 0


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
    tickets_done: int = 0
    tasks_done: int = 0
    agent_runs: int = 0
    agent_cost_usd: float = 0.0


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
    tickets: int = 0
    #: Why the last run couldn't read Jira (GitHub still imported).
    jira_error: str | None = None
    rating: "RatingProgress | None" = None


@dataclass(frozen=True)
class RatingProgress:
    """The ratings (S3.5.3): how many wait for the job, go, are rated or failed, and what
    automatic ratings spent today against their cap."""

    waiting: int
    rating: int
    rated: int
    failed: int
    spent_today_usd: float
    daily_cap_usd: float


def numbers(
    deliveries: list[Delivery],
    reviews: list[ReviewDone],
    tickets: list[Delivery] | None = None,
    tasks: list[AppTask] | None = None,
) -> Numbers:
    tasks = tasks or []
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
        tickets_done=len(tickets or []),
        tasks_done=len(tasks),
        agent_runs=sum(t.agent_runs for t in tasks),
        agent_cost_usd=round(sum(t.agent_cost_usd for t in tasks), 2),
    )


#: A ticket's or PR's task is looked for among tasks done this long around the period.
TASK_MARGIN = timedelta(days=60)


class _Reader:
    def __init__(self, *, uow: UowFactory, clock: Clock, app: AppReader) -> None:
        self._uow = uow
        self._clock = clock
        self._app = app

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

    async def _tickets(self, period: Period) -> list[Delivery]:
        async with self._uow() as uow:
            return await uow.deliveries.resolved_between(*self._range(period))

    async def _tasks(self, period: Period, *, margin: timedelta = timedelta(0)) -> list[AppTask]:
        start, end = self._range(period)
        return await self._app.tasks_done(start - margin, end + margin)


def _task_for(
    tasks: list[AppTask], *, pr: str | None = None, key: str | None = None
) -> TaskRef | None:
    for t in tasks:
        if (pr and pr in t.prs) or (key and t.jira_key == key):
            return TaskRef(t.id, t.title)
    return None


class ListDeliveriesHandler(_Reader):
    async def __call__(self, period: Period) -> list[DeliveryView]:
        tasks = await self._tasks(period, margin=TASK_MARGIN)
        return [
            DeliveryView.of(d, _task_for(tasks, pr=d.external_id))
            for d in await self._deliveries(period)
        ]


class ListTicketsHandler(_Reader):
    """Tickets resolved in the period with their PRs and task (IMP-FR-02)."""

    async def __call__(self, period: Period) -> list[TicketView]:
        tickets = await self._tickets(period)
        async with self._uow() as uow:
            prs = await uow.deliveries.prs_for_keys([t.external_id for t in tickets])
        tasks = await self._tasks(period, margin=TASK_MARGIN)
        found: list[TicketView] = []
        for t in tickets:
            info = t.ticket
            assert info is not None  # noqa: S101 - tickets have their info
            linked = [p for p in prs if t.external_id in (p.jira_keys or ())]
            task = _task_for(tasks, key=t.external_id) or next(
                (r for p in linked if (r := _task_for(tasks, pr=p.external_id))), None
            )
            found.append(
                TicketView(
                    id=str(t.id),
                    key=t.external_id,
                    url=t.url,
                    title=t.title,
                    issue_type=info.issue_type,
                    priority=info.priority,
                    points=info.points,
                    project=info.project,
                    epic_key=info.epic_key,
                    epic_title=info.epic_title,
                    role=info.role.value,
                    resolved_at=t.resolved_at,
                    prs=[
                        LinkedPr(p.external_id, p.title, p.url, p.size.additions, p.size.deletions)
                        for p in linked
                    ],
                    task=task,
                    rating=RatingView.of(t.rating),
                    version=t.version,
                )
            )
        return found


class ListReviewsHandler(_Reader):
    async def __call__(self, period: Period) -> list[ReviewView]:
        return [ReviewView.of(r) for r in await self._reviews(period)]


class SummaryHandler(_Reader):
    """Counts and medians, with the previous period when asked (IMP-FR-11, 12)."""

    async def __call__(
        self, period: Period, *, compare: bool = True, previous: Period | None = None
    ) -> Summary:
        current = await self._numbers(period)
        if not compare:
            return Summary(period.first, period.last, current)
        before = previous or period.previous()
        return Summary(
            period.first,
            period.last,
            current,
            before.first,
            before.last,
            await self._numbers(before),
        )

    async def _numbers(self, period: Period) -> Numbers:
        return numbers(
            await self._deliveries(period),
            await self._reviews(period),
            await self._tickets(period),
            await self._tasks(period),
        )


class ImportStatusHandler:
    def __init__(
        self,
        *,
        uow: UowFactory,
        importer: ImportGitHubHandler,
        rater: RateBatchHandler | None = None,
    ) -> None:
        self._uow = uow
        self._importer = importer
        self._rater = rater

    async def __call__(self) -> ImportStatus:
        # Whether it runs is read before the run's row: an import that ends while this reads the
        # database must show as still running, not as "stopped" with the row from before it.
        progress = self._importer.progress
        async with self._uow() as uow:
            run = await uow.imports.get()
            counts = await uow.deliveries.rating_counts() if self._rater else None
        rating = (
            RatingProgress(
                waiting=counts.waiting,
                rating=counts.rating,
                rated=counts.rated,
                failed=counts.failed,
                spent_today_usd=round(await self._rater.spent_today(), 4),
                daily_cap_usd=self._rater.daily_cap_usd,
            )
            if self._rater is not None and counts is not None
            else None
        )
        return ImportStatus(
            running=progress.running,
            step=progress.step,
            last_success_at=run.last_success_at if run else None,
            last_error=run.last_error if run else None,
            retry_at=run.retry_at if run else None,
            prs=run.prs if run else 0,
            reviews=run.reviews if run else 0,
            backfilled=bool(run and run.backfilled),
            tickets=run.tickets if run else 0,
            jira_error=run.jira_error if run else None,
            rating=rating,
        )


class RefreshHandler:
    """*Refresh*: starts the import now, in the background; ignored while one runs."""

    def __init__(self, *, importer: ImportGitHubHandler, status: ImportStatusHandler) -> None:
        self._importer = importer
        self._status = status

    async def __call__(self) -> ImportStatus:
        self._importer.start()
        return await self._status()
