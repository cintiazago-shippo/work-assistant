"""The complexity rating (F8 IMP-FR-04, IMP-FR-05, IMP-NFR-03, M3.5-D6, D16 to D19, S3.5.3).

- ``RateBatchHandler`` (job ``impact.rate``, after each import, and after each automatic run
  ends): rates items never rated, newest first, up to 3 runs at a time, until the day's
  automatic spend reaches the cap (``WA_IMPACT_RATING_DAILY_USD``). Each item once.
- ``RateHandler``: *Rate* / *Re-rate* one item now (the daily agent budget applies, the cap
  doesn't). Re-rate keeps my level (M3.5-D19).
- ``RatingRunHandler``: a run's end (or pause) → the item's rating, failure or postponement.
- ``SetMyLevelHandler``: my own level, or back to the AI's.
"""

import asyncio
import contextlib
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

from work_assistant.modules.impact.application.ports import (
    GitHubReader,
    GitHubUnavailable,
    ImpactUnitOfWork,
    JiraReader,
    JiraUnavailable,
    RaterResult,
    RaterRuns,
    RaterUnavailable,
    RatingCounts,
)
from work_assistant.modules.impact.domain.delivery import Delivery, DeliveryId, DeliverySource
from work_assistant.modules.impact.domain.rating import ComplexityLevel
from work_assistant.modules.impact.domain.rating_input import (
    ChangedFile,
    pr_input,
    ticket_input,
)
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import (
    ConcurrencyConflict,
    InvariantViolation,
    NotFound,
)

log = logging.getLogger(__name__)

type UowFactory = Callable[[], ImpactUnitOfWork]

#: The ``complexity-rater`` profile's model, as shown with each rating (a test keeps the two
#: in step).
RATER_MODEL = "Sonnet"
#: Automatic runs going at once (S3.5.3 plan).
AUTO_PARALLEL = 3
#: The job's schedule, as a fallback to "after each import / run" (S3.5.3 plan).
RATE_CRON = "*/30 * * * *"
#: Run statuses that mean "not the item's fault: try again later".
_LATER = {"paused", "interrupted"}
_BUDGET = "daily agent budget"
_FIND_TRIES = 4
_FIND_WAIT_S = 0.5


@dataclass(frozen=True, slots=True)
class RatingConfig:
    #: What automatic ratings may spend a day (M3.5-D17).
    daily_cap_usd: float = 5.0


class RatingUnavailable(InvariantViolation):
    """What the rater needs can't be read now (GitHub or Jira not connected…)."""


class _Rating:
    def __init__(
        self,
        *,
        uow: UowFactory,
        clock: Clock,
        github: GitHubReader,
        jira: JiraReader,
        runs: RaterRuns,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._github = github
        self._jira = jira
        self._runs = runs

    async def _start(self, item_id: DeliveryId, *, auto: bool) -> Delivery:
        """Builds the input, starts the run and marks the item. Raises ``NotFound``,
        ``InvariantViolation`` (being rated) or ``RatingUnavailable``."""
        async with self._uow() as uow:
            item = await uow.deliveries.get(item_id)
            if item is None:
                raise NotFound(f"delivery {item_id} not found")
            if item.rating.run_id is not None:
                raise InvariantViolation("it is being rated already")
            prs = (
                await uow.deliveries.prs_for_keys([item.external_id])
                if item.source is DeliverySource.JIRA_ISSUE
                else []
            )
        try:
            instructions = await self._instructions(item, prs)
        except NotFound as error:  # the PR or ticket is gone: a failure (Rate tries again)
            await self._unavailable(item_id, f"couldn't read it: {error}")
            raise RatingUnavailable(f"couldn't read it: {error}") from None
        except (GitHubUnavailable, JiraUnavailable) as error:
            raise RatingUnavailable(str(error)) from None
        try:
            run_id = await self._runs.start(
                delivery_id=str(item_id),
                title=f"Rate {item.external_id}: {item.title}"[:200],
                instructions=instructions,
            )
        except RaterUnavailable as error:
            raise RatingUnavailable(str(error)) from None
        try:
            async with self._uow() as uow:
                item = await uow.deliveries.get(item_id)
                if item is None:
                    raise NotFound(f"delivery {item_id} not found")
                item.start_rating(run_id, auto=auto, at=self._clock.now())
                await uow.deliveries.save(item)
                await uow.commit()
        except Exception:
            with contextlib.suppress(Exception):
                await self._runs.cancel(run_id)
            raise
        return item

    async def _instructions(self, item: Delivery, prs: list[Delivery]) -> str:
        if item.source is DeliverySource.GITHUB_PR:
            owner, repo, number = _pr_ref(item.external_id)
            diff = await self._github.pr_diff(owner, repo, number)
            files = [ChangedFile(f.path, f.additions, f.deletions, f.patch) for f in diff.files]
            data = pr_input(item, diff.body, files)
        else:
            ticket = await self._jira.issue(item.external_id)
            if ticket is None:
                raise NotFound(f"{item.external_id} is not in Jira any more")
            data = ticket_input(item, ticket.description, prs)
        return json.dumps(data, ensure_ascii=False, indent=1)

    async def _unavailable(self, item_id: DeliveryId, error: str) -> None:
        async with self._uow() as uow:
            item = await uow.deliveries.get(item_id)
            if item is None or item.rating.run_id is not None:
                return
            item.rating_unavailable(error, self._clock.now())
            await uow.deliveries.save(item)
            await uow.commit()


def _pr_ref(external_id: str) -> tuple[str, str, int]:
    """``owner/repo#123`` → its parts."""
    path, _, number = external_id.partition("#")
    owner, _, repo = path.partition("/")
    if not (owner and repo and number.isdigit()):
        raise NotFound(f"{external_id!r} is not owner/repo#number")
    return owner, repo, int(number)


class RateHandler(_Rating):
    """*Rate* / *Re-rate* (IMP-FR-05)."""

    async def __call__(self, item_id: str) -> Delivery:
        item = await self._start(DeliveryId.parse(item_id), auto=False)
        return item


class RateBatchHandler(_Rating):
    """The ``impact.rate`` job. Call it to rate now; ``start()`` runs it in the background
    (a second start while one runs is ignored)."""

    def __init__(self, *, config: RatingConfig, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._config = config
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        #: The day the agents' daily budget ran out: no automatic runs until the next day.
        self._budget_out_on: date | None = None

    @property
    def daily_cap_usd(self) -> float:
        return self._config.daily_cap_usd

    def budget_ran_out(self) -> None:
        self._budget_out_on = self._clock.today()

    def start(self) -> bool:
        if self._task is not None and not self._task.done():
            return False
        self._task = asyncio.get_running_loop().create_task(self._background())
        return True

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _background(self) -> None:
        try:
            await self()
        except Exception:
            log.exception("impact.rate_batch_failed")

    async def spent_today(self) -> float:
        async with self._uow() as uow:
            return await uow.deliveries.auto_rating_cost_since(self._day_start())

    async def __call__(self, **_: object) -> None:  # the job passes its schedule's timestamp
        async with self._lock:
            if self._budget_out_on == self._clock.today():
                return
            if await self.spent_today() >= self._config.daily_cap_usd:
                return
            async with self._uow() as uow:
                going = (await uow.deliveries.rating_counts()).rating
                waiting = await uow.deliveries.waiting_for_rating(max(0, AUTO_PARALLEL - going))
            for item in waiting:
                try:
                    await self._start(item.id, auto=True)
                except RatingUnavailable as error:
                    if not str(error).startswith("couldn't read it"):
                        log.info("impact.rate_batch_waits", extra={"reason": str(error)})
                        return  # GitHub / Jira / agents unavailable: next time
                except InvariantViolation:
                    continue  # started by Rate meanwhile

    def _day_start(self) -> datetime:
        return datetime.combine(self._clock.today(), time.min, tzinfo=self._clock.user_timezone())


class RatingRunHandler:
    """A ``complexity-rater`` run ended or paused → the item's rating. Idempotent: only the
    item's current run counts."""

    def __init__(
        self, *, uow: UowFactory, clock: Clock, runs: RaterRuns, batch: RateBatchHandler
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._runs = runs
        self._batch = batch

    async def __call__(self, run_id: str) -> None:
        result = await self._runs.result(run_id)
        if result.status in ("queued", "running", "waiting_approval"):
            return
        for attempt in range(_FIND_TRIES):
            async with self._uow() as uow:
                item = await uow.deliveries.by_rating_run(run_id)
                if item is not None:
                    break
            if attempt + 1 < _FIND_TRIES:  # a quick run can end before its start is saved
                await asyncio.sleep(_FIND_WAIT_S)
        else:
            return
        async with self._uow() as uow:
            item = await uow.deliveries.by_rating_run(run_id)
            if item is None:
                return
            auto = item.rating.run_auto
            self._settle(item, run_id, result)
            await uow.deliveries.save(item)
            await uow.commit()
        if result.status == "paused":
            with contextlib.suppress(Exception):  # don't leave it waiting in the Agents page
                await self._runs.cancel(run_id)
        if auto:
            self._batch.start()  # keep 3 going until the backlog or the cap is done

    async def settle_all(self) -> None:
        """At start-up: ratings whose run ended while the app was closed."""
        async with self._uow() as uow:
            run_ids = await uow.deliveries.being_rated()
        for run_id in run_ids:
            try:
                await self(run_id)
            except NotFound:  # the run is gone
                async with self._uow() as uow:
                    item = await uow.deliveries.by_rating_run(run_id)
                    if item is not None:
                        item.rating_postponed(run_id, self._clock.now())
                        await uow.deliveries.save(item)
                        await uow.commit()

    def _settle(self, item: Delivery, run_id: str, result: RaterResult) -> None:
        now = self._clock.now()
        reason = result.reason or ""
        if result.status == "succeeded":
            level, why = _answer(result.output)
            if level is None:
                item.rating_failed(
                    run_id, "the rater gave no level", cost_usd=result.cost_usd, at=now
                )
            else:
                item.rated(run_id, level, why, model=RATER_MODEL, cost_usd=result.cost_usd, at=now)
        elif result.status in _LATER or _BUDGET in reason:
            if _BUDGET in reason:
                self._batch.budget_ran_out()
            item.rating_postponed(run_id, now)
        else:
            item.rating_failed(
                run_id, reason or f"the run {result.status}", cost_usd=result.cost_usd, at=now
            )


def _answer(output: object) -> tuple[ComplexityLevel | None, str]:
    if not isinstance(output, dict):
        return None, ""
    try:
        level = ComplexityLevel(str(output.get("level", "")))
    except ValueError:
        return None, ""
    reason = output.get("reason")
    return level, reason if isinstance(reason, str) else ""


@dataclass(frozen=True, slots=True)
class SetMyLevel:
    item_id: str
    level: ComplexityLevel | None
    expected_version: int | None = None


class SetMyLevelHandler:
    """My level (IMP-FR-05), or None to go back to the AI's."""

    def __init__(self, *, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def __call__(self, cmd: SetMyLevel) -> Delivery:
        async with self._uow() as uow:
            item = await uow.deliveries.get(DeliveryId.parse(cmd.item_id))
            if item is None:
                raise NotFound(f"delivery {cmd.item_id} not found")
            if cmd.expected_version is not None and item.version != cmd.expected_version:
                raise ConcurrencyConflict("the delivery changed since it was read")
            item.set_my_level(cmd.level, self._clock.now())
            await uow.deliveries.save(item)
            await uow.commit()
            return item


@dataclass(frozen=True, slots=True)
class RatingStatus:
    counts: RatingCounts
    spent_today_usd: float
    daily_cap_usd: float
