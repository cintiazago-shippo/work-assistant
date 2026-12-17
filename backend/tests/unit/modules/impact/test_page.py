"""The Impact page in one read and my curation (F8 IMP-FR-02, IMP-FR-13 to IMP-FR-17;
M3.5-D20 to D23; S3.5.4)."""

from datetime import UTC, date, datetime, timedelta

import pytest

from tests.unit.modules.impact.fakes import FakeApp, Store, Uow
from tests.unit.modules.impact.test_rating import NOW, pr
from work_assistant.modules.impact.application.page import (
    Curate,
    CurateHandler,
    ReportHandler,
    build_deliveries,
    epic_groups,
    reviews_summary,
)
from work_assistant.modules.impact.application.ports import AppTask
from work_assistant.modules.impact.application.report import Period
from work_assistant.modules.impact.domain.curation import MAX_NOTE, DeliveryCurated
from work_assistant.modules.impact.domain.delivery import Delivery, TicketInfo, TicketRole
from work_assistant.modules.impact.domain.metrics import Flow, Size
from work_assistant.modules.impact.domain.rating import ComplexityLevel
from work_assistant.modules.impact.domain.review import MyReviewing, ReviewDone
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, InvalidValue
from work_assistant.shared_kernel.testing import FixedClock

NOV = Period(date(2026, 11, 1), date(2026, 11, 30))


def tk(
    key: str,
    day: int = 20,
    *,
    kind: str = "Story",
    epic: str | None = None,
    epic_title: str | None = None,
    project: str | None = None,
) -> Delivery:
    item = Delivery.import_ticket(
        key=key,
        url=f"https://shippo.atlassian.net/browse/{key}",
        title=f"Ticket {key}",
        opened_at=datetime(2026, 10, 1, tzinfo=UTC),
        resolved_at=datetime(2026, 11, day, 12, tzinfo=UTC),
        assignee="Cintia",
        ticket=TicketInfo(
            kind,
            "High",
            None,
            project or key.split("-", maxsplit=1)[0],
            epic,
            epic_title,
            TicketRole.ASSIGNEE,
        ),
        at=NOW,
    )
    item.pull_events()
    return item


def rated(item: Delivery, level: ComplexityLevel, mine: ComplexityLevel | None = None) -> Delivery:
    item.start_rating(f"r-{item.external_id}", auto=False, at=NOW)
    item.rated(f"r-{item.external_id}", level, "why", model="Sonnet", cost_usd=0.03, at=NOW)
    if mine:
        item.set_my_level(mine, NOW)
    item.pull_events()
    return item


def test_m3_5_d20_a_ticket_with_its_prs_is_one_delivery_at_the_tickets_level() -> None:
    ticket = rated(tk("CET-77", 25), ComplexityLevel.HIGH)
    a = rated(
        pr(1, day=10, jira_keys=("CET-77",), first_commit_at=datetime(2026, 11, 7, tzinfo=UTC)),
        ComplexityLevel.LOW,
    )
    b = rated(
        pr(2, day=14, jira_keys=("CET-77",), size=Size(10, 5, 2, 1), flow=Flow(60, 3, 4, ("ana",))),
        ComplexityLevel.MEDIUM,
    )
    alone = pr(3, day=22, repo="goshippo/docs", external_id="goshippo/docs#3")
    tasks = [AppTask("t1", "Zone rates", NOW, "CET-77", ())]

    [delivered, alone_d] = build_deliveries([alone], [ticket], [b, a], tasks)  # newest first

    assert (alone_d.kind, alone_d.ref, alone_d.group_kind, alone_d.group_key) == (
        "pr",
        "goshippo/docs#3",
        "repo",
        "goshippo/docs",
    )
    assert alone_d.rating.level is None
    assert alone_d.weight == 0
    assert (delivered.kind, delivered.ref, delivered.rating.level, delivered.weight) == (
        "ticket",
        "CET-77",
        "high",
        3,
    )
    assert [p.external_id for p in delivered.prs] == ["goshippo/rating#1", "goshippo/rating#2"]
    assert [p.rating.level for p in delivered.prs] == ["low", "medium"]
    assert (delivered.additions, delivered.deletions, delivered.files, delivered.test_files) == (
        130,
        35,
        8,
        3,
    )
    assert delivered.repos == ["goshippo/rating"]
    # first commit of the earliest PR → last merge
    assert delivered.cycle_time_s == int(
        (datetime(2026, 11, 14, 12, tzinfo=UTC) - datetime(2026, 11, 7, tzinfo=UTC)).total_seconds()
    )
    assert (delivered.review_rounds, delivered.review_comments) == (3, 6)
    assert delivered.reviewers == ["ana", "bob"]
    assert delivered.task is not None
    assert delivered.task.title == "Zone rates"


def test_a_ticket_without_prs_has_no_size() -> None:
    [d] = build_deliveries([], [tk("CET-5")], [], [])
    assert (d.additions, d.cycle_time_s, d.prs) == (0, None, [])


def test_m3_5_d22_d5_groups_epic_header_project_and_repo() -> None:
    epic = rated(tk("CET-60", 28, kind="Epic"), ComplexityLevel.HIGH)
    child = rated(
        tk("CET-102", 24, epic="CET-60", epic_title="Rate caching"), ComplexityLevel.VERY_HIGH
    )
    orphan_child = rated(
        tk("CET-90", 20, epic="CET-71", epic_title="Webhooks v2"), ComplexityLevel.LOW
    )
    no_epic = tk("ATP-5", 18)
    alone = rated(pr(7, day=12), ComplexityLevel.MEDIUM)
    tickets = [epic, child, orphan_child, no_epic]
    deliveries = build_deliveries([alone], tickets, [], [])

    groups = epic_groups(deliveries, tickets)

    assert [(g.kind, g.key, g.title) for g in groups] == [
        ("epic", "CET-60", "CET-60 Ticket CET-60"),
        ("epic", "CET-71", "CET-71 Webhooks v2"),
        ("project", "ATP", "ATP · no epic"),
        ("repo", "goshippo/rating", "No ticket · goshippo/rating"),
    ]
    caching = groups[0]
    assert caching.header_id == str(epic.id)  # the Epic heads its group, counted once
    assert caching.delivery_ids == [str(child.id)]
    assert (caching.tickets, caching.weighted) == (2, 3 + 5)
    assert caching.url == "https://shippo.atlassian.net/browse/CET-60"
    webhooks = groups[1]
    assert webhooks.header_id is None
    assert webhooks.url == "https://shippo.atlassian.net/browse/CET-71"
    assert (groups[2].weighted, groups[3].prs) == (0, 1)


def review(author: str, comments: int, response_h: float) -> ReviewDone:
    opened = datetime(2026, 11, 10, tzinfo=UTC)
    first = opened + timedelta(hours=response_h)
    return ReviewDone.record(
        external_id=f"goshippo/api#{author}{comments}",
        url="https://github.com/goshippo/api/pull/1",
        title="t",
        repo="goshippo/api",
        author=author,
        opened_at=opened,
        pr_state="merged",
        pr_merged_at=first,
        mine=MyReviewing(("COMMENTED",), comments, first),
        at=NOW,
    )


def test_imp_fr_17_reviews_by_author() -> None:
    summary = reviews_summary(
        [review("ana", 3, 2), review("ana", 5, 6), review("bob", 9, 1), review("cid", 1, 30)]
    )
    assert (summary.prs, summary.comments, summary.median_first_response_s) == (4, 18, 4 * 3600)
    assert [(r.author, r.prs, r.comments) for r in summary.by_author] == [
        ("ana", 2, 8),
        ("bob", 1, 9),
        ("cid", 1, 1),
    ]


class World:
    def __init__(self) -> None:
        self.store = Store()
        self.clock = FixedClock(NOW)
        self.uow = lambda: Uow(self.store)
        self.report = ReportHandler(uow=self.uow, clock=self.clock, app=FakeApp())  # type: ignore[arg-type]
        self.curate = CurateHandler(uow=self.uow, clock=self.clock)  # type: ignore[arg-type]

    def add(self, *items: Delivery) -> None:
        for item in items:
            self.store.deliveries[item.external_id] = item


async def test_imp_fr_13_m3_5_d20_weighted_delivery_counts_each_delivery_once() -> None:
    w = World()
    ticket = rated(tk("CET-77", 25), ComplexityLevel.HIGH)
    on_ticket = rated(pr(1, day=10, jira_keys=("CET-77",)), ComplexityLevel.MEDIUM)
    on_other = rated(pr(4, day=11, jira_keys=("CET-1",)), ComplexityLevel.LOW)  # CET-1 not imported
    unrated = pr(2, day=12)
    october = rated(
        pr(
            3,
            day=1,
            merged_at=datetime(2026, 10, 9, tzinfo=UTC),
            opened_at=datetime(2026, 10, 1, tzinfo=UTC),
        ),
        ComplexityLevel.VERY_HIGH,
    )
    w.add(ticket, on_ticket, on_other, unrated, october)

    page = await w.report(NOV)

    assert [d.ref for d in page.deliveries] == ["CET-77", "goshippo/rating#2", "goshippo/rating#4"]
    c = page.complexity
    assert (c.prs.medium, c.prs.low, c.prs.unrated) == (1, 1, 1)  # every PR merged, own level
    assert c.tickets.high == 1
    assert (c.weighted, c.deliveries, c.unrated) == (3 + 1, 3, 1)  # the ticket once, not its PR
    assert (c.previous_weighted, c.previous_deliveries) == (5, 1)
    assert [g.kind for g in page.epics] == ["project", "repo"]

    page = await w.report(NOV, compare=False)
    assert page.complexity.previous_weighted is None


async def test_imp_fr_14_m3_5_d23_curation_and_hidden_stays_in_the_numbers() -> None:
    w = World()
    item = rated(pr(1, day=10), ComplexityLevel.HIGH)
    w.add(item)

    saved = await w.curate(Curate(str(item.id), pinned=True, note="  Cut p95\\n latency  "))
    assert (saved.curation.pinned, saved.curation.hidden, saved.curation.note) == (
        True,
        False,
        "Cut p95\\n latency",
    )
    assert isinstance(w.store.events[-1], DeliveryCurated)
    await w.curate(Curate(str(item.id), hidden=True, expected_version=saved.version))
    page = await w.report(NOV)
    [d] = page.deliveries
    assert (d.pinned, d.hidden, page.complexity.weighted) == (True, True, 3)

    await w.curate(Curate(str(item.id), note=""))
    assert item.curation.note is None
    with pytest.raises(InvalidValue):
        await w.curate(Curate(str(item.id), note="x" * (MAX_NOTE + 1)))
    with pytest.raises(ConcurrencyConflict):
        await w.curate(Curate(str(item.id), pinned=False, expected_version=0))
    events = len(w.store.events)
    await w.curate(Curate(str(item.id), pinned=True))  # no change, no event
    assert len(w.store.events) == events
