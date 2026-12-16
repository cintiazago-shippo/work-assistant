"""The day coach's use cases (F6 PRF-FR-13, 14; PRF-NFR-01, 02; M4-D1; S4.3, C1-C4)."""

import json
from collections import Counter
from datetime import date, timedelta

from work_assistant.modules.performance.application import day_snapshot
from work_assistant.modules.performance.application.days import DaySummary, _DayService
from work_assistant.modules.performance.application.ports import (
    CoachUnavailable,
    GitHubUnavailable,
)
from work_assistant.modules.performance.domain.coach import (
    ActionKind,
    CoachInputs,
    CoachSource,
    CoachStatus,
    Fact,
    OpenTodo,
    PastDay,
    Suggestion,
    WaitingReview,
    find_facts,
    parse_suggestions,
    rule_suggestions,
)
from work_assistant.modules.performance.domain.day import DailyReview, DayStatus, WorkDay
from work_assistant.modules.performance.domain.goal import Goal, GoalKind
from work_assistant.shared_kernel.domain.errors import InvalidValue, NotFound
from work_assistant.shared_kernel.domain.values import Period, PeriodKind

MAX_RUNS = 3
DAY_CAP_USD = 0.20
RUN_CAP_USD = 0.08
#: A run still "running" after this long falls back to rules (budget pause, lost event…).
STALE_AFTER = timedelta(minutes=10)
RECENT_DAYS = 5
MOVES_WINDOW = timedelta(days=60)
FINISHED = {"succeeded", "failed", "cancelled", "interrupted"}


def runs_left(review: DailyReview) -> int:
    c = review.coach
    by_runs = MAX_RUNS - c.runs
    by_cost = int((DAY_CAP_USD - c.cost_usd + 1e-9) // RUN_CAP_USD)
    return max(0, min(by_runs, by_cost))


def _made_label(action_kind: ActionKind, period: PeriodKind, tomorrow: date) -> str:
    weekday = tomorrow.strftime("%A")
    if action_kind is ActionKind.TODO:
        return f"Todo for {weekday}"
    if period is PeriodKind.WEEK:
        start = Period.containing(PeriodKind.WEEK, tomorrow).start
        return f"Goal for the week of {start.strftime('%b')} {start.day}"
    return f"Day goal for {weekday}"


class _CoachService(_DayService):
    """Facts, rules and the day-coach run, shared by the review's handlers."""

    async def _coach_inputs(
        self, day: WorkDay, review: DailyReview, summary: DaySummary
    ) -> CoachInputs:
        async with self._uow() as uow:
            past = await uow.days.in_range(
                day.date - timedelta(days=14), day.date - timedelta(days=1)
            )
        recent: list[PastDay] = []
        missed_yesterday: list[str] = []
        for record in past:
            if record.closing is None:
                continue
            snap, _ = day_snapshot.from_json(record.closing)
            recent.append(
                PastDay(
                    record.date,
                    snap.todos.planned,
                    snap.todos.done_of_planned,
                    len(snap.todos.unfinished),
                )
            )
            if record.date == day.date - timedelta(days=1):
                missed_yesterday = [g.title for g in snap.goals.day if not g.achieved]
        try:
            requests = await self._github.review_requests()
        except GitHubUnavailable:
            requests = []
        now = self._clock.now()
        moves = Counter(
            e.item_id
            for e in await self._activity.entries(
                now - MOVES_WINDOW, now, ("todos.todo_rescheduled",)
            )
        )
        tomorrow = await self._todos.today_list(day.date + timedelta(days=1))
        return CoachInputs(
            planned=summary.todos.planned,
            done_of_planned=summary.todos.done_of_planned,
            unfinished=[OpenTodo(t.id, t.title, moves[t.id]) for t in summary.todos.unfinished],
            recent=recent[:RECENT_DAYS],
            waiting_reviews=[
                WaitingReview(r.label, int((now - r.since).total_seconds() // 3600), r.url)
                for r in requests
            ],
            failed_runs=[(f.summary, f.reason) for f in summary.agents.failed],
            goals_missed=[g.title for g in summary.goals.day if not g.achieved],
            goals_missed_yesterday=missed_yesterday,
            tomorrow_todos=len(tomorrow),
            done_today=summary.todos.done_total,
            blockers=review.blockers,
        )

    async def _coach(self, day: date) -> DailyReview:
        """Find the facts and ask the AI (or the rules) for suggestions."""
        work_day = self._work_day(day)
        if day == self._today().date:
            review: DailyReview | None = await self._ensure(day)
        else:
            async with self._uow() as uow:
                review = await uow.days.by_date(day)
        if review is None:
            raise NotFound(f"no daily review for {day}")
        if review.status is not DayStatus.OPEN:
            raise InvalidValue(f"the day {day} is {review.status}: reopen it for new suggestions")
        if review.coach.status is CoachStatus.RUNNING:
            raise InvalidValue("the coach is writing suggestions; wait for them")
        summary = await self._summary(work_day, review)
        inputs = await self._coach_inputs(work_day, review, summary)
        facts = find_facts(inputs)
        note: str | None = None
        run_id: str | None = None
        if not facts:
            note = "Nothing stands out today."
        elif self._coach_runs is None:
            note = "AI is off, so these come from rules."
        elif runs_left(review) == 0:
            note = (
                f"Today's {MAX_RUNS} runs or ${DAY_CAP_USD:.2f} are used, so these come from rules."
            )
        else:
            try:
                run_id = await self._coach_runs.start(
                    review_id=str(review.id),
                    title=f"Day coach · {day.strftime('%b')} {day.day}",
                    instructions=_instructions(day, facts, inputs, review),
                )
            except CoachUnavailable as error:
                note = f"AI is unavailable ({error}), so these come from rules."
        async with self._uow() as uow:
            current = await uow.days.by_date(day)
            assert current is not None  # noqa: S101 - read just above
            if run_id is not None:
                current.facts = tuple(facts)
                current.coach_started(run_id, self._clock.now())
            else:
                current.propose(
                    facts,
                    rule_suggestions(facts, inputs) if facts else [],
                    source=CoachSource.RULES,
                    note=note,
                    at=self._clock.now(),
                )
            await uow.days.save(current)
            await uow.commit()
        return current

    async def _settle_stale(self, review: DailyReview) -> DailyReview:
        """A run that never reported back falls back to rules (PRF-NFR-01)."""
        c = review.coach
        if not (
            c.status is CoachStatus.RUNNING
            and c.started_at is not None
            and self._clock.now() - c.started_at > STALE_AFTER
        ):
            return review
        return await self._finish(review, None, reason="the run took too long")

    async def _finish(
        self, review: DailyReview, output: object, *, cost: float = 0.0, reason: str | None = None
    ) -> DailyReview:
        work_day = self._work_day(review.date)
        facts = list(review.facts)
        suggestions: list[Suggestion] | None = None
        note = None
        if isinstance(output, dict) and reason is None:
            try:
                suggestions = parse_suggestions(output, facts)
            except InvalidValue as error:
                note = f"The AI's answer was unusable ({error}), so these come from rules."
        else:
            note = f"The AI run didn't finish ({reason or 'no answer'}), so these come from rules."
        if suggestions is None:
            summary = await self._summary(work_day, review, with_github=False)
            inputs = await self._coach_inputs(work_day, review, summary)
            suggestions = rule_suggestions(facts, inputs)
        async with self._uow() as uow:
            current = await uow.days.by_id(str(review.id))
            if current is None:  # pragma: no cover - records aren't deleted
                return review
            if current.status is DayStatus.OPEN:
                current.propose(
                    facts,
                    suggestions,
                    source=CoachSource.AI if note is None else CoachSource.RULES,
                    cost_usd=cost,
                    note=note,
                    at=self._clock.now(),
                )
                await uow.days.save(current)
                await uow.commit()
        return current


def _instructions(day: date, facts: list[Fact], inputs: CoachInputs, review: DailyReview) -> str:
    data = {
        "date": day.isoformat(),
        "facts": [{"id": f.id, "kind": f.kind.value, "text": f.text} for f in facts],
        "today": {
            "planned": inputs.planned,
            "done_of_planned": inputs.done_of_planned,
            "done_total": inputs.done_today,
            "unfinished": [t.title for t in inputs.unfinished][:15],
        },
        "tomorrow": {"todos": inputs.tomorrow_todos},
        "reflections": {"went_well": review.went_well, "blockers": review.blockers},
    }
    return json.dumps(data, ensure_ascii=False, indent=2)


class RunCoachHandler(_CoachService):
    """*Regenerate* (P2): at most 3 runs and $0.20 a day; rules when that's used."""

    async def __call__(self, raw_date: str) -> DailyReview:
        today = self._today().date
        day = self._parse(raw_date, today)
        return await self._coach(day)


class CoachRunFinishedHandler(_CoachService):
    """``Agents.RunFinished`` for a run the day owns: store its suggestions, else rules."""

    async def __call__(self, review_id: str, run_id: str) -> None:
        async with self._uow() as uow:
            review = await uow.days.by_id(review_id)
        if review is None or review.coach.run_id != run_id or self._coach_runs is None:
            return
        result = await self._coach_runs.result(run_id)
        if result.status not in FINISHED:
            return
        ok = result.status == "succeeded"
        await self._finish(
            review,
            result.output if ok else None,
            cost=result.cost_usd,
            reason=None if ok else (result.reason or result.status),
        )


class AcceptSuggestionHandler(_CoachService):
    """*Add* (PRF-FR-14, P3): a todo for the next work day or a goal, then marks it added."""

    async def __call__(self, raw_date: str, suggestion_id: str) -> DailyReview:
        day = self._parse(raw_date, self._today().date)
        tomorrow = day + timedelta(days=1)
        async with self._uow() as uow:
            review = await uow.days.by_date(day)
        if review is None:
            raise NotFound(f"no daily review for {day}")
        found = review.suggestion(suggestion_id)
        if review.status is not DayStatus.OPEN:
            raise InvalidValue(f"the day {day} is {review.status}")
        action = found.action
        now = self._clock.now()
        async with self._uow() as uow:
            current = await uow.days.by_date(day)
            assert current is not None  # noqa: S101 - read just above
            if action.kind is ActionKind.TODO:
                await self._todos.add(action.title, tomorrow, action.priority)
            else:
                goal = Goal.create(
                    title=action.title,
                    period=Period.containing(action.period, tomorrow),
                    kind=GoalKind.COUNTER if action.target else GoalKind.CHECKBOX,
                    target=action.target,
                    at=now,
                )
                await uow.goals.add(goal)
            current.accept(suggestion_id, _made_label(action.kind, action.period, tomorrow), now)
            await uow.days.save(current)
            await uow.commit()
        return current


class DismissSuggestionHandler(_CoachService):
    async def __call__(self, raw_date: str, suggestion_id: str) -> DailyReview:
        day = self._parse(raw_date, self._today().date)
        async with self._uow() as uow:
            review = await uow.days.by_date(day)
            if review is None:
                raise NotFound(f"no daily review for {day}")
            review.dismiss(suggestion_id, self._clock.now())
            await uow.days.save(review)
            await uow.commit()
        return review


__all__ = [
    "AcceptSuggestionHandler",
    "CoachRunFinishedHandler",
    "DismissSuggestionHandler",
    "RunCoachHandler",
    "runs_left",
]
