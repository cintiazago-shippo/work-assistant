"""``DeckWriter`` with python-pptx (F8 IMP-FR-21, M3.5-D7, D28, D29, S3.5.6).

Writes the same ``Deck`` present mode draws, at the same 1280 by 720 layout (1 px = 9,525 EMU,
a 13.33 by 7.5 in slide): white slides, the app's indigo levels, the system font. The
complexity bars are a native, editable chart; links are hyperlinks; each slide's speaker notes
hold the details that didn't fit. Made on this machine; nothing is uploaded.
"""

import io
from collections.abc import Sequence
from typing import Any

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.slide import Slide as PptxSlide
from pptx.util import Emu, Pt

from work_assistant.modules.impact.application.deck import (
    FOOTER,
    Deck,
    Slide,
    SlideItem,
    level_label,
)
from work_assistant.modules.impact.application.page import LevelCounts

W, H = 1280, 720
FONT = "Inter"  # falls back to the system font where it isn't installed
INK = RGBColor(0x18, 0x18, 0x1B)
MUTED = RGBColor(0x52, 0x52, 0x5B)
SOFT = RGBColor(0x71, 0x71, 0x7A)
LINE = RGBColor(0xE4, 0xE4, 0xE7)
INDIGO = RGBColor(0x4F, 0x46, 0xE5)
INDIGO_DARK = RGBColor(0x1E, 0x1B, 0x4B)
NOTE_BG = RGBColor(0xFE, 0xFC, 0xE8)
GREEN = RGBColor(0x15, 0x80, 0x3D)
RED = RGBColor(0xBE, 0x12, 0x3C)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
#: level → (fill, text), as in the app
LEVELS: dict[str | None, tuple[RGBColor, RGBColor]] = {
    "low": (RGBColor(0xE0, 0xE7, 0xFF), RGBColor(0x37, 0x30, 0xA3)),
    "medium": (RGBColor(0xA5, 0xB4, 0xFC), RGBColor(0x1E, 0x1B, 0x4B)),
    "high": (RGBColor(0x63, 0x66, 0xF1), WHITE),
    "very_high": (RGBColor(0x31, 0x2E, 0x81), WHITE),
    None: (RGBColor(0xF4, 0xF4, 0xF5), SOFT),
}
NOT_RATED = RGBColor(0xD4, 0xD4, 0xD8)


def px(n: float) -> Emu:
    return Emu(round(n * 9525))


class PptxDeckWriter:
    """Implements ``DeckWriter``."""

    def write(self, deck: Deck) -> bytes:
        prs = Presentation()
        prs.slide_width, prs.slide_height = px(W), px(H)
        blank = prs.slide_layouts[6]
        count = len(deck.slides)
        for index, slide in enumerate(deck.slides):
            page = prs.slides.add_slide(blank)
            if slide.kind != "title":
                _top_bar(page, deck, index, count)
            _BODY.get(slide.kind, _heading_only)(page, slide)
            _footer(page, deck, index, count)
            page.notes_slide.notes_text_frame.text = notes(deck, slide)
        props = prs.core_properties
        props.title = deck.title
        props.author = deck.footer.removesuffix(f" · {FOOTER}") if " · " in deck.footer else ""
        props.subject = FOOTER
        out = io.BytesIO()
        prs.save(out)
        return out.getvalue()


# ------------------------------------------------------------------------ drawing helpers


def _text(  # noqa: PLR0917 - geometry reads best positionally
    page: PptxSlide,
    x: float,
    y: float,
    w: float,
    h: float,
    text: str = "",
    *,
    size: float = 16,
    color: RGBColor = INK,
    bold: bool = False,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    link: str | None = None,
    anchor: MSO_ANCHOR = MSO_ANCHOR.TOP,
) -> Any:  # python-pptx has no type hints for its shapes
    box = page.shapes.add_textbox(px(x), px(y), px(w), px(h))
    frame = box.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = anchor
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    para = frame.paragraphs[0]
    para.alignment = align
    if text:
        _run(para, text, size=size, color=color, bold=bold, link=link)
    return frame


def _run(
    para: Any,
    text: str,
    *,
    size: float,
    color: RGBColor = INK,
    bold: bool = False,
    link: str | None = None,
) -> None:
    run = para.add_run()
    run.text = text
    font = run.font
    font.name = FONT
    font.size = Pt(size * 0.75)
    font.bold = bold
    font.color.rgb = color
    if link:
        run.hyperlink.address = link


def _para(frame: Any, *, space: float = 0, align: PP_ALIGN = PP_ALIGN.LEFT) -> Any:
    para = frame.add_paragraph()
    para.alignment = align
    para.space_before = Pt(space * 0.75)
    return para


def _rect(
    page: PptxSlide,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    fill: RGBColor | None = WHITE,
    line: RGBColor | None = LINE,
    radius: float = 0.06,
) -> Any:
    shape = page.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, px(x), px(y), px(w), px(h))
    shape.adjustments[0] = radius
    if fill is None:
        shape.fill.background()
    else:
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line
        shape.line.width = Pt(0.75)
    shape.shadow.inherit = False
    # LibreOffice and Keynote also draw the theme effect the shape's style points to
    for ref in shape._element.xpath("./p:style/a:effectRef"):
        ref.set("idx", "0")
    shape.text_frame.text = ""
    return shape


def _chip(page: PptxSlide, x: float, y: float, level: str | None, *, w: float = 96) -> None:
    fill, ink = LEVELS.get(level, LEVELS[None])
    shape = _rect(page, x, y, w, 24, fill=fill, line=None, radius=0.25)
    frame = shape.text_frame
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    para = frame.paragraphs[0]
    para.alignment = PP_ALIGN.CENTER
    _run(para, level_label(level), size=13, color=ink, bold=True)


def _top_bar(page: PptxSlide, deck: Deck, index: int, count: int) -> None:
    _text(page, 64, 48, 900, 24, deck.title, size=14, color=INDIGO, bold=True)
    _text(
        page,
        1016,
        48,
        200,
        24,
        f"{index + 1} / {count}",
        size=14,
        color=MUTED,
        align=PP_ALIGN.RIGHT,
    )


def _footer(page: PptxSlide, deck: Deck, index: int, count: int) -> None:
    _text(page, 64, 684, 900, 20, deck.footer, size=13, color=SOFT)
    if index == 0:  # the title slide has no top bar: its counter sits in the footer
        _text(
            page,
            1016,
            684,
            200,
            20,
            f"{index + 1} / {count}",
            size=13,
            color=SOFT,
            align=PP_ALIGN.RIGHT,
        )


def _h1(page: PptxSlide, slide: Slide, *, y: float = 92, w: float = 1152) -> float:
    _text(page, 64, y, w, 56, slide.heading, size=40, bold=True)
    if slide.subheading:
        _text(page, 64, y + 58, 1152, 28, slide.subheading, size=18, color=MUTED)
        return y + 104
    return y + 72


# --------------------------------------------------------------------------- the slides


def _title(page: PptxSlide, slide: Slide) -> None:
    _text(page, 64, 260, 1152, 24, "IMPACT", size=16, color=INDIGO, bold=True)
    _text(page, 64, 292, 1152, 84, slide.heading, size=64, bold=True)
    if slide.subheading:
        _text(page, 64, 384, 1152, 32, slide.subheading, size=22, color=MUTED)
    if slide.name:
        _text(page, 64, 452, 1152, 32, slide.name, size=22)


def _tiles(page: PptxSlide, slide: Slide, *, columns: int, y: float) -> float:
    gap = 16
    w = (1152 - gap * (columns - 1)) / columns
    rows = 0
    for i, tile in enumerate(slide.tiles):
        col, row = i % columns, i // columns
        rows = row + 1
        x, top = 64 + col * (w + gap), y + row * 136
        _rect(page, x, top, w, 120)
        frame = _text(page, x + 20, top + 14, w - 40, 96, tile.label, size=16, color=MUTED)
        _run(_para(frame, space=4), tile.value, size=34, bold=True)
        if tile.change:
            color = SOFT if tile.change.tone == "flat" else GREEN if tile.change.good else RED
            _run(_para(frame, space=2), tile.change.text, size=15, color=color)
    return y + rows * 136


def _summary(page: PptxSlide, slide: Slide) -> None:
    _tiles(page, slide, columns=4, y=_h1(page, slide) + 8)


def _reviews(page: PptxSlide, slide: Slide) -> None:
    y = _tiles(page, slide, columns=3, y=_h1(page, slide) + 8) + 12
    for author in slide.authors:
        line = f"{author.prs} PR{'' if author.prs == 1 else 's'} · {author.comments} comments"
        _text(page, 64, y, 480, 30, author.author, size=20)
        _text(page, 544, y, 240, 30, line, size=20, color=MUTED, align=PP_ALIGN.RIGHT)
        y += 40


def _complexity(page: PptxSlide, slide: Slide) -> None:
    y = _h1_plain(page, slide)
    prs, tickets = slide.prs or LevelCounts(), slide.tickets or LevelCounts()
    data = CategoryChartData()
    data.categories = ["Pull requests merged", "Jira tickets done"]
    series: list[tuple[str, str | None]] = [
        ("Low", "low"),
        ("Medium", "medium"),
        ("High", "high"),
        ("Very high", "very_high"),
    ]
    if prs.unrated or tickets.unrated:
        series.append(("Not rated", None))
    for name, key in series:
        attr = key or "unrated"
        data.add_series(name, (getattr(prs, attr), getattr(tickets, attr)))
    data_any: Any = data  # python-pptx types add_chart's data and result wrongly
    frame: Any = page.shapes.add_chart(
        XL_CHART_TYPE.BAR_STACKED, px(64), px(y), px(760), px(380), data_any
    )
    chart = frame.chart
    chart.has_legend = True
    chart.legend.position = XL_LEGEND_POSITION.BOTTOM
    chart.legend.include_in_layout = False
    chart.legend.font.size = Pt(12)
    chart.font.name = FONT
    chart.font.size = Pt(12)
    plot = chart.plots[0]
    plot.gap_width = 60
    plot.overlap = 100
    plot.has_data_labels = True
    plot.data_labels.font.size = Pt(12)
    plot.data_labels.font.bold = True
    chart.category_axis.reverse_order = True
    chart.value_axis.visible = False
    chart.value_axis.has_major_gridlines = False
    for (_, key), s in zip(series, plot.series, strict=True):
        fill, ink = LEVELS[key] if key else (NOT_RATED, MUTED)
        s.format.fill.solid()
        s.format.fill.fore_color.rgb = fill
        s.data_labels.font.color.rgb = ink
    # weighted delivery
    box_x = 856
    _rect(
        page, box_x, y, 360, 300, fill=RGBColor(0xF5, 0xF7, 0xFF), line=RGBColor(0xC7, 0xD2, 0xFE)
    )
    frame_w = _text(
        page,
        box_x + 24,
        y + 22,
        312,
        260,
        "WEIGHTED DELIVERY",
        size=14,
        color=INDIGO_DARK,
        bold=True,
    )
    _run(_para(frame_w, space=6), str(slide.weighted or 0), size=72, color=INDIGO_DARK, bold=True)
    if slide.weighted_change:
        c = slide.weighted_change
        _run(
            _para(frame_w),
            c.text,
            size=20,
            color=SOFT if c.tone == "flat" else GREEN if c.good else RED,
            bold=True,
        )
    if slide.subheading:
        _run(_para(frame_w, space=8), slide.subheading, size=16, color=MUTED)


def _h1_plain(page: PptxSlide, slide: Slide) -> float:
    """The heading alone (the complexity slide shows its subheading in the weighted box)."""
    _text(page, 64, 92, 1152, 56, slide.heading, size=40, bold=True)
    return 176


def _card(  # noqa: PLR0917 - geometry reads best positionally
    page: PptxSlide, item: SlideItem, x: float, y: float, w: float, h: float
) -> None:
    _rect(page, x, y, w, h)
    _chip(page, x + 22, y + 20, item.level)
    _text(
        page,
        x + 130,
        y + 22,
        w - 150,
        22,
        f"{item.ref.replace('#', ' #')} ↗",
        size=14,
        color=INDIGO,
        link=item.url,
    )
    top = y + 56
    _text(page, x + 22, top, w - 44, 60, item.title, size=24, bold=True, link=item.url)
    top += 34 if len(item.title) <= 40 else 64
    if item.note:
        lines = max(1, -(-len(item.note) // 62))  # about 62 characters a line at 18 pt
        _rect(page, x + 22, top, w - 44, 20 + lines * 26, fill=NOTE_BG, line=None, radius=0.12)
        _text(page, x + 34, top + 9, w - 68, lines * 26, item.note, size=18)
        top += 28 + lines * 26
    frame = _text(
        page,
        x + 22,
        top,
        w - 44,
        max(20, y + h - top - 16),
        item.reason or "",
        size=15,
        color=MUTED,
    )
    _run(_para(frame, space=6), item.signals, size=14, color=SOFT)


def _highlights(page: PptxSlide, slide: Slide) -> None:
    y = _h1(page, slide)
    cards = slide.cards[:4]
    rows = (len(cards) + 1) // 2
    h = 236 if rows == 1 else 196
    for i, card in enumerate(cards):
        col, row = i % 2, i // 2
        _card(page, card, 64 + col * 586, y + row * (h + 16), 566, h)
    if slide.items:
        top = y + rows * (h + 16) + 6
        frame = _text(page, 64, top, 1152, 120)
        for n, item in enumerate(slide.items):
            para = frame.paragraphs[0] if n == 0 else _para(frame, space=6)
            _run(para, f"{level_label(item.level)}  ", size=14, color=INDIGO, bold=True)
            _run(para, item.title, size=16, link=item.url)
            if item.note:
                _run(para, f": {item.note}", size=16, color=MUTED)


def _epic(page: PptxSlide, slide: Slide) -> None:
    _text(page, 64, 92, 1152, 56, slide.heading, size=40, bold=True)
    # pptx cannot measure text, so the group's chip leads the line under the heading
    left = 64
    if slide.level:
        _chip(page, 64, 154, slide.level)
        left = 174
    frame = _text(page, left, 150, 1216 - left, 28, slide.subheading or "", size=18, color=MUTED)
    if slide.url:
        _run(frame.paragraphs[0], " · ", size=18, color=MUTED)
        _run(frame.paragraphs[0], "Epic in Jira ↗", size=18, color=INDIGO, link=slide.url)
    y = 200
    for item in slide.items:
        _chip(page, 64, y + 2, item.level)
        title = item.title if "#" in item.ref else f"{item.ref} {item.title}"
        row = _text(page, 178, y, 1038, 56, f"{title} ↗", size=20, bold=True, link=item.url)
        if item.note:
            _run(_para(row, space=2), item.note, size=16, color=MUTED)
        y += 66 if item.note else 44
    if slide.more:
        _text(page, 178, y, 600, 24, f"and {slide.more} more", size=16, color=SOFT)


def _other(page: PptxSlide, slide: Slide) -> None:
    y = _h1(page, slide) + 4
    for group in slide.groups:
        _text(page, 64, y, 640, 30, group.title, size=20)
        _text(page, 704, y, 512, 30, group.counts, size=20, color=MUTED, align=PP_ALIGN.RIGHT)
        y += 42


def _closing(page: PptxSlide, slide: Slide) -> None:
    y = _h1(page, slide) + 4
    numbers = [
        (str(slide.deliveries or 0), "deliveries", INK),
        (str(slide.weighted or 0), "weighted delivery", INDIGO_DARK),
    ]
    numbers += [(t.value, t.label, INK) for t in slide.tiles]
    for i, (value, label, color) in enumerate(numbers):
        frame = _text(page, 64 + i * 280, y, 260, 110, value, size=52, color=color, bold=True)
        _run(_para(frame), label, size=18, color=MUTED)
    if slide.whats_next:
        _text(page, 64, y + 140, 1152, 24, "WHAT'S NEXT", size=14, color=MUTED, bold=True)
        frame = _text(page, 64, y + 170, 960, 220)
        for n, line in enumerate(slide.whats_next.splitlines()):
            _run(frame.paragraphs[0] if n == 0 else _para(frame), line, size=22)


def _heading_only(page: PptxSlide, slide: Slide) -> None:
    _h1(page, slide)


_BODY = {
    "title": _title,
    "summary": _summary,
    "complexity": _complexity,
    "highlights": _highlights,
    "epic": _epic,
    "other": _other,
    "reviews": _reviews,
    "closing": _closing,
}


# --------------------------------------------------------------------------- the notes


def notes(deck: Deck, slide: Slide) -> str:
    """What didn't fit (M3.5-D29): every item's level, reason, signals and link."""
    lines = [f"{deck.title} — {slide.heading}"]
    if slide.subheading:
        lines.append(slide.subheading)
    items: Sequence[SlideItem] = [*slide.cards, *slide.items]
    for item in items:
        lines.append("")
        lines.append(f"{level_label(item.level)} · {item.ref} · {item.title}")
        if item.note:
            lines.append(f"My note: {item.note}")
        if item.reason:
            lines.append(f"Why: {item.reason}")
        lines.append(item.signals)
        lines.append(item.url)
    if slide.kind == "epic" and slide.more:
        lines.append(f"\n…and {slide.more} more in the app.")
    if slide.url:
        lines.append(f"\nEpic: {slide.url}")
    for group in slide.groups:
        lines.append(f"{group.title} · {group.counts}")
    for tile in slide.tiles:
        change = f" ({tile.change.text})" if tile.change else ""
        lines.append(f"{tile.label}: {tile.value}{change}")
    if slide.whats_next:
        lines.append(f"\nWhat's next: {slide.whats_next}")
    lines.append(f"\n{FOOTER}.")
    return "\n".join(lines)
