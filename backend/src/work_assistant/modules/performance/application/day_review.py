"""The daily review's use cases: read a day, write reflections, choose, close, reopen,
History (F6 PRF-FR-10..15; M4-D3, D9, D10; P4, P5; S4.2)."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

from work_assistant.modules.performance.application import day_snapshot
from work_assistant.modules.performance.application.coach import _CoachService, runs_left
from work_assistant.modules.performance.application.days import (
    RUN_KIND,
    AfterClose,
    Applied,
    DaySummary,
    DayView,
    HistoryMonth,
    HistoryRow,
    TodoItem,
)
from work_assistant.modules.performance.application.ports import (
    GitHubUnavailable,
    PerformanceUnitOfWork,
)
from work_assistant.modules.performance.domain.coach import CoachStatus, SuggestionState
from work_assistant.modules.performance.domain.day import (
    ChoiceKind,
    DailyReview,
    DayStatus,
    TodoChoice,
    TopItem,
    WorkDay,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue, NotFound


class GetDayHandler(_CoachService):
    async def __call__(self, raw_date: str, *, fresh_github: bool = False) -> DayView:
        day, review = await self._load(raw_date)
        if review is not None and review.status is DayStatus.OPEN:
            review = await self._settle_stale(review)
            if review.coach.runs == 0 and review.coach.status is CoachStatus.IDLE:
                # Suggestions come when I first open an open day's review (C4).
                review = await self._coach(day)
        return await self._view(day, review, fresh_github=fresh_github)

    async def _load(self, raw_date: str) -> tuple[date, DailyReview | None]:
        today = self._today().date
        day = self._parse(raw_date, today)
        if day == today:
            return day, await self._ensure(day)
        async with self._uow() as uow:
            return day, await uow.days.by_date(day)

    async def _view(
        self, day: date, review: DailyReview | None, *, fresh_github: bool = False
    ) -> DayView:
        work_day = self._work_day(day)
        tomorrow = day + timedelta(days=1)
        if review is None:
            summary = await self._summary(work_day, None, fresh_github=fresh_github)
            return DayView(day, work_day.start, work_day.end, "none", None, [], summary)
        applied: Applied | None = None
        after: AfterClose | None = None
        if review.status is DayStatus.CLOSED and review.closing is not None:
            summary, applied = day_snapshot.from_json(review.closing)
            after = await self._after_close(work_day, review, fresh_github=fresh_github)
        else:
            summary = await self._summary(work_day, review, fresh_github=fresh_github)
        async with self._uow() as uow:
            next_closed = await uow.days.closed_after(day)
        unfinished = {t.id for t in summary.todos.unfinished}
        return DayView(
            date=day,
            start=work_day.start,
            end=work_day.end,
            status=review.status.value,
            planned_at=review.planned_at,
            planned=list(review.planned),
            summary=summary,
            version=review.version,
            went_well=review.went_well,
            blockers=review.blockers,
            energy=review.energy,
            top3=list(review.top3),
            choices={i: c for i, c in review.choices.items() if i in unfinished},
            tomorrow=tomorrow,
            closed_at=review.closed_at,
            reopened_at=review.reopened_at,
            can_reopen=review.status is DayStatus.CLOSED and not next_closed,
            applied=applied,
            after_close=after,
            facts=list(review.facts),
            suggestions=list(review.suggestions),
            coach=review.coach,
            coach_runs_left=runs_left(review) if review.status is DayStatus.OPEN else 0,
        )

    async def _after_close(
        self,
        day: WorkDay,
        review: DailyReview,
        *,
        fresh_github: bool = False,
        with_github: bool = True,
    ) -> AfterClose:
        closed = review.closed_at
        if closed is None or closed >= day.end:
            return AfterClose([], [], [], 0)
        todos = await self._todos.completed_between(closed, day.end)
        runs = await self._activity.entries(closed, day.end, (RUN_KIND,))
        merged, reviews = [], []
        if with_github:
            try:
                rows = await self._github.read(day.start, day.end, fresh=fresh_github)
            except GitHubUnavailable:
                pass
            else:
                merged = [p for p in rows.merged if p.at > closed]
                reviews = [r for r in rows.reviews if r.at > closed]
        return AfterClose(
            todos_done=[TodoItem.of(t, done=True) for t in todos],
            merged=merged,
            reviews=reviews,
            runs=len(runs),
        )


@dataclass(frozen=True)
class EditDay:
    date: str
    went_well: str | None = None
    blockers: str | None = None
    energy: int | None = None
    clear_energy: bool = False
    top3: list[TopItem] | None = None
    expected_version: int | None = None


class EditDayHandler(GetDayHandler):
    """Reflections, energy and tomorrow's top 3, saved as I type (M4-D9)."""

    async def __call__(self, cmd: EditDay) -> DayView:  # type: ignore[override]
        day, _ = await self._load(cmd.date)
        async with self._uow() as uow:
            review = await self._require(uow, day)
            review.edit(
                at=self._clock.now(),
                went_well=cmd.went_well,
                blockers=cmd.blockers,
                energy=cmd.energy,
                clear_energy=cmd.clear_energy,
                top3=cmd.top3,
            )
            await uow.days.save(review, expected_version=cmd.expected_version)
            await uow.commit()
        return await self._view(day, review)

    @staticmethod
    async def _require(uow: PerformanceUnitOfWork, day: date) -> DailyReview:
        review = await uow.days.by_date(day)
        if review is None:
            raise NotFound(f"no daily review for {day}")
        return review


class ChooseTodoHandler(EditDayHandler):
    """What happens to an unfinished todo when I close the day (M4-D3)."""

    async def __call__(  # type: ignore[override]
        self, raw_date: str, todo_id: str, choice: TodoChoice
    ) -> DayView:
        day, _ = await self._load(raw_date)
        if choice.kind is ChoiceKind.RESCHEDULE and choice.due and choice.due <= day:
            raise InvalidValue("reschedule to a day after this one")
        async with self._uow() as uow:
            review = await self._require(uow, day)
            review.choose(todo_id, choice, self._clock.now())
            await uow.days.save(review)
            await uow.commit()
        return await self._view(day, review)


class CloseDayHandler(EditDayHandler):
    """Applies the todo choices and the typed top-3 items, then keeps the summary (P5)."""

    async def __call__(self, raw_date: str) -> DayView:  # type: ignore[override]
        day, _ = await self._load(raw_date)
        tomorrow = day + timedelta(days=1)
        async with self._uow() as uow:
            review = await self._require(uow, day)
        if review.status is not DayStatus.OPEN:
            raise InvalidValue(f"the day {day} is {review.status}")
        summary = await self._summary(self._work_day(day), review)
        applied = await self._apply(review, summary, tomorrow)
        async with self._uow() as uow:
            current = await self._require(uow, day)
            current.top3 = review.top3  # the typed items now have their todos
            current.close(
                day_snapshot.to_json(summary, applied),
                todos_done=summary.todos.done_of_planned,
                todos_added_done=summary.todos.added_done,
                todos_planned=summary.todos.planned,
                prs_merged=summary.stats.prs_merged,
                at=self._clock.now(),
            )
            await uow.days.save(current)
            await uow.commit()
        return await self._view(day, current)

    async def _apply(self, review: DailyReview, summary: DaySummary, tomorrow: date) -> Applied:
        moves: list[str] = []
        drops: list[str] = []
        reschedules: dict[date, list[str]] = {}
        for todo in summary.todos.unfinished:
            choice = review.choice_for(todo.id)
            if choice.kind is ChoiceKind.DROP:
                drops.append(todo.id)
            elif choice.kind is ChoiceKind.RESCHEDULE and choice.due:
                reschedules.setdefault(choice.due, []).append(todo.id)
            else:
                moves.append(todo.id)
        skipped = 0
        moved = await self._todos.reschedule(moves, tomorrow) if moves else None
        dropped = await self._todos.drop(drops) if drops else None
        rescheduled = 0
        for due, ids in reschedules.items():
            changes = await self._todos.reschedule(ids, due)
            rescheduled += len(changes.changed)
            skipped += len(changes.skipped)
        skipped += len(moved.skipped) if moved else 0
        skipped += len(dropped.skipped) if dropped else 0
        created = 0
        top3: list[TopItem] = []
        for item in review.top3:
            if item.todo_id is None:
                created_todo = await self._todos.add(item.title, tomorrow)
                top3.append(TopItem(item.title, created_todo.id))
                created += 1
            else:
                top3.append(item)
        review.top3 = tuple(top3)
        # Tomorrow's Today list shows them first with a "Top 3" mark (P4, M4-D12).
        pinned = [t.todo_id for t in top3 if t.todo_id]
        if pinned:
            await self._todos.pin(pinned, tomorrow)
        return Applied(
            moved_tomorrow=len(moved.changed) if moved else 0,
            rescheduled=rescheduled,
            dropped=len(dropped.changed) if dropped else 0,
            skipped=skipped,
            top3_created=created,
        )


class ReopenDayHandler(EditDayHandler):
    """Closed → open until the next day closes (P5); todos already moved stay moved."""

    async def __call__(self, raw_date: str) -> DayView:  # type: ignore[override]
        day, _ = await self._load(raw_date)
        async with self._uow() as uow:
            review = await self._require(uow, day)
            review.reopen(self._clock.now(), next_day_closed=await uow.days.closed_after(day))
            await uow.days.save(review)
            await uow.commit()
        return await self._view(day, review)


class ListDaysHandler(GetDayHandler):
    """History by month (PRF-FR-15): closed days from their snapshot, others live without
    GitHub (it would mean several searches per day)."""

    async def __call__(self, raw_month: str) -> HistoryMonth:  # type: ignore[override]
        first = self._month(raw_month)
        last = first.replace(day=monthrange(first.year, first.month)[1])
        async with self._uow() as uow:
            reviews = await uow.days.in_range(first, last)
        rows = [await self._row(r) for r in reviews]
        with_plan = [r for r in rows if r.todos_planned]
        energies = [r.energy for r in rows if r.energy is not None]
        return HistoryMonth(
            month=first,
            rows=rows,
            days_closed=sum(r.status == DayStatus.CLOSED for r in rows),
            days_skipped=sum(r.status == DayStatus.SKIPPED for r in rows),
            planned_done_pct=(
                round(
                    100
                    * sum(r.todos_done_of_planned for r in with_plan)
                    / sum(r.todos_planned for r in with_plan)
                )
                if with_plan
                else None
            ),
            energy_avg=round(sum(energies) / len(energies), 1) if energies else None,
        )

    def _month(self, raw: str) -> date:
        try:
            first = date.fromisoformat(f"{raw}-01")
        except ValueError:
            raise InvalidValue(f"{raw!r} is not a month like 2026-12") from None
        if first > self._today().date:
            raise InvalidValue(f"{raw} hasn't started yet")
        return first

    async def _row(self, review: DailyReview) -> HistoryRow:
        work_day = self._work_day(review.date)
        after = 0
        if review.status is DayStatus.CLOSED and review.closing is not None:
            summary, _ = day_snapshot.from_json(review.closing)
            after = (await self._after_close(work_day, review, with_github=False)).count
        else:
            summary = await self._summary(
                work_day, review, with_github=review.date == self._today().date
            )
        stats = summary.stats
        return HistoryRow(
            date=review.date,
            status=review.status.value,
            todos_done_of_planned=stats.todos_done_of_planned,
            todos_planned=stats.todos_planned,
            todos_added=stats.todos_added,
            prs_merged=stats.prs_merged,
            reviews=stats.reviews,
            energy=review.energy,
            went_well=review.went_well.strip().splitlines()[0] if review.went_well.strip() else "",
            after_close=after,
            suggestions_added=sum(s.state is SuggestionState.ADDED for s in review.suggestions),
            suggestions_shown=len(review.suggestions),
        )


__all__ = [
    "ChooseTodoHandler",
    "CloseDayHandler",
    "EditDay",
    "EditDayHandler",
    "GetDayHandler",
    "ListDaysHandler",
    "ReopenDayHandler",
]
