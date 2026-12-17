"""Import my merged PRs and the PRs I reviewed from GitHub (F8 IMP-FR-01, 03; M3.5-D8..D11).

One run at a time; the first imports the last N months month by month, newest first, so the
current month shows soon; later runs start two days before the cursor. Nothing is written
to GitHub.
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from work_assistant.modules.impact.application.ports import (
    GitHubReader,
    GitHubUnavailable,
    ImpactUnitOfWork,
    PrDetail,
)
from work_assistant.modules.impact.domain.delivery import Delivery, pr_external_id
from work_assistant.modules.impact.domain.import_run import ImportRun
from work_assistant.modules.impact.domain.metrics import (
    Flow,
    ReviewEvent,
    Size,
    cycle_time_s,
    is_bot,
    is_test_file,
    review_rounds,
    reviewers,
)
from work_assistant.modules.impact.domain.review import (
    REVIEW_STATES,
    MyReviewing,
    ReviewDone,
)
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import NotFound

log = logging.getLogger(__name__)

type UowFactory = Callable[[], ImpactUnitOfWork]


@dataclass(frozen=True)
class ImportConfig:
    backfill_months: int = 6


@dataclass(frozen=True)
class ImportProgress:
    running: bool = False
    #: "Importing September 2026…"
    step: str | None = None


def measure(detail: PrDetail, at: datetime) -> Delivery:
    """A merged PR of mine → a delivery with its size and flow (IMP-FR-03)."""
    ref = detail.ref
    assert ref.merged_at is not None  # noqa: S101 - only merged PRs get here
    events = [ReviewEvent(r.author, r.submitted_at, r.by_bot) for r in detail.reviews]
    first_commit = min((a for a, _ in detail.commits), default=None)
    comments = sum(1 for c in detail.comments if c.author != ref.author and not c.by_bot)
    return Delivery.import_pr(
        external_id=pr_external_id(ref.owner, ref.repo, ref.number),
        url=ref.url,
        title=ref.title,
        repo=f"{ref.owner}/{ref.repo}",
        author=ref.author,
        opened_at=ref.created_at,
        merged_at=ref.merged_at,
        first_commit_at=first_commit,
        base=detail.base,
        default_branch=detail.default_branch,
        size=Size(
            additions=detail.additions,
            deletions=detail.deletions,
            files=detail.changed_files or len(detail.files),
            test_files=sum(1 for f in detail.files if is_test_file(f)),
        ),
        flow=Flow(
            cycle_time_s=cycle_time_s(first_commit, ref.created_at, ref.merged_at),
            review_rounds=review_rounds(
                events, [c for _, c in detail.commits], author=ref.author, merged_at=ref.merged_at
            ),
            review_comments=comments,
            reviewers=reviewers(events, author=ref.author),
        ),
        at=at,
    )


def my_reviewing(detail: PrDetail, me: str) -> MyReviewing | None:
    """My review states (distinct, in order), my comments and my first review; None when I
    only left pending or dismissed reviews."""
    mine = [r for r in detail.reviews if r.author == me and r.state in REVIEW_STATES]
    if not mine:
        return None
    states = tuple(dict.fromkeys(r.state for r in mine))
    comments = sum(1 for c in detail.comments if c.author == me)
    return MyReviewing(states, comments, min(r.submitted_at for r in mine))


class ImportGitHubHandler:
    """The ``impact.import`` job and *Refresh*. Call it to import now; ``start()`` runs it
    in the background (a second call while running is ignored)."""

    def __init__(
        self, *, uow: UowFactory, clock: Clock, github: GitHubReader, config: ImportConfig
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._github = github
        self._config = config
        self._lock = asyncio.Lock()
        self._step: str | None = None
        self._task: asyncio.Task[None] | None = None
        self._waiting = False

    @property
    def running(self) -> bool:
        """Importing now, or about to (a delayed start that is still waiting doesn't count)."""
        task = self._task
        return self._lock.locked() or (task is not None and not task.done() and not self._waiting)

    @property
    def progress(self) -> ImportProgress:
        return ImportProgress(self.running, self._step)

    def start(self, *, delay_s: float = 0) -> bool:
        """Start in the background (after ``delay_s``); False when a run is going already.
        Starting now replaces a delayed start that is still waiting."""
        if self.running:
            return False
        if self._task is not None and not self._task.done():
            self._task.cancel()  # the delayed first import: Refresh runs it now instead
        self._waiting = delay_s > 0
        self._task = asyncio.get_running_loop().create_task(self._later(delay_s))
        return True

    async def stop(self) -> None:
        """At shutdown: a run in the background stops; what it imported stays."""
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _later(self, delay_s: float) -> None:
        if delay_s:
            await asyncio.sleep(delay_s)
        self._waiting = False
        await self()

    async def __call__(self, **_: object) -> None:
        if self._lock.locked():
            return
        async with self._lock:
            try:
                await self._run()
            finally:
                self._step = None

    async def _run(self) -> None:
        run = await self._import_run()
        cursor: datetime | None = None
        prs = reviews = 0
        try:
            me = await self._github.me()
            today = self._clock.today()
            for first, last in run.windows(today, self._config.backfill_months):
                self._step = f"Importing {first:%B %Y}…"
                found, latest = await self._merged(first, last)
                prs += found
                cursor = max(filter(None, (cursor, latest)), default=None)
                changed, latest = await self._reviewed(first, last, me)
                reviews += changed
                cursor = max(filter(None, (cursor, latest)), default=None)
        except GitHubUnavailable as error:
            message, retry_at = str(error), error.retry_at
            now = self._clock.now()
            await self._save(lambda r: r.failed(message, now, retry_at=retry_at, cursor=cursor))
            return
        except Exception as error:  # a bug or bad data: say so on the page, keep what we have
            log.exception("impact.import_failed")
            message, now = f"The import failed: {type(error).__name__}: {error}", self._clock.now()
            await self._save(lambda r: r.failed(message, now, cursor=cursor))
            return
        await self._save(
            lambda r: r.finished(cursor=cursor, prs=prs, reviews=reviews, at=self._clock.now())
        )

    async def _merged(self, first: date, last: date) -> tuple[int, datetime | None]:
        refs = [
            r
            for r in await self._github.merged_by_me(first, last)
            if r.merged_at is not None and not is_bot(r.author, r.author_is_bot)
        ]
        latest = max((r.merged_at for r in refs if r.merged_at), default=None)
        async with self._uow() as uow:
            known = await uow.deliveries.known(
                [pr_external_id(r.owner, r.repo, r.number) for r in refs]
            )
        added = 0
        for ref in refs:
            if pr_external_id(ref.owner, ref.repo, ref.number) in known:
                continue
            try:
                delivery = measure(await self._github.merged_detail(ref), self._clock.now())
            except NotFound:  # gone or out of reach since the search: skip it
                log.info("impact.pr_skipped", extra={"pr": ref.url})
                continue
            async with self._uow() as uow:
                await uow.deliveries.add(delivery)
                await uow.commit()
            added += 1
        return added, latest

    async def _reviewed(self, first: date, last: date, me: str) -> tuple[int, datetime | None]:
        changed = 0
        latest: datetime | None = None
        for ref in await self._github.reviewed_by_me(first, last):
            if ref.author == me or is_bot(ref.author, ref.author_is_bot):  # M3.5-D11
                continue
            external_id = pr_external_id(ref.owner, ref.repo, ref.number)
            async with self._uow() as uow:
                existing = await uow.reviews.by_external_id(external_id)
            if existing is not None and existing.frozen:
                continue
            try:
                mine = my_reviewing(await self._github.review_detail(ref), me)
            except NotFound:
                continue
            if mine is None:
                continue
            latest = max(filter(None, (latest, mine.first_review_at)), default=None)
            state = "merged" if ref.merged_at else ref.state
            now = self._clock.now()
            async with self._uow() as uow:
                current = await uow.reviews.by_external_id(external_id)
                if current is None:
                    await uow.reviews.add(
                        ReviewDone.record(
                            external_id=external_id,
                            url=ref.url,
                            title=ref.title,
                            repo=f"{ref.owner}/{ref.repo}",
                            author=ref.author,
                            opened_at=ref.created_at,
                            mine=mine,
                            pr_state=state,
                            pr_merged_at=ref.merged_at,
                            at=now,
                        )
                    )
                    changed += 1
                else:
                    current.refresh(mine, state, ref.merged_at, now)
                    changed += bool(current.pending_events)
                    await uow.reviews.save(current)
                await uow.commit()
        return changed, latest

    async def _import_run(self) -> ImportRun:
        async with self._uow() as uow:
            run = await uow.imports.get()
            if run is None:
                run = ImportRun.new()
                await uow.imports.add(run)
                await uow.commit()
        return run

    async def _save(self, change: Callable[[ImportRun], None]) -> None:
        async with self._uow() as uow:
            run = await uow.imports.get()
            assert run is not None  # noqa: S101 - created at the start of the run
            change(run)
            await uow.imports.save(run)
            await uow.commit()


#: The first import waits a little after startup, not to compete with it.
FIRST_IMPORT_DELAY_S = 60.0


class StartImportIfNeverRan:
    """At startup: the first import (the backfill) starts by itself a minute later
    (IMP-FR-01)."""

    def __init__(
        self,
        *,
        uow: UowFactory,
        importer: ImportGitHubHandler,
        delay_s: float = FIRST_IMPORT_DELAY_S,
    ) -> None:
        self._uow = uow
        self._importer = importer
        self._delay_s = delay_s

    async def __call__(self) -> bool:
        async with self._uow() as uow:
            run = await uow.imports.get()
        if run is not None and run.last_success_at is not None:
            return False
        return self._importer.start(delay_s=self._delay_s)
