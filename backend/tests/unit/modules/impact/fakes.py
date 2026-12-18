"""In-memory fakes for Impact's ports."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from types import TracebackType
from typing import Self

from work_assistant.modules.impact.application.ports import (
    AppTask,
    FileDiff,
    GitHubUnavailable,
    JiraUnavailable,
    PrDetail,
    PrDiff,
    PrRef,
    RaterResult,
    RaterUnavailable,
    RatingCounts,
    Ticket,
)
from work_assistant.modules.impact.domain.delivery import Delivery, DeliveryId, DeliverySource
from work_assistant.modules.impact.domain.import_run import ImportRun
from work_assistant.modules.impact.domain.rating import RatingState
from work_assistant.modules.impact.domain.review import ReviewDone
from work_assistant.shared_kernel.domain.errors import NotFound
from work_assistant.shared_kernel.domain.events import DomainEvent


class Store:
    def __init__(self) -> None:
        self.deliveries: dict[str, Delivery] = {}
        self.reviews: dict[str, ReviewDone] = {}
        self.run: ImportRun | None = None
        self.events: list[DomainEvent] = []
        self.presenter: str | None = None
        self.whats_next: dict[tuple[date, date], str] = {}


class Presenting:
    def __init__(self, store: Store) -> None:
        self._s = store

    async def name(self) -> str | None:
        return self._s.presenter

    async def set_name(self, name: str | None) -> None:
        self._s.presenter = name

    async def whats_next(self, first: date, last: date) -> str | None:
        return self._s.whats_next.get((first, last))

    async def set_whats_next(self, first: date, last: date, text: str | None) -> None:
        if text is None:
            self._s.whats_next.pop((first, last), None)
        else:
            self._s.whats_next[(first, last)] = text


@dataclass
class FakeNames:
    suggestion: str | None = "Cintia Oliveira Zago"

    async def suggest(self) -> str | None:
        return self.suggestion


class Deliveries:
    def __init__(self, store: Store) -> None:
        self._s = store

    async def add(self, item: Delivery) -> None:
        assert item.external_id not in self._s.deliveries
        self._s.deliveries[item.external_id] = item
        self._s.events += item.pull_events()

    async def save(self, item: Delivery) -> None:
        if item.pending_events:
            item.version += 1
        self._s.events += item.pull_events()

    async def get(self, item_id: DeliveryId) -> Delivery | None:
        return next((d for d in self._s.deliveries.values() if d.id == item_id), None)

    async def by_rating_run(self, run_id: str) -> Delivery | None:
        return next((d for d in self._s.deliveries.values() if d.rating.run_id == run_id), None)

    async def waiting_for_rating(self, limit: int) -> list[Delivery]:
        found = [d for d in self._s.deliveries.values() if d.rating.waits_for_the_job]
        return sorted(found, key=lambda d: d.merged_at, reverse=True)[:limit]

    async def being_rated(self) -> list[str]:
        return [d.rating.run_id for d in self._s.deliveries.values() if d.rating.run_id]

    async def rating_counts(self) -> RatingCounts:
        states = [d.rating.state for d in self._s.deliveries.values()]
        return RatingCounts(
            waiting=sum(1 for d in self._s.deliveries.values() if d.rating.waits_for_the_job),
            rating=states.count(RatingState.RATING),
            rated=states.count(RatingState.RATED),
            failed=states.count(RatingState.FAILED),
        )

    async def auto_rating_cost_since(self, start: datetime) -> float:
        return sum(
            d.rating.cost_usd
            for d in self._s.deliveries.values()
            if d.rating.run_auto
            and d.rating.run_id is None
            and d.rating.run_at is not None
            and d.rating.run_at >= start
        )

    async def known(self, external_ids: Sequence[str]) -> set[str]:
        return {i for i in external_ids if i in self._s.deliveries}

    async def by_external_ids(self, external_ids: Sequence[str]) -> dict[str, Delivery]:
        return {i: self._s.deliveries[i] for i in external_ids if i in self._s.deliveries}

    async def unlinked_prs(self, limit: int) -> list[Delivery]:
        found = [
            d
            for d in self._s.deliveries.values()
            if d.source is DeliverySource.GITHUB_PR and d.jira_keys is None
        ]
        return sorted(found, key=lambda d: d.merged_at)[:limit]

    async def prs_for_keys(self, keys: Sequence[str]) -> list[Delivery]:
        return [d for d in self._s.deliveries.values() if set(d.jira_keys or ()) & set(keys)]

    async def merged_between(self, start: datetime, end: datetime) -> list[Delivery]:
        return self._between(DeliverySource.GITHUB_PR, start, end)

    async def resolved_between(self, start: datetime, end: datetime) -> list[Delivery]:
        return self._between(DeliverySource.JIRA_ISSUE, start, end)

    def _between(self, source: DeliverySource, start: datetime, end: datetime) -> list[Delivery]:
        found = [
            d
            for d in self._s.deliveries.values()
            if d.source is source and start <= d.merged_at < end
        ]
        return sorted(found, key=lambda d: d.merged_at, reverse=True)


class Reviews:
    def __init__(self, store: Store) -> None:
        self._s = store

    async def by_external_id(self, external_id: str) -> ReviewDone | None:
        return self._s.reviews.get(external_id)

    async def add(self, item: ReviewDone) -> None:
        self._s.reviews[item.external_id] = item
        self._s.events += item.pull_events()

    async def save(self, item: ReviewDone) -> None:
        self._s.events += item.pull_events()

    async def reviewed_between(self, start: datetime, end: datetime) -> list[ReviewDone]:
        found = [r for r in self._s.reviews.values() if start <= r.mine.first_review_at < end]
        return sorted(found, key=lambda r: r.mine.first_review_at, reverse=True)


class Runs:
    def __init__(self, store: Store) -> None:
        self._s = store

    async def get(self) -> ImportRun | None:
        return self._s.run

    async def add(self, item: ImportRun) -> None:
        self._s.run = item

    async def save(self, item: ImportRun) -> None:
        self._s.events += item.pull_events()


class Uow:
    def __init__(self, store: Store) -> None:
        self.deliveries = Deliveries(store)
        self.reviews = Reviews(store)
        self.imports = Runs(store)
        self.presenting = Presenting(store)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, t: type[BaseException] | None, e: BaseException | None, tb: TracebackType | None
    ) -> None:
        return None

    async def commit(self) -> None:
        return None

    async def rollback(self) -> None:
        return None


@dataclass
class FakeGitHub:
    me_login: str = "cintia"
    merged: list[PrRef] = field(default_factory=list)
    reviewed: list[PrRef] = field(default_factory=list)
    details: dict[int, PrDetail] = field(default_factory=dict)
    searches: list[tuple[str, date, date]] = field(default_factory=list)
    detail_calls: list[int] = field(default_factory=list)
    #: Raise on the Nth search (1-based).
    fail_on_search: int | None = None
    error: GitHubUnavailable = field(default_factory=lambda: GitHubUnavailable("rate limit"))

    async def me(self) -> str:
        return self.me_login

    def _search(self, kind: str, first: date, last: date) -> None:
        self.searches.append((kind, first, last))
        if self.fail_on_search == len(self.searches):
            raise self.error

    async def merged_by_me(self, first: date, last: date) -> list[PrRef]:
        self._search("merged", first, last)
        return [r for r in self.merged if r.merged_at and first <= r.merged_at.date() <= last]

    async def reviewed_by_me(self, first: date, last: date) -> list[PrRef]:
        self._search("reviewed", first, last)
        return [r for r in self.reviewed if first <= r.updated_at.date() <= last]

    async def merged_detail(self, ref: PrRef) -> PrDetail:
        self.detail_calls.append(ref.number)
        if ref.number not in self.details:
            raise NotFound(f"no PR {ref.number}")
        return replace(self.details[ref.number], ref=ref)

    async def review_detail(self, ref: PrRef) -> PrDetail:
        return await self.merged_detail(ref)

    #: Branch and body of PRs imported earlier (S3.5.2), by number.
    texts: dict[int, tuple[str, str]] = field(default_factory=dict)
    text_calls: list[int] = field(default_factory=list)

    async def pr_text(self, owner: str, repo: str, number: int) -> tuple[str, str]:
        self.text_calls.append(number)
        return self.texts.get(number, ("", ""))

    #: What the rater reads of a PR (S3.5.3), by number; missing → NotFound.
    diffs: dict[int, PrDiff] = field(default_factory=dict)
    diff_error: GitHubUnavailable | None = None

    async def pr_diff(self, owner: str, repo: str, number: int) -> PrDiff:
        if self.diff_error:
            raise self.diff_error
        if number not in self.diffs:
            raise NotFound(f"no PR {number}")
        return self.diffs[number]


def diff(body: str = "", *files: tuple[str, int, int, str | None]) -> PrDiff:
    return PrDiff(body=body, files=[FileDiff(*f) for f in files])


@dataclass
class FakeRater:
    """``RaterRuns``: runs start "running"; ``finish`` sets how they ended."""

    started: list[dict[str, str]] = field(default_factory=list)
    results: dict[str, RaterResult] = field(default_factory=dict)
    cancelled: list[str] = field(default_factory=list)
    unavailable: str | None = None

    async def start(self, *, delivery_id: str, title: str, instructions: str) -> str:
        if self.unavailable:
            raise RaterUnavailable(self.unavailable)
        run_id = f"run-{len(self.started) + 1}"
        self.started.append(
            {"id": run_id, "delivery_id": delivery_id, "title": title, "instructions": instructions}
        )
        self.results[run_id] = RaterResult("running", None, 0.0, None)
        return run_id

    def finish(
        self,
        run_id: str,
        status: str = "succeeded",
        *,
        output: Mapping[str, object] | None = None,
        cost: float = 0.04,
        reason: str | None = None,
    ) -> None:
        self.results[run_id] = RaterResult(status, output, cost, reason)

    async def result(self, run_id: str) -> RaterResult:
        if run_id not in self.results:
            raise NotFound(f"no run {run_id}")
        return self.results[run_id]

    async def cancel(self, run_id: str) -> None:
        self.cancelled.append(run_id)


@dataclass
class FakeJira:
    #: role ("assignee" | "copilot") → tickets
    mine: dict[str, list[Ticket]] = field(default_factory=dict)
    others: list[Ticket] = field(default_factory=list)
    unavailable: bool = False
    lookups: list[str] = field(default_factory=list)

    def _check(self) -> None:
        if self.unavailable:
            raise JiraUnavailable("connect Atlassian in Settings → Integrations")

    def _all(self) -> list[Ticket]:
        return [t for ts in self.mine.values() for t in ts] + self.others

    async def done_by_me(self, first: date, last: date, *, as_copilot: bool) -> list[Ticket]:
        self._check()
        found = self.mine.get("copilot" if as_copilot else "assignee", [])
        return [t for t in found if t.resolved_at and first <= t.resolved_at.date() <= last]

    async def existing(self, keys: Sequence[str]) -> list[Ticket]:
        self._check()
        return [t for t in self._all() if t.key in keys]

    async def issue(self, key: str) -> Ticket | None:
        self._check()
        self.lookups.append(key)
        return next((t for t in self._all() if t.key == key), None)


@dataclass
class FakeApp:
    tasks: list[AppTask] = field(default_factory=list)

    async def tasks_done(self, start: datetime, end: datetime) -> list[AppTask]:
        return [t for t in self.tasks if start <= t.done_at < end]
