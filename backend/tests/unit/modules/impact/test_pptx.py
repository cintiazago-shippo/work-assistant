"""The deck as a PowerPoint file (F8 IMP-FR-21, IMP-FR-14, IMP-FR-22; M3.5-D7, D28 to D30;
S3.5.6): written, then read back with python-pptx."""

import io
from datetime import date
from typing import Any

from pptx import Presentation
from pptx.util import Emu

from tests.unit.modules.impact.test_deck import NOV, World
from tests.unit.modules.impact.test_page import rated, tk
from tests.unit.modules.impact.test_rating import pr
from work_assistant.modules.impact.application.presenting import ExportDeckHandler
from work_assistant.modules.impact.application.report import Period
from work_assistant.modules.impact.domain.rating import ComplexityLevel
from work_assistant.modules.impact.infrastructure.pptx_writer import PptxDeckWriter

H, VH, M = ComplexityLevel.HIGH, ComplexityLevel.VERY_HIGH, ComplexityLevel.MEDIUM
OCT = Period(date(2026, 10, 1), date(2026, 10, 31))


def texts(slide: Any) -> str:
    return "\n".join(s.text_frame.text for s in slide.shapes if s.has_text_frame)


def links(slide: Any) -> set[str]:
    found = set()
    for shape in slide.shapes:
        if not shape.has_text_frame:
            continue
        for para in shape.text_frame.paragraphs:
            for run in para.runs:
                if run.hyperlink.address:
                    found.add(run.hyperlink.address)
    return found


async def exported(world: World, period: Period = NOV) -> tuple[str, Any]:
    handler = ExportDeckHandler(deck=world.deck, writer=PptxDeckWriter())
    file = await handler(period, previous=OCT)
    return file.name, Presentation(io.BytesIO(file.content))


async def test_imp_fr_21_the_same_slides_as_present_mode() -> None:
    world = World()
    epic = rated(tk("CET-60", 28, kind="Epic"), H)
    child = rated(tk("CET-102", 24, epic="CET-60", epic_title="Rate caching"), VH)
    alone = rated(pr(2, day=12), M)
    secret = rated(pr(3, day=13), VH)
    world.add(epic, child, rated(pr(1, day=20, jira_keys=("CET-102",)), H), alone, secret)
    world.curate(child, pinned=True, note="Cut p95 latency")
    world.curate(secret, hidden=True)
    await world.set_next(NOV, "Roll out webhooks v2")
    deck = await world.deck(NOV, previous=OCT)

    name, prs = await exported(world)

    assert name == "Impact November 2026.pptx"
    assert (prs.slide_width, prs.slide_height) == (Emu(1280 * 9525), Emu(720 * 9525))  # 16:9
    assert prs.core_properties.title == "Impact · November 2026"
    assert prs.core_properties.author == "Cintia Oliveira Zago"
    slides = list(prs.slides)
    assert len(slides) == len(deck.slides)
    for index, slide in enumerate(slides):  # footer and counter on every slide (IMP-FR-22)
        text = texts(slide)
        assert "Cintia Oliveira Zago · AI-assisted rating, reviewed by me" in text
        assert f"{index + 1} / {len(slides)}" in text
    title, _summary, complexity, highlights, *_rest, closing = slides
    assert "November 2026" in texts(title)

    # a native, editable chart: PRs and tickets by level
    [chart_frame] = [s for s in complexity.shapes if s.has_chart]
    chart = chart_frame.chart
    assert list(chart.plots[0].categories) == ["Pull requests merged", "Jira tickets done"]
    series = {s.name: list(s.values) for s in chart.plots[0].series}
    assert series["Very high"] == [1.0, 1.0]  # the hidden PR still counts (M3.5-D23)
    assert series["High"] == [1.0, 1.0]
    assert "\n15\n" in texts(complexity)  # weighted delivery: 3 + 5 + 2 + 5 (hidden counts)

    # highlights: my note, working links, the details in the notes (M3.5-D29)
    assert "Cut p95 latency" in texts(highlights)
    assert "https://shippo.atlassian.net/browse/CET-102" in links(highlights)
    notes = highlights.notes_slide.notes_text_frame.text
    assert "Very high · CET-102 · Ticket CET-102" in notes
    assert "Why: why" in notes
    assert "https://shippo.atlassian.net/browse/CET-102" in notes
    assert "AI-assisted rating, reviewed by me." in notes

    # hidden: nowhere in the file (IMP-FR-14)
    everything = "\n".join(
        texts(s) + s.notes_slide.notes_text_frame.text + " ".join(links(s)) for s in slides
    )
    assert "goshippo/rating#3" not in everything
    assert "rating/pull/3" not in everything

    epic_slide = next(s for s in slides if "CET-60" in texts(s) and "Epic done" in texts(s))
    assert "https://shippo.atlassian.net/browse/CET-60" in links(epic_slide)
    assert "Roll out webhooks v2" in texts(closing)


async def test_an_empty_period_exports_three_slides() -> None:
    name, prs = await exported(World(), Period(date(2026, 11, 1), date(2026, 11, 20)))
    assert name == "Impact Nov 1 - Nov 20 2026.pptx"
    assert len(prs.slides) == 3
    assert not any(s.has_chart for slide in prs.slides for s in slide.shapes)
