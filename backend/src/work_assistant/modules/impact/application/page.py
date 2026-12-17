"""The Impact page in one read (F8 IMP-FR-02, IMP-FR-12 to IMP-FR-18, IMP-NFR-02, S3.5.4).

A **delivery** in the report is a Done ticket with the PRs linked to it, at the ticket's level,
or a merged PR linked to no imported ticket (M3.5-D20). Weighted delivery counts each delivery
once; unrated ones count 0 and are named. Hidden deliveries stay in every number (M3.5-D23).
"""

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from statistics import median

from work_assistant.modules.impact.application.ports import AppTask
from work_assistant.modules.impact.application.report import (
    TASK_MARGIN,
    Period,
    RatingView,
    TaskRef,
    UowFactory,
    _Reader,
    _task_for,
)
from work_assistant.modules.impact.domain.curation import Curation
from work_assistant.modules.impact.domain.delivery import Delivery, DeliveryId
from work_assistant.modules.impact.domain.rating import ComplexityLevel
from work_assistant.modules.impact.domain.review import ReviewDone
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, NotFound

LEVELS = tuple(ComplexityLevel)


@dataclass(frozen=True)
class PrRow:
    """A PR inside a ticket delivery, with its own level (S3.5.3)."""

    id: str
    external_id: str
    title: str
    url: str
    repo: str
    additions: int
    deletions: int
    merged_at: datetime
    version: int
    rating: RatingView


@dataclass(frozen=True)
class ReportDelivery:
    id: str
    #: ticket | pr
    kind: str
    #: The ticket's key or the PR's ``owner/repo#n``.
    ref: str
    title: str
    url: str
    done_at: datetime
    issue_type: str | None
    points: float | None
    #: epic | project | repo, and its key (``CET-60``, ``CET``, ``goshippo/rating``)
    group_kind: str
    group_key: str
    is_epic: bool
    task: TaskRef | None
    rating: RatingView
    pinned: bool
    hidden: bool
    note: str | None
    version: int
    additions: int = 0
    deletions: int = 0
    files: int = 0
    test_files: int = 0
    repos: list[str] = field(default_factory=list)
    stacked: bool = False
    cycle_time_s: int | None = None
    review_rounds: int = 0
    review_comments: int = 0
    reviewers: list[str] = field(default_factory=list)
    prs: list[PrRow] = field(default_factory=list)

    @property
    def weight(self) -> int:
        return ComplexityLevel(self.rating.level).weight if self.rating.level else 0


@dataclass(frozen=True)
class LevelCounts:
    low: int = 0
    medium: int = 0
    high: int = 0
    very_high: int = 0
    unrated: int = 0

    @staticmethod
    def of(levels: Sequence[str | None]) -> "LevelCounts":
        c = Counter(levels)
        return LevelCounts(c["low"], c["medium"], c["high"], c["very_high"], c[None])


@dataclass(frozen=True)
class Complexity:
    prs: LevelCounts
    tickets: LevelCounts
    weighted: int
    deliveries: int
    unrated: int
    previous_weighted: int | None
    previous_deliveries: int | None


@dataclass(frozen=True)
class EpicGroup:
    #: epic | project | repo
    kind: str
    key: str
    title: str
    url: str | None
    #: The Done Epic I delivered, shown as the group's header (M3.5-D22).
    header_id: str | None
    tickets: int
    prs: int
    repos: list[str]
    weighted: int
    #: The table's rows (the header Epic isn't one), newest first.
    delivery_ids: list[str]


@dataclass(frozen=True)
class Reviewee:
    author: str
    prs: int
    comments: int


@dataclass(frozen=True)
class ReviewsSummary:
    prs: int
    comments: int
    median_first_response_s: int | None
    by_author: list[Reviewee]


@dataclass(frozen=True)
class ReportPage:
    first: datetime
    deliveries: list[ReportDelivery]
    complexity: Complexity
    epics: list[EpicGroup]
    reviews: ReviewsSummary


class ReportHandler(_Reader):
    """``GET /impact/report``: one call for the page (IMP-NFR-02)."""

    async def __call__(
        self, period: Period, *, compare: bool = True, previous: Period | None = None
    ) -> ReportPage:
        merged, standalone, tickets, linked = await self._items(period)
        tasks = await self._tasks(period, margin=TASK_MARGIN)
        deliveries = build_deliveries(standalone, tickets, linked, tasks)
        before: list[ReportDelivery] | None = None
        if compare:
            _, p_alone, p_tickets, p_linked = await self._items(previous or period.previous())
            before = build_deliveries(p_alone, p_tickets, p_linked, [])
        return ReportPage(
            first=self._range(period)[0],
            deliveries=deliveries,
            complexity=complexity(merged, tickets, deliveries, before),
            epics=epic_groups(deliveries, tickets),
            reviews=reviews_summary(await self._reviews(period)),
        )

    async def _items(
        self, period: Period
    ) -> tuple[list[Delivery], list[Delivery], list[Delivery], list[Delivery]]:
        """PRs merged in the period, those of them linked to no imported ticket, tickets
        resolved in the period, and the PRs linked to those tickets (wherever merged)."""
        start, end = self._range(period)
        async with self._uow() as uow:
            prs = await uow.deliveries.merged_between(start, end)
            tickets = await uow.deliveries.resolved_between(start, end)
            linked = await uow.deliveries.prs_for_keys([t.external_id for t in tickets])
            keys = sorted({k for p in prs for k in (p.jira_keys or ())})
            known = set(await uow.deliveries.known(keys))
        standalone = [p for p in prs if not (set(p.jira_keys or ()) & known)]
        return prs, standalone, tickets, linked


# ------------------------------------------------------------------------ pure parts


def build_deliveries(
    standalone: Sequence[Delivery],
    tickets: Sequence[Delivery],
    linked: Sequence[Delivery],
    tasks: Sequence[AppTask],
) -> list[ReportDelivery]:
    """Ticket deliveries (with their PRs) and standalone PRs, newest first."""
    found = [
        _ticket(t, [p for p in linked if t.external_id in (p.jira_keys or ())], tasks)
        for t in tickets
    ]
    found += [_standalone(p, tasks) for p in standalone]
    return sorted(found, key=lambda d: (d.done_at, d.id), reverse=True)


def _pr_row(p: Delivery) -> PrRow:
    return PrRow(
        id=str(p.id),
        external_id=p.external_id,
        title=p.title,
        url=p.url,
        repo=p.repo,
        additions=p.size.additions,
        deletions=p.size.deletions,
        merged_at=p.merged_at,
        version=p.version,
        rating=RatingView.of(p.rating),
    )


def _curation(c: Curation) -> dict[str, object]:
    return {"pinned": c.pinned, "hidden": c.hidden, "note": c.note}


def _ticket(t: Delivery, prs: Sequence[Delivery], tasks: Sequence[AppTask]) -> ReportDelivery:
    info = t.ticket
    assert info is not None  # noqa: S101 - tickets have their info
    prs = sorted(prs, key=lambda p: p.merged_at)
    starts = [p.first_commit_at or p.opened_at for p in prs]
    task = _task_for(list(tasks), key=t.external_id) or next(
        (r for p in prs if (r := _task_for(list(tasks), pr=p.external_id))), None
    )
    if info.is_epic:
        group_kind, group_key = "epic", t.external_id
    elif info.epic_key:
        group_kind, group_key = "epic", info.epic_key
    else:
        group_kind, group_key = "project", info.project
    return ReportDelivery(
        id=str(t.id),
        kind="ticket",
        ref=t.external_id,
        title=t.title,
        url=t.url,
        done_at=t.resolved_at,
        issue_type=info.issue_type,
        points=info.points,
        group_kind=group_kind,
        group_key=group_key,
        is_epic=info.is_epic,
        task=task,
        rating=RatingView.of(t.rating),
        version=t.version,
        **_curation(t.curation),  # type: ignore[arg-type]
        additions=sum(p.size.additions for p in prs),
        deletions=sum(p.size.deletions for p in prs),
        files=sum(p.size.files for p in prs),
        test_files=sum(p.size.test_files for p in prs),
        repos=sorted({p.repo for p in prs}),
        stacked=any(p.stacked for p in prs),
        cycle_time_s=int((max(p.merged_at for p in prs) - min(starts)).total_seconds())
        if prs
        else None,
        review_rounds=max((p.flow.review_rounds for p in prs), default=0),
        review_comments=sum(p.flow.review_comments for p in prs),
        reviewers=sorted({r for p in prs for r in p.flow.reviewers}),
        prs=[_pr_row(p) for p in prs],
    )


def _standalone(p: Delivery, tasks: Sequence[AppTask]) -> ReportDelivery:
    return ReportDelivery(
        id=str(p.id),
        kind="pr",
        ref=p.external_id,
        title=p.title,
        url=p.url,
        done_at=p.merged_at,
        issue_type=None,
        points=None,
        group_kind="repo",
        group_key=p.repo,
        is_epic=False,
        task=_task_for(list(tasks), pr=p.external_id),
        rating=RatingView.of(p.rating),
        version=p.version,
        **_curation(p.curation),  # type: ignore[arg-type]
        additions=p.size.additions,
        deletions=p.size.deletions,
        files=p.size.files,
        test_files=p.size.test_files,
        repos=[p.repo],
        stacked=p.stacked,
        cycle_time_s=p.flow.cycle_time_s,
        review_rounds=p.flow.review_rounds,
        review_comments=p.flow.review_comments,
        reviewers=list(p.flow.reviewers),
        prs=[_pr_row(p)],
    )


def complexity(
    merged: Sequence[Delivery],
    tickets: Sequence[Delivery],
    deliveries: Sequence[ReportDelivery],
    before: Sequence[ReportDelivery] | None,
) -> Complexity:
    """The bars count each PR merged and each ticket done in the period at its own level
    (IMP-FR-13); weighted delivery counts each delivery once (M3.5-D20)."""

    def level(d: Delivery) -> str | None:
        return d.rating.level.value if d.rating.level else None

    return Complexity(
        prs=LevelCounts.of([level(p) for p in merged]),
        tickets=LevelCounts.of([level(t) for t in tickets]),
        weighted=sum(d.weight for d in deliveries),
        deliveries=len(deliveries),
        unrated=sum(1 for d in deliveries if d.rating.level is None),
        previous_weighted=sum(d.weight for d in before) if before is not None else None,
        previous_deliveries=len(before) if before is not None else None,
    )


def epic_groups(
    deliveries: Sequence[ReportDelivery], tickets: Sequence[Delivery]
) -> list[EpicGroup]:
    """One group per epic (a Done Epic I delivered is its header, M3.5-D22), per project for
    tickets without an epic, per repo for PRs without a ticket (M3.5-D5); heaviest first."""
    titles: dict[str, str] = {}
    urls: dict[str, str] = {}
    for t in tickets:
        info = t.ticket
        if info and info.is_epic:
            titles[t.external_id], urls[t.external_id] = t.title, t.url
        elif info and info.epic_key:
            titles.setdefault(info.epic_key, info.epic_title or info.epic_key)
            urls.setdefault(info.epic_key, _browse(t.url, t.external_id, info.epic_key))
    members: dict[tuple[str, str], list[ReportDelivery]] = defaultdict(list)
    for d in deliveries:
        members[(d.group_kind, d.group_key)].append(d)
    groups: list[EpicGroup] = []
    for (kind, key), items in members.items():
        header = next((d for d in items if d.is_epic and d.ref == key), None)
        rows = [d for d in items if d is not header]
        title = {
            "epic": f"{key} {titles.get(key, '')}".strip(),
            "project": f"{key} · no epic",
            "repo": f"No ticket · {key}",
        }[kind]
        groups.append(
            EpicGroup(
                kind=kind,
                key=key,
                title=title,
                url=urls.get(key) if kind == "epic" else None,
                header_id=header.id if header else None,
                tickets=sum(1 for d in items if d.kind == "ticket"),
                prs=len({p.external_id for d in items for p in d.prs}),
                repos=sorted({r for d in items for r in d.repos}),
                weighted=sum(d.weight for d in items),
                delivery_ids=[d.id for d in rows],
            )
        )
    order = {"epic": 0, "project": 1, "repo": 2}
    return sorted(groups, key=lambda g: (order[g.kind], -g.weighted, g.key))


def _browse(url: str, key: str, other: str) -> str:
    """The same site's link for another key."""
    return url.replace(f"/browse/{key}", f"/browse/{other}") if f"/browse/{key}" in url else url


def reviews_summary(reviews: Sequence[ReviewDone]) -> ReviewsSummary:
    by: dict[str, list[ReviewDone]] = defaultdict(list)
    for r in reviews:
        by[r.author].append(r)
    responses = [r.first_response_s for r in reviews]
    return ReviewsSummary(
        prs=len(reviews),
        comments=sum(r.mine.comments for r in reviews),
        median_first_response_s=int(median(responses)) if responses else None,
        by_author=sorted(
            (Reviewee(a, len(rs), sum(r.mine.comments for r in rs)) for a, rs in by.items()),
            key=lambda x: (-x.prs, -x.comments, x.author),
        ),
    )


@dataclass(frozen=True, slots=True)
class Curate:
    item_id: str
    pinned: bool | None = None
    hidden: bool | None = None
    note: str | None = None
    expected_version: int | None = None


class CurateHandler:
    """Pin, hide or note a delivery (IMP-FR-14): the ticket of a ticket delivery, or the PR."""

    def __init__(self, *, uow: UowFactory, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def __call__(self, cmd: Curate) -> Delivery:
        async with self._uow() as uow:
            item = await uow.deliveries.get(DeliveryId.parse(cmd.item_id))
            if item is None:
                raise NotFound(f"delivery {cmd.item_id} not found")
            if cmd.expected_version is not None and item.version != cmd.expected_version:
                raise ConcurrencyConflict("the delivery changed since it was read")
            item.curate(pinned=cmd.pinned, hidden=cmd.hidden, note=cmd.note, at=self._clock.now())
            await uow.deliveries.save(item)
            await uow.commit()
            return item
