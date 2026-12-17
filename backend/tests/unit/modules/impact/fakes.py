"""In-memory fakes for Impact's ports."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from types import TracebackType
from typing import Self

from work_assistant.modules.impact.application.ports import (
    AppTask,
    GitHubUnavailable,
    JiraUnavailable,
    PrDetail,
    PrRef,
    Ticket,
)
from work_assistant.modules.impact.domain.delivery import Delivery, DeliverySource
from work_assistant.modules.impact.domain.import_run import ImportRun
from work_assistant.modules.impact.domain.review import ReviewDone
from work_assistant.shared_kernel.domain.errors import NotFound
from work_assistant.shared_kernel.domain.events import DomainEvent


class Store:
    def __init__(self) -> None:
        self.deliveries: dict[str, Delivery] = {}
        self.reviews: dict[str, ReviewDone] = {}
        self.run: ImportRun | None = None
        self.events: list[DomainEvent] = []


class Deliveries:
    def __init__(self, store: Store) -> None:
        self._s = store

    async def add(self, item: Delivery) -> None:
        assert item.external_id not in self._s.deliveries
        self._s.deliveries[item.external_id] = item
        self._s.events += item.pull_events()

    async def save(self, item: Delivery) -> None:
        self._s.events += item.pull_events()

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
