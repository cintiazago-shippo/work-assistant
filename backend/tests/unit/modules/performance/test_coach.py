"""The day coach: facts, rules, the AI's output and the caps (S4.3, C1-C4)."""

from datetime import date, time, timedelta

import pytest

from tests.unit.modules.performance.test_day_summary import NOW, TODAY, Runs, World, entry, todo
from work_assistant.modules.performance.application.coach import (
    AcceptSuggestionHandler,
    CoachRunFinishedHandler,
    DismissSuggestionHandler,
    RunCoachHandler,
    runs_left,
)
from work_assistant.modules.performance.application.day_review import GetDayHandler
from work_assistant.modules.performance.application.days import DayConfig
from work_assistant.modules.performance.application.ports import (
    CoachRunResult,
    CoachUnavailable,
    ReviewRequestRow,
)
from work_assistant.modules.performance.domain.coach import (
    ActionKind,
    CoachInputs,
    CoachSource,
    CoachStatus,
    FactKind,
    OpenTodo,
    PastDay,
    WaitingReview,
    find_facts,
    parse_suggestions,
    rule_suggestions,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.values import PeriodKind


def inputs(**changes: object) -> CoachInputs:
    base: dict[str, object] = {
        "planned": 5,
        "done_of_planned": 5,
        "unfinished": [],
        "recent": [],
        "waiting_reviews": [],
        "failed_runs": [],
        "goals_missed": [],
        "goals_missed_yesterday": [],
        "tomorrow_todos": 2,
        "done_today": 5,
        "blockers": "",
    }
    return CoachInputs(**{**base, **changes})  # type: ignore[arg-type]


def kinds(i: CoachInputs) -> list[FactKind]:
    return [f.kind for f in find_facts(i)]


def test_c1_a_quiet_good_day_has_no_facts() -> None:
    assert kinds(inputs()) == []


def test_c1_each_rule() -> None:
    assert kinds(inputs(planned=9, done_of_planned=6)) == [FactKind.OVERPLANNED]
    carried = [PastDay(date(2026, 12, d), 5, 5, 3) for d in (15, 14)]
    three = [OpenTodo(str(i), "x", 0) for i in range(3)]
    facts = find_facts(inputs(recent=carried, unfinished=three, tomorrow_todos=3))
    assert facts[0].kind is FactKind.OVERPLANNED
    assert "3 days carried 3+" in facts[0].chips
    review = WaitingReview("webhooks #418", 26, "u")
    (fact,) = find_facts(inputs(waiting_reviews=[review, WaitingReview("a #1", 3, "u")]))
    assert (fact.kind, fact.chips) == (FactKind.REVIEWS_WAITING, ("webhooks #418 waiting 26 h",))
    assert kinds(inputs(failed_runs=[("Agent run failed: x", "no Postgres")])) == [
        FactKind.RUN_FAILED
    ]
    twice = find_facts(inputs(goals_missed=["Ship"], goals_missed_yesterday=["Ship"]))
    assert twice[0].chips == ("missed twice: Ship",)
    moved = find_facts(inputs(unfinished=[OpenTodo("t", "Dentist", 4)]))
    assert moved[0].chips == ("moved 4 times",)
    assert kinds(inputs(tomorrow_todos=8, done_today=4)) == [FactKind.TOMORROW_HEAVY]
    assert kinds(inputs(blockers="Two incident pings after lunch")) == [FactKind.NO_FOCUS]
    streak = [PastDay(date(2026, 12, d), 4, 4, 0) for d in (15, 14)]
    assert kinds(inputs(recent=streak)) == [FactKind.STREAK]


def test_pr_nfr_01_rules_make_one_suggestion_per_fact_strongest_first() -> None:
    i = inputs(
        planned=9,
        done_of_planned=6,
        blockers="meetings all day",
        waiting_reviews=[WaitingReview("webhooks #418", 30, "u")],
    )
    suggestions = rule_suggestions(find_facts(i), i)
    assert [s.fact_ids[0] for s in suggestions] == ["overplanned", "reviews_waiting", "no_focus"]
    assert suggestions[0].action.kind is ActionKind.GOAL
    assert suggestions[0].action.title == "Plan at most 7 todos"
    assert suggestions[1].action.title == "Review webhooks #418"
    assert suggestions[1].action.priority == "high"


def test_prf_nfr_02_ai_suggestions_must_cite_the_facts() -> None:
    facts = find_facts(inputs(blockers="pings"))
    raw = {
        "suggestions": [
            {
                "title": "Focus hour",
                "why": "w",
                "facts": ["no_focus"],
                "action": {"type": "todo", "title": "Block it"},
            },
            {
                "title": "Made up",
                "why": "w",
                "facts": ["nope"],
                "action": {"type": "todo", "title": "x"},
            },
            {
                "title": "Bad action",
                "why": "w",
                "facts": ["no_focus"],
                "action": {"type": "goal", "title": "x", "period": "month"},
            },
            {
                "title": "Week goal",
                "why": "w",
                "facts": ["no_focus"],
                "action": {"type": "goal", "title": "Pings after 2", "period": "week", "target": 3},
            },
        ]
    }
    found = parse_suggestions(raw, facts)
    assert [s.title for s in found] == ["Focus hour", "Week goal"]
    assert (found[1].action.period, found[1].action.target) == (PeriodKind.WEEK, 3)
    with pytest.raises(InvalidValue):
        parse_suggestions({"suggestions": [raw["suggestions"][1]]}, facts)


class Coach:
    def __init__(self) -> None:
        self.started: list[str] = []
        self.unavailable = False
        self.answer = CoachRunResult("succeeded", None, 0.02, None)

    async def result(self, run_id: str) -> CoachRunResult:
        return self.answer

    async def start(self, *, review_id: str, title: str, instructions: str) -> str:
        if self.unavailable:
            raise CoachUnavailable("no Claude login")
        self.started.append(instructions)
        return f"run-{len(self.started)}"


@pytest.fixture
def world() -> World:
    w = World()
    w.todos.today = [todo("a")]
    return w


def handler[H](world: World, cls: type[H], coach: Coach | None) -> H:
    return cls(  # type: ignore[call-arg]
        uow=world.uow,
        clock=world.clock,
        config=DayConfig(time(4, 0)),
        todos=world.todos,
        activity=world.activity,
        github=world.github,
        runs=Runs(),
        coach=coach,
    )


async def test_c4_opening_the_review_runs_the_coach_once(world: World) -> None:
    world.activity.rows = [
        entry("agents.run_finished", "r", "Agent run failed: x", status="failed")
    ]
    coach = Coach()
    view = await handler(world, GetDayHandler, coach)("today")
    assert view.coach.status is CoachStatus.RUNNING
    assert "run_failed_1" in [f.id for f in view.facts]
    assert '"run_failed_1"' in coach.started[0]
    await handler(world, GetDayHandler, coach)("today")
    assert len(coach.started) == 1  # not again while it runs


async def test_run_finished_stores_ai_suggestions_or_falls_back(world: World) -> None:
    world.github.requests = [ReviewRequestRow("webhooks #418", "u", NOW - timedelta(hours=30))]
    coach = Coach()
    await handler(world, RunCoachHandler, coach)("today")
    review = world.days.store[TODAY]
    coach.answer = CoachRunResult(
        "succeeded",
        {
            "suggestions": [
                {
                    "title": "Review #418 at 10",
                    "why": "30 h",
                    "facts": ["reviews_waiting"],
                    "action": {"type": "todo", "title": "Review #418", "priority": "high"},
                }
            ]
        },
        0.03,
        None,
    )
    await handler(world, CoachRunFinishedHandler, coach)(str(review.id), "run-1")
    review = world.days.store[TODAY]
    assert (review.coach.source, review.coach.cost_usd) == (CoachSource.AI, 0.03)
    assert [s.title for s in review.suggestions] == ["Review #418 at 10"]

    coach.answer = CoachRunResult("failed", None, 0.01, "timed out")
    await handler(world, RunCoachHandler, coach)("today")
    await handler(world, CoachRunFinishedHandler, coach)(str(review.id), "run-2")
    review = world.days.store[TODAY]
    assert review.coach.source is CoachSource.RULES
    assert "timed out" in (review.coach.note or "")
    assert ("reviews_waiting",) in [s.fact_ids for s in review.suggestions]


async def test_c3_caps_and_ai_off_use_rules(world: World) -> None:
    world.todos.today = [todo("a"), todo("b"), todo("c")]
    world.github.requests = [ReviewRequestRow("x #1", "u", NOW - timedelta(hours=40))]
    off = Coach()
    off.unavailable = True
    await handler(world, RunCoachHandler, off)("today")
    review = world.days.store[TODAY]
    assert review.coach.source is CoachSource.RULES
    assert "no Claude login" in (review.coach.note or "")
    review.coach = type(review.coach)(CoachStatus.DONE, CoachSource.AI, "r", 2, 0.16)
    assert runs_left(review) == 0  # a third $0.08 run would pass $0.20
    coach = Coach()
    await handler(world, RunCoachHandler, coach)("today")
    assert coach.started == []
    assert "used" in (world.days.store[TODAY].coach.note or "")


async def test_prf_fr_14_add_makes_a_todo_or_goal_and_dismiss_hides(world: World) -> None:
    world.todos.today = [todo("a"), todo("b"), todo("c"), todo("d")]
    world.github.requests = [ReviewRequestRow("webhooks #418", "u", NOW - timedelta(hours=30))]
    await handler(world, RunCoachHandler, None)("today")  # AI off: rules
    review = world.days.store[TODAY]
    first = next(s for s in review.suggestions if s.action.kind is ActionKind.TODO)
    rest = [s for s in review.suggestions if s.id != first.id]
    await handler(world, AcceptSuggestionHandler, None)("today", first.id)
    assert [(t.title, t.due_date, t.priority) for t in world.todos.added] == [
        ("Review webhooks #418", TODAY + timedelta(days=1), "high")
    ]
    added = world.days.store[TODAY].suggestion(first.id)
    assert added.made == f"Todo for {(TODAY + timedelta(days=1)).strftime('%A')}"
    with pytest.raises(InvariantViolation):
        await handler(world, AcceptSuggestionHandler, None)("today", first.id)
    if rest:
        await handler(world, DismissSuggestionHandler, None)("today", rest[0].id)
        assert world.days.store[TODAY].suggestion(rest[0].id).state.value == "dismissed"
