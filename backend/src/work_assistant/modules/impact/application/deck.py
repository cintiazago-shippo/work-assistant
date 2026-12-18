"""The slides of a period (F8 IMP-FR-20, IMP-FR-22, M3.5-D4, D24 to D27, S3.5.5).

Built once here and drawn by present mode; the .pptx export (S3.5.6) writes the same list.
Hidden deliveries appear on no slide (IMP-FR-14, M3.5-D23). Every slide carries the footer
"<name> · AI-assisted rating, reviewed by me".
"""

import calendar
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date

from work_assistant.modules.impact.application.page import (
    EpicGroup,
    LevelCounts,
    ReportDelivery,
    ReportPage,
    ReviewsSummary,
)
from work_assistant.modules.impact.application.report import Summary
from work_assistant.modules.impact.domain.rating import ComplexityLevel

DASH = "\u2013"  # en dash, between the days of a range
MINUS = "\u2212"  # minus sign, for deletions

FOOTER = "AI-assisted rating, reviewed by me"
CARDS = 4
TOP = 5
EPIC_SLIDES = 5
PER_EPIC = 8


@dataclass(frozen=True)
class Change:
    text: str
    #: up | down | flat; ``good`` says whether the change is good news (faster cycle time…).
    tone: str
    good: bool


@dataclass(frozen=True)
class Tile:
    label: str
    value: str
    change: Change | None = None


@dataclass(frozen=True)
class SlideItem:
    """A delivery on a slide."""

    id: str
    ref: str
    title: str
    url: str
    level: str | None
    reason: str | None
    note: str | None
    signals: str


@dataclass(frozen=True)
class GroupLine:
    title: str
    counts: str
    weighted: int


@dataclass(frozen=True)
class Author:
    author: str
    prs: int
    comments: int


@dataclass(frozen=True)
class Slide:
    """One slide; ``kind`` says which fields are filled: title | summary | complexity |
    highlights | epic | other | reviews | closing."""

    kind: str
    heading: str
    subheading: str | None = None
    # title
    name: str | None = None
    # summary
    tiles: list[Tile] = field(default_factory=list)
    # complexity
    prs: LevelCounts | None = None
    tickets: LevelCounts | None = None
    weighted: int | None = None
    weighted_change: Change | None = None
    deliveries: int | None = None
    # highlights / epic
    cards: list[SlideItem] = field(default_factory=list)
    items: list[SlideItem] = field(default_factory=list)
    level: str | None = None
    url: str | None = None
    more: int = 0
    # other
    groups: list[GroupLine] = field(default_factory=list)
    # reviews
    authors: list[Author] = field(default_factory=list)
    # closing
    whats_next: str | None = None


@dataclass(frozen=True)
class Deck:
    title: str
    footer: str
    slides: list[Slide]


def period_label(first: date, last: date) -> str:
    """A whole month reads "November 2026"; another period "Nov 1 to Nov 20, 2026"."""
    if first.day == 1 and last == first.replace(
        day=calendar.monthrange(first.year, first.month)[1]
    ):
        return f"{calendar.month_name[first.month]} {first.year}"
    return f"{_day(first)} {DASH} {_day(last)}, {last.year}"


def _day(d: date) -> str:
    return f"{calendar.month_abbr[d.month]} {d.day}"


def build_deck(
    *,
    first: date,
    last: date,
    summary: Summary,
    page: ReportPage,
    name: str | None,
    whats_next: str | None,
) -> Deck:
    label = period_label(first, last)
    visible = [d for d in page.deliveries if not d.hidden]
    compared = (
        f" · compared with {period_label(summary.previous_first, summary.previous_last)}"
        if summary.previous_first and summary.previous_last
        else ""
    )
    slides: list[Slide] = [
        Slide(
            kind="title",
            heading=label,
            subheading=f"{_day(first)} {DASH} {_day(last)}, {last.year}{compared}",
            name=name,
        ),
        Slide(kind="summary", heading="What I delivered", tiles=tiles(summary)),
    ]
    if page.deliveries:
        c = page.complexity
        slides.append(
            Slide(
                kind="complexity",
                heading="Complexity of what I delivered",
                prs=c.prs,
                tickets=c.tickets,
                weighted=c.weighted,
                weighted_change=change(c.weighted, c.previous_weighted),
                deliveries=c.deliveries,
                subheading=f"from {c.deliveries} deliver{'y' if c.deliveries == 1 else 'ies'}"
                " · a ticket with its PRs counted once",
            )
        )
    slides += highlights_slide(visible, label)
    slides += epic_slides(page.epics, page.deliveries)
    if page.reviews.prs:
        slides.append(reviews_slide(page.reviews))
    slides.append(
        Slide(
            kind="closing",
            heading="Wrapping up",
            deliveries=page.complexity.deliveries,
            weighted=page.complexity.weighted,
            tiles=[Tile("PRs reviewed", str(page.reviews.prs))],
            whats_next=whats_next or None,
        )
    )
    footer = f"{name} · {FOOTER}" if name else FOOTER
    return Deck(title=f"Impact · {label}", footer=footer, slides=slides)


def item(d: ReportDelivery) -> SlideItem:
    return SlideItem(
        id=d.id,
        ref=d.ref,
        title=d.title,
        url=d.url,
        level=d.rating.level,
        reason=d.rating.reason,
        note=d.note,
        signals=signals(d),
    )


def _rank(d: ReportDelivery) -> tuple[int, int, str]:
    return (int(d.pinned), d.weight, d.done_at.isoformat())


def highlights_slide(visible: Sequence[ReportDelivery], label: str) -> list[Slide]:
    """Pinned ones as cards (up to 4), the rest of the top 5 as lines; nothing pinned → the
    top 2 as cards (M3.5-D24)."""
    if not visible:
        return []
    ranked = sorted(visible, key=_rank, reverse=True)
    pinned = [d for d in ranked if d.pinned][:CARDS]
    cards = pinned or ranked[:2]
    rest = [d for d in ranked if d not in cards][: max(0, TOP - len(cards))]
    return [
        Slide(
            kind="highlights",
            heading="Highlights",
            subheading=f"The hardest work delivered in {label}"
            + (", pinned and annotated by me." if pinned else "."),
            cards=[item(d) for d in cards],
            items=[item(d) for d in rest],
        )
    ]


def epic_slides(groups: Sequence[EpicGroup], deliveries: Sequence[ReportDelivery]) -> list[Slide]:
    """The 5 heaviest groups get a slide; the rest share "Other work" (M3.5-D25). Hidden
    deliveries are left out of the lists; a group with nothing visible is skipped."""
    by_id = {d.id: d for d in deliveries}
    ranked = sorted(groups, key=lambda g: (-g.weighted, g.title))
    shown: list[Slide] = []
    others: list[GroupLine] = []
    for g in ranked:
        rows = [by_id[i] for i in g.delivery_ids if i in by_id and not by_id[i].hidden]
        header = by_id.get(g.header_id) if g.header_id else None
        if header and header.hidden:
            header = None
        if not rows and header is None:
            continue
        if len(shown) >= EPIC_SLIDES:
            others.append(GroupLine(g.title, _counts(g), g.weighted))
            continue
        rows.sort(key=lambda d: (d.weight, d.done_at.isoformat()), reverse=True)
        shown.append(
            Slide(
                kind="epic",
                heading=g.title,
                subheading=(f"Epic done {_day(header.done_at.date())} · " if header else "")
                + _counts(g),
                level=header.rating.level if header else None,
                url=g.url,
                items=[item(d) for d in rows[:PER_EPIC]],
                more=max(0, len(rows) - PER_EPIC),
                weighted=g.weighted,
            )
        )
    if others:
        shown.append(Slide(kind="other", heading="Other work", groups=others))
    return shown


def _counts(g: EpicGroup) -> str:
    parts = []
    if g.tickets:
        parts.append(f"{g.tickets} ticket{'' if g.tickets == 1 else 's'}")
    parts.append(f"{g.prs} PR{'' if g.prs == 1 else 's'}")
    if g.repos:
        parts.append(f"{len(g.repos)} repo{'' if len(g.repos) == 1 else 's'}")
    parts.append(f"weighted {g.weighted}")
    return " · ".join(parts)


def reviews_slide(r: ReviewsSummary) -> Slide:
    return Slide(
        kind="reviews",
        heading="Reviews I did",
        tiles=[
            Tile("PRs reviewed", str(r.prs)),
            Tile("comments", str(r.comments)),
            Tile(
                "median first response",
                duration(r.median_first_response_s) if r.median_first_response_s else "—",
            ),
        ],
        authors=[Author(a.author, a.prs, a.comments) for a in r.by_author[:3]],
    )


def tiles(summary: Summary) -> list[Tile]:
    n, p = summary.numbers, summary.previous

    def num(label: str, now: int, before: int | None) -> Tile:
        return Tile(label, f"{now:,}", change(now, before))

    def prev(attr: str) -> int | None:
        return getattr(p, attr) if p else None

    return [
        num("PRs merged", n.prs_merged, prev("prs_merged")),
        num("Jira tickets done", n.tickets_done, prev("tickets_done")),
        num("PRs reviewed", n.prs_reviewed, prev("prs_reviewed")),
        num("Tasks done in the app", n.tasks_done, prev("tasks_done")),
        num("Repos touched", n.repos, prev("repos")),
        Tile(
            "Lines changed",
            f"+{_k(n.additions)} {MINUS}{_k(n.deletions)}",
            Change(
                f"{n.files:,} files"
                + (f" · {n.tests_pct}% tests" if n.tests_pct is not None else ""),
                "flat",
                True,
            ),
        ),
        Tile(
            "Median cycle time",
            duration(n.median_cycle_time_s) if n.median_cycle_time_s is not None else "—",
            _lower_is_better(n.median_cycle_time_s, p.median_cycle_time_s if p else None, duration),
        ),
        Tile(
            "Median review rounds",
            f"{n.median_review_rounds:g}" if n.median_review_rounds is not None else "—",
            _lower_is_better(
                n.median_review_rounds, p.median_review_rounds if p else None, lambda v: f"{v:g}"
            ),
        ),
    ]


def change(now: int, before: int | None) -> Change | None:
    """ "▲ 36% vs 50" / "same as before"; None when not compared."""
    if before is None:
        return None
    if now == before:
        return Change("same as before", "flat", True)
    arrow = "▲" if now > before else "▼"
    text = (
        f"{arrow} from {before}"
        if before == 0
        else f"{arrow} {round(abs(now - before) * 100 / before)}% vs {before}"
    )
    return Change(text, "up" if now > before else "down", now > before)


def _lower_is_better(
    now: float | None, before: float | None, fmt: Callable[[float], str]
) -> Change | None:
    if now is None or before is None:
        return None
    if now == before:
        return Change("same as before", "flat", True)
    if now < before:
        return Change(
            f"▼ {fmt(before - now)}, {'faster' if fmt is duration else 'fewer'}", "down", True
        )
    return Change(f"▲ {fmt(now - before)}", "up", False)


def duration(seconds: float) -> str:
    """5m, 7h, 2.1 days."""
    if seconds < 3600:
        return f"{max(1, round(seconds / 60))}m"
    if seconds < 2 * 86400:
        return f"{round(seconds / 3600)}h"
    return f"{seconds / 86400:.1f} days"


def _k(n: int) -> str:
    return f"{n / 1000:.1f}k" if n >= 10_000 else f"{n:,}"


def signals(d: ReportDelivery) -> str:
    if d.kind == "ticket" and not d.prs:
        return "no PRs linked"
    parts = [f"{len(d.repos)} repo{'' if len(d.repos) == 1 else 's'}", f"{d.files} files"]
    prs = len(d.prs)
    if d.kind == "ticket":
        parts.append(f"{prs} {'stacked ' if d.stacked else ''}PR{'' if prs == 1 else 's'}")
    if d.cycle_time_s is not None:
        parts.append(duration(d.cycle_time_s))
    if d.review_comments:
        n = d.review_comments
        parts.append(f"{n} review comment{'' if n == 1 else 's'}")
    return " · ".join(parts)


def level_label(level: str | None) -> str:
    return ComplexityLevel(level).label if level else "Not rated"
