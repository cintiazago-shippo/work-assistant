"""How complex a delivery was (F8 IMP-FR-04, IMP-FR-05, M3.5-D6, D16 to D19, S3.5.3). Pure Python.

The AI rates each PR and each ticket once (the ``complexity-rater`` agent); my own level, when
set, wins and the AI's stays visible ("AI said …"). Re-rate only updates the AI's part.
"""

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import ClassVar

from work_assistant.shared_kernel.domain.events import DomainEvent

MAX_REASON = 160
MAX_ERROR = 300


class ComplexityLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    VERY_HIGH = "very_high"

    @property
    def weight(self) -> int:
        """Weighted delivery = the sum of the weights (F8): 1 · 2 · 3 · 5."""
        return _WEIGHTS[self]

    @property
    def label(self) -> str:
        return _LABELS[self]


_WEIGHTS = {
    ComplexityLevel.LOW: 1,
    ComplexityLevel.MEDIUM: 2,
    ComplexityLevel.HIGH: 3,
    ComplexityLevel.VERY_HIGH: 5,
}
_LABELS = {
    ComplexityLevel.LOW: "Low",
    ComplexityLevel.MEDIUM: "Medium",
    ComplexityLevel.HIGH: "High",
    ComplexityLevel.VERY_HIGH: "Very high",
}

#: What each level means: the same words in the app, the deck and the agent's prompt (approved
#: with the S3.5.3 plan, 2026-12-17).
LEVEL_DEFINITIONS: dict[ComplexityLevel, str] = {
    ComplexityLevel.LOW: (
        "A small, local change in familiar code: one area, little risk "
        "(a copy or config change, a small bug fix)."
    ),
    ComplexityLevel.MEDIUM: (
        "A feature or fix across a few files or layers of one service, with tests and a "
        "normal review."
    ),
    ComplexityLevel.HIGH: (
        "Cross-cutting work: several modules or repos, an API or schema change, a migration, "
        "or tricky logic (concurrency, money, security); needs design decisions."
    ),
    ComplexityLevel.VERY_HIGH: (
        "A new system or a risky change across services: architecture, a data migration with "
        "backfill, a hard production fix, or work with real unknowns resolved along the way."
    ),
}


class RatingState(StrEnum):
    UNRATED = "unrated"
    #: A run is going.
    RATING = "rating"
    RATED = "rated"
    #: The last try failed and there's no AI level: *Rate* tries again.
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class Rating:
    """A delivery's rating. Everything is empty until the first run."""

    #: The AI's part (the latest successful run).
    ai_level: ComplexityLevel | None = None
    reason: str | None = None
    model: str | None = None
    rated_at: datetime | None = None
    #: Mine (IMP-FR-05).
    my_level: ComplexityLevel | None = None
    my_level_at: datetime | None = None
    #: The latest run: going while ``run_id`` is set; ``auto`` when the job started it.
    run_id: str | None = None
    run_auto: bool = False
    run_at: datetime | None = None
    #: The latest finished run's cost and, when it failed, why.
    cost_usd: float = 0.0
    error: str | None = None

    @property
    def level(self) -> ComplexityLevel | None:
        """What the report uses: my level if set, else the AI's."""
        return self.my_level or self.ai_level

    @property
    def state(self) -> RatingState:
        if self.run_id is not None:
            return RatingState.RATING
        if self.ai_level is not None:
            return RatingState.RATED
        return RatingState.FAILED if self.error else RatingState.UNRATED

    @property
    def waits_for_the_job(self) -> bool:
        """The automatic job rates it: never rated, not going, and no failed try (a failed
        item waits for *Rate*, so it can't use up the budget every half hour)."""
        return self.ai_level is None and self.run_id is None and self.error is None

    def started(self, run_id: str, *, auto: bool, at: datetime) -> "Rating":
        return replace(self, run_id=run_id, run_auto=auto, run_at=at, error=None)

    def succeeded(
        self, level: ComplexityLevel, reason: str, *, model: str, cost_usd: float, at: datetime
    ) -> "Rating":
        return replace(
            self,
            ai_level=level,
            reason=_one_line(reason, MAX_REASON),
            model=model,
            rated_at=at,
            run_id=None,
            cost_usd=cost_usd,
            error=None,
        )

    def failed(self, error: str, *, cost_usd: float) -> "Rating":
        return replace(
            self,
            run_id=None,
            cost_usd=cost_usd,
            error=_one_line(error, MAX_ERROR) or "the rating failed",
        )

    def postponed(self) -> "Rating":
        """The daily agent budget is used up: not a failure, the job tries again tomorrow."""
        return replace(self, run_id=None, error=None)

    def mine(self, level: ComplexityLevel | None, at: datetime) -> "Rating":
        return replace(self, my_level=level, my_level_at=at if level else None)


def _one_line(text: str, limit: int) -> str:
    line = " ".join(text.split())
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


# ------------------------------------------------------------------------------- events


@dataclass(frozen=True, kw_only=True)
class RatingStarted(DomainEvent):
    event_type: ClassVar[str] = "Impact.RatingStarted"
    run_id: str
    auto: bool


@dataclass(frozen=True, kw_only=True)
class DeliveryRated(DomainEvent):
    event_type: ClassVar[str] = "Impact.DeliveryRated"
    level: str
    reason: str
    cost_usd: float


@dataclass(frozen=True, kw_only=True)
class RatingFailed(DomainEvent):
    event_type: ClassVar[str] = "Impact.RatingFailed"
    error: str
    cost_usd: float


@dataclass(frozen=True, kw_only=True)
class RatingPostponed(DomainEvent):
    """The daily agent budget ran out before the run could rate it."""

    event_type: ClassVar[str] = "Impact.RatingPostponed"


@dataclass(frozen=True, kw_only=True)
class RatingOverridden(DomainEvent):
    """I set my own level, or cleared it (``level`` None)."""

    event_type: ClassVar[str] = "Impact.RatingOverridden"
    level: str | None
    ai_level: str | None


EVENT_TYPES: tuple[type[DomainEvent], ...] = (
    RatingStarted,
    DeliveryRated,
    RatingFailed,
    RatingPostponed,
    RatingOverridden,
)
