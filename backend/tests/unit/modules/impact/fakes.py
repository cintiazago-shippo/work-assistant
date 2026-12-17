"""In-memory fakes for Impact's ports."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from types import TracebackType
from typing import Self

from work_assistant.modules.impact.application.ports import (
    GitHubUnavailable,
    PrDetail,
    PrRef,
)
from work_assistant.modules.impact.domain.delivery import Delivery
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

    async def known(self, external_ids: Sequence[str]) -> set[str]:
        return {i for i in external_ids if i in self._s.deliveries}

    async def merged_between(self, start: datetime, end: datetime) -> list[Delivery]:
        found = [d for d in self._s.deliveries.values() if start <= d.merged_at < end]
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
