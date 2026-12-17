"""The day coach (F6 PRF-FR-13, 14; PRF-NFR-01, 02; M4-D1; S4.3, C1): rules find the facts
in a day, suggestions cite them. Pure Python: the AI only words and ranks what the rules found."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.values import PeriodKind

MIN_SUGGESTIONS = 3
MAX_SUGGESTIONS = 5
MAX_TITLE = 120
MAX_WHY = 400
#: Below this share of planned todos done, the day was overplanned.
OVERPLANNED_RATIO = 0.7
#: Carried over at least this many todos…
CARRIED_MANY = 3
#: …on at least this many of the last five days.
CARRIED_DAYS = 3
REVIEW_WAIT_H = 24
MOVED_MANY = 3
TOMORROW_HEAVY = 5
STREAK_DAYS = 3
_INTERRUPTIONS = re.compile(
    r"\b(interrupt\w*|pings?|pinged|meetings?|incidents?|calls?|slack|context.switch\w*)\b", re.I
)


class FactKind(StrEnum):
    OVERPLANNED = "overplanned"
    REVIEWS_WAITING = "reviews_waiting"
    RUN_FAILED = "run_failed"
    GOAL_MISSED = "goal_missed"
    CARRY_OVER_OLD = "carry_over_old"
    TOMORROW_HEAVY = "tomorrow_heavy"
    NO_FOCUS = "no_focus"
    STREAK = "streak"


@dataclass(frozen=True, slots=True)
class Fact:
    """Something the day's data says, with the numbers behind it (the chips)."""

    id: str
    kind: FactKind
    text: str
    chips: tuple[str, ...]
    #: Higher first when rules make the suggestions.
    weight: int


@dataclass(frozen=True, slots=True)
class PastDay:
    date: date
    planned: int
    done_of_planned: int
    carried: int


@dataclass(frozen=True, slots=True)
class WaitingReview:
    label: str  # "webhooks #418"
    hours: int
    url: str


@dataclass(frozen=True, slots=True)
class OpenTodo:
    id: str
    title: str
    moved: int  # times rescheduled


@dataclass(frozen=True)
class CoachInputs:
    planned: int
    done_of_planned: int
    unfinished: Sequence[OpenTodo]
    #: The five days before this one that have a record, latest first.
    recent: Sequence[PastDay]
    waiting_reviews: Sequence[WaitingReview]
    failed_runs: Sequence[tuple[str, str | None]]  # (summary, reason)
    goals_missed: Sequence[str]
    goals_missed_yesterday: Sequence[str]
    tomorrow_todos: int
    done_today: int
    blockers: str = ""


def find_facts(inputs: CoachInputs) -> list[Fact]:
    facts: list[Fact] = []
    carried_days = sum(1 for d in inputs.recent[:5] if d.carried >= CARRIED_MANY)
    carried_today = len(inputs.unfinished)
    low = inputs.planned > 0 and inputs.done_of_planned < OVERPLANNED_RATIO * inputs.planned
    if low or (carried_today >= CARRIED_MANY and carried_days + 1 >= CARRIED_DAYS):
        chips = [f"planned {inputs.planned} · done {inputs.done_of_planned}"]
        if carried_days + (carried_today >= CARRIED_MANY) >= CARRIED_DAYS:
            chips.append(f"{carried_days + 1} days carried {CARRIED_MANY}+")
        facts.append(
            Fact(
                "overplanned",
                FactKind.OVERPLANNED,
                f"Planned {inputs.planned} todos and finished {inputs.done_of_planned}.",
                tuple(chips),
                90,
            )
        )
    old = [r for r in inputs.waiting_reviews if r.hours >= REVIEW_WAIT_H]
    if old:
        oldest = max(old, key=lambda r: r.hours)
        chips = [f"{oldest.label} waiting {oldest.hours} h"]
        if len(old) > 1:
            chips.append(f"{len(old)} reviews > 1 day")
        facts.append(
            Fact(
                "reviews_waiting",
                FactKind.REVIEWS_WAITING,
                f"{len(old)} review request{'s' if len(old) > 1 else ''} waiting over a day; "
                f"{oldest.label} for {oldest.hours} h.",
                tuple(chips),
                85,
            )
        )
    for i, (summary, reason) in enumerate(inputs.failed_runs[:2]):
        facts.append(
            Fact(
                f"run_failed_{i + 1}",
                FactKind.RUN_FAILED,
                f"{summary}{f': {reason}' if reason else ''}.",
                ("run failed" + (f" · {reason[:40]}" if reason else ""),),
                70,
            )
        )
    yesterday = set(inputs.goals_missed_yesterday)
    for i, title in enumerate(inputs.goals_missed[:2]):
        twice = title in yesterday
        facts.append(
            Fact(
                f"goal_missed_{i + 1}",
                FactKind.GOAL_MISSED,
                f"Missed the goal “{title}”{' again' if twice else ''}.",
                (f"missed twice: {title}" if twice else f"missed: {title}",),
                75 if twice else 55,
            )
        )
    moved = sorted((t for t in inputs.unfinished if t.moved >= MOVED_MANY), key=lambda t: -t.moved)
    for i, todo in enumerate(moved[:2]):
        facts.append(
            Fact(
                f"carry_over_old_{i + 1}",
                FactKind.CARRY_OVER_OLD,
                f"“{todo.title}” has been moved {todo.moved} times.",
                (f"moved {todo.moved} times",),
                60,
            )
        )
    if inputs.tomorrow_todos >= TOMORROW_HEAVY and inputs.tomorrow_todos > inputs.done_today:
        facts.append(
            Fact(
                "tomorrow_heavy",
                FactKind.TOMORROW_HEAVY,
                f"Tomorrow already has {inputs.tomorrow_todos} todos; today you finished "
                f"{inputs.done_today}.",
                (f"tomorrow: {inputs.tomorrow_todos} due", f"done today: {inputs.done_today}"),
                65,
            )
        )
    if _INTERRUPTIONS.search(inputs.blockers or ""):
        facts.append(
            Fact(
                "no_focus",
                FactKind.NO_FOCUS,
                "Your reflection mentions interruptions.",
                ("your reflection",),
                50,
            )
        )
    days = [(inputs.planned, inputs.done_of_planned)] + [
        (d.planned, d.done_of_planned) for d in inputs.recent[: STREAK_DAYS - 1]
    ]
    if len(days) >= STREAK_DAYS and all(p > 0 and d >= p for p, d in days):
        facts.append(
            Fact(
                "streak",
                FactKind.STREAK,
                f"Everything planned done {STREAK_DAYS} days running.",
                (f"{STREAK_DAYS} days 100 %",),
                40,
            )
        )
    return facts


# ----------------------------------------------------------------------------- suggestions


class ActionKind(StrEnum):
    TODO = "todo"
    GOAL = "goal"


@dataclass(frozen=True, slots=True)
class SuggestionAction:
    """What *Add* makes: a todo for tomorrow, or a goal (day goal for tomorrow, or the week)."""

    kind: ActionKind
    title: str
    priority: str = "medium"  # todos: low | medium | high
    period: PeriodKind = PeriodKind.DAY  # goals
    target: int | None = None  # goals: a counter target; None is a checkbox goal

    def __post_init__(self) -> None:
        if not self.title.strip() or len(self.title) > MAX_TITLE:
            raise InvalidValue(f"an action needs a title of at most {MAX_TITLE} characters")
        if self.priority not in {"low", "medium", "high"}:
            raise InvalidValue("priority is low, medium or high")
        if self.period is PeriodKind.MONTH:
            raise InvalidValue("suggested goals are for tomorrow or the week")
        if self.target is not None and not 1 <= self.target <= 1000:
            raise InvalidValue("target goes from 1 to 1000")


class SuggestionState(StrEnum):
    OPEN = "open"
    ADDED = "added"
    DISMISSED = "dismissed"


@dataclass(frozen=True, slots=True)
class Suggestion:
    id: str
    title: str
    why: str
    fact_ids: tuple[str, ...]
    action: SuggestionAction
    state: SuggestionState = SuggestionState.OPEN
    #: What *Add* made, e.g. "Day goal for Thursday".
    made: str | None = None


class CoachSource(StrEnum):
    AI = "ai"
    RULES = "rules"


class CoachStatus(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    DONE = "done"


@dataclass(frozen=True, slots=True)
class CoachState:
    status: CoachStatus = CoachStatus.IDLE
    source: CoachSource | None = None
    run_id: str | None = None
    runs: int = 0
    cost_usd: float = 0.0
    started_at: datetime | None = None
    #: Why rules made the suggestions (AI off, over the cap, the run failed…).
    note: str | None = None


def _todo(title: str, priority: str = "medium") -> SuggestionAction:
    return SuggestionAction(ActionKind.TODO, title, priority=priority)


def _goal(
    title: str, period: PeriodKind = PeriodKind.DAY, target: int | None = None
) -> SuggestionAction:
    return SuggestionAction(ActionKind.GOAL, title, period=period, target=target)


def _rule(fact: Fact, inputs: CoachInputs) -> tuple[str, str, SuggestionAction]:  # noqa: PLR0911
    match fact.kind:
        case FactKind.OVERPLANNED:
            limit = max(3, min(inputs.done_of_planned + 1, inputs.planned - 1))
            return (
                f"Plan at most {limit} todos tomorrow",
                fact.text + " A smaller list you finish beats a long one you carry.",
                _goal(f"Plan at most {limit} todos"),
            )
        case FactKind.REVIEWS_WAITING:
            label = fact.chips[0].split(" waiting")[0]
            return (
                f"Review {label} first thing tomorrow",
                fact.text,
                _todo(f"Review {label}", "high"),
            )
        case FactKind.RUN_FAILED:
            return (
                "Fix what made the agent run fail",
                fact.text + " Note the fix in the repo's CLAUDE.md so the next run starts right.",
                _todo("Fix the failed agent run's setup"),
            )
        case FactKind.GOAL_MISSED:
            title = fact.text.split("“", 1)[-1].split("”", 1)[0]
            return (
                f"Start tomorrow with “{title}”",
                fact.text + " Put it first, before anything new.",
                _todo(title, "high"),
            )
        case FactKind.CARRY_OVER_OLD:
            title = fact.text.split("“", 1)[-1].split("”", 1)[0]
            return (
                f"Do or drop “{title}”",
                fact.text + " Either it goes first tomorrow or it leaves the list.",
                _todo(title, "high"),
            )
        case FactKind.TOMORROW_HEAVY:
            return (
                "Trim tomorrow's list before you start",
                fact.text,
                _goal(f"Plan at most {max(inputs.done_today, 3)} todos"),
            )
        case FactKind.NO_FOCUS:
            return (
                "Block a focus hour tomorrow morning",
                fact.text + " Protect an hour before the pings start.",
                _todo("Block a focus hour in the calendar"),
            )
        case FactKind.STREAK:
            return (
                "Keep the same plan size tomorrow",
                fact.text + " What you plan is what you finish: keep it.",
                _goal(f"Finish all {max(inputs.planned, 1)} planned todos", target=None),
            )


def rule_suggestions(facts: Sequence[Fact], inputs: CoachInputs) -> list[Suggestion]:
    """One suggestion per fact, strongest first (PRF-NFR-01)."""
    found = []
    for i, fact in enumerate(sorted(facts, key=lambda f: -f.weight)[:MAX_SUGGESTIONS]):
        title, why, action = _rule(fact, inputs)
        found.append(Suggestion(f"s{i + 1}", title, why[:MAX_WHY], (fact.id,), action))
    return found


def parse_suggestions(raw: Mapping[str, object], facts: Sequence[Fact]) -> list[Suggestion]:
    """The AI's output, kept only where it cites the day's facts (PRF-NFR-02)."""
    known = {f.id for f in facts}
    items = raw.get("suggestions")
    if not isinstance(items, list):
        raise InvalidValue("no suggestions in the output")
    found: list[Suggestion] = []
    for item in items:
        if not isinstance(item, dict) or len(found) == MAX_SUGGESTIONS:
            continue
        cited = tuple(f for f in item.get("facts", []) if isinstance(f, str) and f in known)
        action = item.get("action")
        if not cited or not isinstance(action, dict):
            continue
        try:
            made = SuggestionAction(
                ActionKind(str(action.get("type"))),
                str(action.get("title", "")).strip(),
                priority=str(action.get("priority") or "medium"),
                period=PeriodKind(str(action.get("period") or "day")),
                target=int(action["target"]) if action.get("target") else None,
            )
            title = str(item.get("title", "")).strip()[:MAX_TITLE]
            why = str(item.get("why", "")).strip()[:MAX_WHY]
        except (InvalidValue, ValueError, TypeError):
            continue
        if title:
            found.append(Suggestion(f"s{len(found) + 1}", title, why, cited, made))
    if not found:
        raise InvalidValue("no suggestion cites the day's facts")
    return found
