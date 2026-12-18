"""Present mode's slides, name and "What's next" (F8 IMP-FR-20, IMP-FR-22; M3.5-D24 to D27;
S3.5.5)."""

from datetime import date

import pytest

from tests.unit.modules.impact.fakes import FakeApp, FakeNames, Store, Uow
from tests.unit.modules.impact.test_page import rated, tk
from tests.unit.modules.impact.test_rating import NOW, pr
from work_assistant.modules.impact.application.deck import (
    EPIC_SLIDES,
    FOOTER,
    PER_EPIC,
    duration,
    period_label,
)
from work_assistant.modules.impact.application.page import ReportHandler
from work_assistant.modules.impact.application.presenting import (
    DeckHandler,
    GetSettingsHandler,
    GetWhatsNextHandler,
    SetSettingsHandler,
    SetWhatsNextHandler,
)
from work_assistant.modules.impact.application.report import Period, SummaryHandler
from work_assistant.modules.impact.domain.delivery import Delivery
from work_assistant.modules.impact.domain.rating import ComplexityLevel
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.testing import FixedClock

NOV = Period(date(2026, 11, 1), date(2026, 11, 30))
L, M, H, VH = (
    ComplexityLevel.LOW,
    ComplexityLevel.MEDIUM,
    ComplexityLevel.HIGH,
    ComplexityLevel.VERY_HIGH,
)


class World:
    def __init__(self) -> None:
        self.store = Store()
        self.clock = FixedClock(NOW)
        self.names = FakeNames()
        self.uow = lambda: Uow(self.store)
        readers = {"uow": self.uow, "clock": self.clock, "app": FakeApp()}
        self.get_settings = GetSettingsHandler(uow=self.uow, names=self.names)  # type: ignore[arg-type]
        self.set_settings = SetSettingsHandler(uow=self.uow, names=self.names)  # type: ignore[arg-type]
        self.get_next = GetWhatsNextHandler(uow=self.uow)  # type: ignore[arg-type]
        self.set_next = SetWhatsNextHandler(uow=self.uow)  # type: ignore[arg-type]
        self.deck = DeckHandler(
            uow=self.uow,  # type: ignore[arg-type]
            summary=SummaryHandler(**readers),  # type: ignore[arg-type]
            report=ReportHandler(**readers),  # type: ignore[arg-type]
            settings=self.get_settings,
        )

    def add(self, *items: Delivery) -> None:
        for item in items:
            self.store.deliveries[item.external_id] = item

    def curate(self, item: Delivery, **kwargs: object) -> Delivery:
        item.curate(at=NOW, **kwargs)  # type: ignore[arg-type]
        item.pull_events()
        return item


@pytest.fixture
def world() -> World:
    return World()


def test_period_labels_and_durations() -> None:
    assert period_label(date(2026, 11, 1), date(2026, 11, 30)) == "November 2026"
    assert period_label(date(2026, 11, 1), date(2026, 11, 20)) == "Nov 1 \u2013 Nov 20, 2026"
    assert [duration(s) for s in (90, 7 * 3600, 2.1 * 86400)] == ["2m", "7h", "2.1 days"]


async def test_imp_fr_20_the_slides_in_order_with_the_footer(world: World) -> None:
    epic = rated(tk("CET-60", 28, kind="Epic"), H)
    child = rated(tk("CET-102", 24, epic="CET-60", epic_title="Rate caching"), VH)
    on_child = rated(pr(1, day=20, jira_keys=("CET-102",)), H)
    alone = rated(pr(2, day=12), M)
    world.add(epic, child, on_child, alone)
    world.curate(child, pinned=True, note="Cut p95 latency")
    await world.set_next(NOV, "  Roll out webhooks v2  ")

    deck = await world.deck(NOV, previous=Period(date(2026, 10, 1), date(2026, 10, 31)))

    assert deck.title == "Impact · November 2026"
    assert deck.footer == f"Cintia Oliveira Zago · {FOOTER}"
    assert [s.kind for s in deck.slides] == [
        "title",
        "summary",
        "complexity",
        "highlights",
        "epic",
        "epic",
        "closing",
    ]
    title, summary, complexity, highlights, caching, repo, closing = deck.slides
    assert (title.heading, title.name) == ("November 2026", "Cintia Oliveira Zago")
    assert title.subheading == "Nov 1 \u2013 Nov 30, 2026 · compared with October 2026"
    assert [t.label for t in summary.tiles][:3] == [
        "PRs merged",
        "Jira tickets done",
        "PRs reviewed",
    ]
    assert summary.tiles[0].value == "2"
    assert summary.tiles[0].change is not None
    assert summary.tiles[0].change.text == "▲ from 0"
    assert (complexity.weighted, complexity.deliveries) == (3 + 5 + 2, 3)
    assert [c.ref for c in highlights.cards] == ["CET-102"]  # pinned (M3.5-D24)
    assert highlights.cards[0].note == "Cut p95 latency"
    assert [i.ref for i in highlights.items] == ["CET-60", "goshippo/rating#2"]
    assert caching.heading == "CET-60 Ticket CET-60"
    assert caching.level == "high"  # the Epic heads its group (M3.5-D22)
    assert caching.subheading is not None
    assert caching.subheading.startswith("Epic done Nov 28 · 2 tickets · 1 PR")
    assert [i.ref for i in caching.items] == ["CET-102"]
    assert repo.heading == "No ticket · goshippo/rating"
    assert closing.whats_next == "Roll out webhooks v2"
    assert (closing.deliveries, closing.weighted) == (3, 10)


async def test_m3_5_d24_nothing_pinned_the_top_two_are_cards(world: World) -> None:
    world.add(
        *(rated(pr(n, day=n), lv) for n, lv in ((1, L), (2, VH), (3, M), (4, H), (5, L), (6, M)))
    )

    [highlights] = [s for s in (await world.deck(NOV)).slides if s.kind == "highlights"]

    assert [c.ref for c in highlights.cards] == ["goshippo/rating#2", "goshippo/rating#4"]
    assert [i.ref for i in highlights.items] == [
        "goshippo/rating#6",
        "goshippo/rating#3",
        "goshippo/rating#5",
    ]
    assert highlights.subheading == "The hardest work delivered in November 2026."


async def test_imp_fr_14_hidden_deliveries_are_on_no_slide(world: World) -> None:
    secret = world.curate(rated(pr(1, day=3), VH), hidden=True, pinned=True)
    shown = rated(pr(2, day=4), L)
    world.add(secret, shown)

    deck = await world.deck(NOV)

    refs = {i.ref for s in deck.slides for i in (*s.cards, *s.items)}
    assert refs == {"goshippo/rating#2"}
    [complexity] = [s for s in deck.slides if s.kind == "complexity"]
    assert complexity.weighted == 5 + 1  # the numbers keep it (M3.5-D23)


async def test_m3_5_d25_five_heaviest_groups_then_other_work(world: World) -> None:
    repos = [f"goshippo/r{n}" for n in range(7)]
    world.add(
        *(
            rated(pr(n, day=n + 1, repo=repo, external_id=f"{repo}#{n}"), H if n < 3 else L)
            for n, repo in enumerate(repos)
        )
    )
    many = [
        rated(pr(100 + n, day=20, repo="goshippo/big", external_id=f"goshippo/big#{n}"), L)
        for n in range(PER_EPIC + 2)
    ]
    world.add(*many)

    slides = (await world.deck(NOV)).slides
    epics = [s for s in slides if s.kind == "epic"]
    [other] = [s for s in slides if s.kind == "other"]

    assert len(epics) == EPIC_SLIDES
    assert epics[0].heading == "No ticket · goshippo/big"  # weighted 10
    assert (len(epics[0].items), epics[0].more) == (PER_EPIC, 2)
    # heaviest first, ties by title: big (10), r0 to r2 (3 each), r3 (1); then r4 to r6
    assert [s.heading for s in epics][1:] == [f"No ticket · goshippo/r{n}" for n in range(4)]
    assert [g.title for g in other.groups] == [f"No ticket · goshippo/r{n}" for n in (4, 5, 6)]


async def test_an_empty_period_has_title_summary_and_closing(world: World) -> None:
    deck = await world.deck(NOV, compare=False)
    assert [s.kind for s in deck.slides] == ["title", "summary", "closing"]
    assert deck.slides[0].subheading == "Nov 1 \u2013 Nov 30, 2026"
    assert deck.slides[1].tiles[0].change is None


async def test_m3_5_d27_my_name_wins_over_the_suggestion(world: World) -> None:
    settings = await world.get_settings()
    assert (settings.name, settings.suggestion, settings.shown) == (
        None,
        "Cintia Oliveira Zago",
        "Cintia Oliveira Zago",
    )
    saved = await world.set_settings("  Cintia   Zago ")
    assert (saved.name, saved.shown) == ("Cintia Zago", "Cintia Zago")
    assert (await world.deck(NOV)).footer == f"Cintia Zago · {FOOTER}"
    with pytest.raises(InvalidValue):
        await world.set_settings("x" * 81)
    await world.set_settings("")
    world.names.suggestion = None
    assert (await world.deck(NOV)).footer == FOOTER


async def test_m3_5_d26_whats_next_is_saved_per_period(world: World) -> None:
    dec = Period(date(2026, 12, 1), date(2026, 12, 31))
    assert await world.set_next(NOV, "Line one\n\nLine two  ") == "Line one\n\nLine two"
    assert await world.get_next(NOV) == "Line one\n\nLine two"
    assert await world.get_next(dec) is None
    await world.set_next(NOV, "   ")
    assert await world.get_next(NOV) is None
    with pytest.raises(InvalidValue):
        await world.set_next(NOV, "x" * 1001)
