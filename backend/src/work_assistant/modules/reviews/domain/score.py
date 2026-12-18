"""The review priority score (REV-FR-02, S5.1 plan §2). Pure: no I/O.

Each part is a reason shown on hover; parts worth 0 aren't shown.
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from work_assistant.modules.reviews.domain.review_request import Ci, ReviewRequest

MAX_WAITING_POINTS = 72
TO_ME_POINTS = 15
URGENT_POINTS = 30
STACKED_POINTS = 12
CI_POINTS = {Ci.PASSING: 10, Ci.FAILING: -10}
#: (lines changed below, points); 1,000 lines or more: -5
SIZE_POINTS = ((100, 10), (500, 7), (1000, 0))
HUGE_POINTS = -5
MINUS = "\u2212"
SATURDAY = 5


@dataclass(frozen=True, slots=True)
class Reason:
    label: str
    points: int


@dataclass(frozen=True, slots=True)
class Score:
    total: int
    reasons: tuple[Reason, ...]
    #: Weekday hours since the request.
    waiting_hours: float


def weekday_hours(start: datetime, end: datetime, tz: ZoneInfo) -> float:
    """Hours between ``start`` and ``end`` that fall on Monday to Friday in ``tz``."""
    if end <= start:
        return 0.0
    total = 0.0
    cursor = start.astimezone(tz)
    stop = end.astimezone(tz)
    while cursor < stop:
        next_midnight = datetime.combine(cursor.date() + timedelta(days=1), time(), tzinfo=tz)
        piece_end = min(next_midnight, stop)
        if cursor.weekday() < SATURDAY:
            total += (piece_end - cursor).total_seconds() / 3600
        cursor = piece_end
    return total


def waiting_label(hours: float) -> str:
    return f"Waiting {round(hours)} h" if hours < 48 else f"Waiting {round(hours / 24)} d"


def score(item: ReviewRequest, now: datetime, tz: ZoneInfo) -> Score:
    f = item.facts
    hours = weekday_hours(item.requested_at, now, tz)
    reasons = [Reason(waiting_label(hours), min(MAX_WAITING_POINTS, int(hours)))]
    if f.to_me:
        reasons.append(Reason("Requested from you", TO_ME_POINTS))
    if any(label.lower() == "urgent" for label in f.labels):
        reasons.append(Reason("Label urgent", URGENT_POINTS))
    if f.stacked:
        plural = "PR" if f.stacked == 1 else "PRs"
        reasons.append(Reason(f"{f.stacked} open {plural} stacked on it", STACKED_POINTS))
    if f.ci in CI_POINTS:
        reasons.append(Reason(f"CI {f.ci.value}", CI_POINTS[f.ci]))
    lines = f.additions + f.deletions
    size = next((p for limit, p in SIZE_POINTS if lines < limit), HUGE_POINTS)
    if size:
        reasons.append(Reason(f"Size +{f.additions} / {MINUS}{f.deletions}", size))
    return Score(sum(r.points for r in reasons), tuple(reasons), hours)
