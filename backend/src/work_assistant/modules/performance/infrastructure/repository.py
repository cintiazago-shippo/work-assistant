"""SQLAlchemy and facade adapters for the performance ports."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import RowMapping, Select, insert, select, tuple_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from work_assistant.modules.performance.application.ports import (
    DailyReviewRepository,
    GoalRepository,
    ReminderRepository,
)
from work_assistant.modules.performance.domain.coach import (
    ActionKind,
    CoachSource,
    CoachState,
    CoachStatus,
    Fact,
    FactKind,
    Suggestion,
    SuggestionAction,
    SuggestionState,
)
from work_assistant.modules.performance.domain.day import (
    ChoiceKind,
    DailyReview,
    DailyReviewId,
    DayStatus,
    PlannedTodo,
    TodoChoice,
    TopItem,
)
from work_assistant.modules.performance.domain.goal import (
    Goal,
    GoalId,
    GoalKind,
    GoalStatus,
)
from work_assistant.modules.performance.domain.progress import TODO_KINDS, count_closed_todos
from work_assistant.modules.performance.domain.reminder import Reminder, ReminderId
from work_assistant.modules.performance.infrastructure.tables import (
    daily_reviews,
    goals,
    reminder,
)
from work_assistant.platform.activity.api import ACTIVITY_QUERIES
from work_assistant.shared_kernel.application.facades import FacadeRegistry
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, InvalidValue, NotFound
from work_assistant.shared_kernel.domain.values import Period, PeriodKind
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork

_ACTIVE = goals.c.status == GoalStatus.ACTIVE.value


class SqlGoalRepository:
    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, goal: Goal) -> None:
        goal.version = 1
        await self._session.execute(insert(goals).values(id=goal.id.value, **_columns(goal)))
        self._uow.track(goal)

    async def get(self, goal_id: GoalId) -> Goal:
        row = (
            (await self._session.execute(select(goals).where(goals.c.id == goal_id.value)))
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise NotFound(f"goal {goal_id} not found")
        return self._track(_to_domain(row))

    async def save(self, goal: Goal, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != goal.version:
            raise ConcurrencyConflict(
                f"goal {goal.id} is at version {goal.version}, not {expected_version}"
            )
        if not goal.pending_events:
            return
        result = await self._session.execute(
            update(goals)
            .where(goals.c.id == goal.id.value, goals.c.version == goal.version)
            .values(**{**_columns(goal), "version": goal.version + 1})
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"goal {goal.id} was changed concurrently")
        goal.version += 1

    async def active_in(self, periods: list[Period]) -> list[Goal]:
        if not periods:
            return []
        keys = [(p.kind.value, p.start) for p in periods]
        query = select(goals).where(
            _ACTIVE, tuple_(goals.c.period_kind, goals.c.period_start).in_(keys)
        )
        return await self._all(query.order_by(goals.c.created_at, goals.c.id))

    async def active_containing(self, day: date, kind: GoalKind) -> list[Goal]:
        query = select(goals).where(
            _ACTIVE,
            goals.c.kind == kind.value,
            goals.c.period_start <= day,
            goals.c.period_end >= day,
        )
        return await self._all(query.order_by(goals.c.created_at, goals.c.id))

    async def _all(self, query: Select[Any]) -> list[Goal]:
        rows = (await self._session.execute(query)).mappings()
        return [self._track(_to_domain(row)) for row in rows]

    def _track(self, goal: Goal) -> Goal:
        self._uow.track(goal)
        return goal


def _columns(goal: Goal) -> dict[str, Any]:
    return {
        "title": goal.title,
        "period_kind": goal.period.kind.value,
        "period_start": goal.period.start,
        "period_end": goal.period.end,
        "kind": goal.kind.value,
        "target": goal.target,
        "progress": goal.progress,
        "parent_id": goal.parent_id.value if goal.parent_id else None,
        "status": goal.status.value,
        "created_at": goal.created_at,
        "version": goal.version,
    }


def _to_domain(row: RowMapping) -> Goal:
    return Goal(
        GoalId(row["id"]),
        title=row["title"],
        period=Period.containing(PeriodKind(row["period_kind"]), row["period_start"]),
        kind=GoalKind(row["kind"]),
        target=row["target"],
        progress=row["progress"],
        parent_id=GoalId(row["parent_id"]) if row["parent_id"] else None,
        status=GoalStatus(row["status"]),
        created_at=row["created_at"],
        version=row["version"],
    )


class SqlDailyReviewRepository:
    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def add(self, review: DailyReview) -> None:
        review.version = 1
        try:
            async with self._session.begin_nested():
                await self._session.execute(
                    insert(daily_reviews).values(id=review.id.value, **_day_columns(review))
                )
        except IntegrityError:
            raise ConcurrencyConflict(f"{review.date} already has a daily review") from None
        self._uow.track(review)

    async def by_id(self, review_id: str) -> DailyReview | None:
        try:
            parsed = DailyReviewId.parse(review_id)
        except InvalidValue:
            return None
        row = (
            (
                await self._session.execute(
                    select(daily_reviews).where(daily_reviews.c.id == parsed.value)
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        review = _day_to_domain(row)
        self._uow.track(review)
        return review

    async def by_date(self, day: date) -> DailyReview | None:
        row = (
            (await self._session.execute(select(daily_reviews).where(daily_reviews.c.date == day)))
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        review = _day_to_domain(row)
        self._uow.track(review)
        return review

    async def in_range(self, first: date, last: date) -> list[DailyReview]:
        query = (
            select(daily_reviews)
            .where(daily_reviews.c.date >= first, daily_reviews.c.date <= last)
            .order_by(daily_reviews.c.date.desc())
        )
        rows = (await self._session.execute(query)).mappings().all()
        return [_day_to_domain(r) for r in rows]

    async def closed_after(self, day: date) -> bool:
        query = select(daily_reviews.c.id).where(
            daily_reviews.c.date > day, daily_reviews.c.status == DayStatus.CLOSED.value
        )
        return (await self._session.execute(query.limit(1))).first() is not None

    async def save(self, review: DailyReview, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != review.version:
            raise ConcurrencyConflict(
                f"daily review {review.date} is at version {review.version}, not {expected_version}"
            )
        if not review.pending_events:
            return
        result = await self._session.execute(
            update(daily_reviews)
            .where(daily_reviews.c.id == review.id.value, daily_reviews.c.version == review.version)
            .values(**{**_day_columns(review), "version": review.version + 1})
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict(f"daily review {review.date} was changed concurrently")
        review.version += 1


def _day_columns(review: DailyReview) -> dict[str, Any]:
    return {
        "date": review.date,
        "status": review.status.value,
        "opened_at": review.opened_at,
        "planned": [
            {"todo_id": p.todo_id, "title": p.title, "priority": p.priority} for p in review.planned
        ],
        "planned_at": review.planned_at,
        "went_well": review.went_well,
        "blockers": review.blockers,
        "energy": review.energy,
        "top3": [{"title": t.title, "todo_id": t.todo_id} for t in review.top3],
        "choices": {
            todo_id: {"kind": c.kind.value, "due": c.due.isoformat() if c.due else None}
            for todo_id, c in review.choices.items()
        },
        "closed_at": review.closed_at,
        "closing": review.closing,
        "reopened_at": review.reopened_at,
        "facts": [
            {
                "id": f.id,
                "kind": f.kind.value,
                "text": f.text,
                "chips": list(f.chips),
                "weight": f.weight,
            }
            for f in review.facts
        ],
        "suggestions": [_suggestion_json(x) for x in review.suggestions],
        "coach": _coach_json(review.coach),
        "started_at": review.started_at,
        "version": review.version,
    }


def _suggestion_json(s: Suggestion) -> dict[str, Any]:
    a = s.action
    return {
        "id": s.id,
        "title": s.title,
        "why": s.why,
        "facts": list(s.fact_ids),
        "state": s.state.value,
        "made": s.made,
        "action": {
            "kind": a.kind.value,
            "title": a.title,
            "priority": a.priority,
            "period": a.period.value,
            "target": a.target,
        },
    }


def _suggestion(raw: dict[str, Any]) -> Suggestion:
    a = raw["action"]
    return Suggestion(
        raw["id"],
        raw["title"],
        raw["why"],
        tuple(raw["facts"]),
        SuggestionAction(
            ActionKind(a["kind"]),
            a["title"],
            priority=a["priority"],
            period=PeriodKind(a["period"]),
            target=a["target"],
        ),
        SuggestionState(raw["state"]),
        raw.get("made"),
    )


def _coach_json(c: CoachState) -> dict[str, Any]:
    return {
        "status": c.status.value,
        "source": c.source.value if c.source else None,
        "run_id": c.run_id,
        "runs": c.runs,
        "cost_usd": c.cost_usd,
        "started_at": c.started_at.isoformat() if c.started_at else None,
        "note": c.note,
    }


def _coach(raw: dict[str, Any]) -> CoachState:
    if not raw:
        return CoachState()
    return CoachState(
        CoachStatus(raw["status"]),
        CoachSource(raw["source"]) if raw.get("source") else None,
        raw.get("run_id"),
        raw.get("runs", 0),
        raw.get("cost_usd", 0.0),
        datetime.fromisoformat(raw["started_at"]) if raw.get("started_at") else None,
        raw.get("note"),
    )


def _day_to_domain(row: RowMapping) -> DailyReview:
    return DailyReview(
        DailyReviewId(row["id"]),
        date=row["date"],
        status=DayStatus(row["status"]),
        opened_at=row["opened_at"],
        planned=tuple(PlannedTodo(p["todo_id"], p["title"], p["priority"]) for p in row["planned"]),
        planned_at=row["planned_at"],
        went_well=row["went_well"],
        blockers=row["blockers"],
        energy=row["energy"],
        top3=tuple(TopItem(t["title"], t.get("todo_id")) for t in row["top3"]),
        choices={
            todo_id: TodoChoice(
                ChoiceKind(c["kind"]), date.fromisoformat(c["due"]) if c.get("due") else None
            )
            for todo_id, c in row["choices"].items()
        },
        closed_at=row["closed_at"],
        closing=row["closing"],
        reopened_at=row["reopened_at"],
        facts=tuple(
            Fact(f["id"], FactKind(f["kind"]), f["text"], tuple(f["chips"]), f["weight"])
            for f in row["facts"]
        ),
        suggestions=tuple(_suggestion(x) for x in row["suggestions"]),
        coach=_coach(row["coach"]),
        started_at=row["started_at"],
        version=row["version"],
    )


class SqlReminderRepository:
    def __init__(self, session: AsyncSession, uow: SqlAlchemyUnitOfWork) -> None:
        self._session = session
        self._uow = uow

    async def get(self) -> Reminder | None:
        row = (await self._session.execute(select(reminder).limit(1))).mappings().one_or_none()
        if row is None:
            return None
        found = Reminder(
            ReminderId(row["id"]),
            enabled=row["enabled"],
            at=row["at"],
            weekdays=frozenset(int(d) for d in row["weekdays"].split(",") if d),
            answered_at=row["answered_at"],
            last_shown_on=row["last_shown_on"],
            version=row["version"],
        )
        self._uow.track(found)
        return found

    async def add(self, item: Reminder) -> None:
        item.version = 1
        try:
            async with self._session.begin_nested():
                await self._session.execute(
                    insert(reminder).values(id=item.id.value, **_reminder_columns(item))
                )
        except IntegrityError:  # pragma: no cover - one row by construction
            raise ConcurrencyConflict("the reminder was created concurrently") from None
        self._uow.track(item)

    async def save(self, item: Reminder) -> None:
        if not item.pending_events:
            return
        result = await self._session.execute(
            update(reminder)
            .where(reminder.c.id == item.id.value, reminder.c.version == item.version)
            .values(**{**_reminder_columns(item), "version": item.version + 1})
        )
        if result.rowcount != 1:  # type: ignore[attr-defined]
            raise ConcurrencyConflict("the reminder was changed concurrently")
        item.version += 1


def _reminder_columns(item: Reminder) -> dict[str, Any]:
    return {
        "enabled": item.enabled,
        "at": item.at,
        "weekdays": ",".join(str(d) for d in sorted(item.weekdays)),
        "answered_at": item.answered_at,
        "last_shown_on": item.last_shown_on,
        "version": item.version,
    }


class SqlPerformanceUnitOfWork(SqlAlchemyUnitOfWork):
    """Implements ``PerformanceUnitOfWork``."""

    def __init__(self, db: Database, registry: EventRegistry, on_committed: Any = None) -> None:
        super().__init__(db, registry, on_committed)

    @property
    def goals(self) -> GoalRepository:
        return SqlGoalRepository(self.session, self)

    @property
    def days(self) -> DailyReviewRepository:
        return SqlDailyReviewRepository(self.session, self)

    @property
    def reminder(self) -> ReminderRepository:
        return SqlReminderRepository(self.session, self)


class ActivityTodoCompletions:
    """Implements ``TodoCompletions`` with the activity log's facade (resolved when used)."""

    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades

    async def closed_todos(self, start: datetime, end: datetime) -> int:
        entries = await self._facades.get(ACTIVITY_QUERIES).entries(
            start=start, end=end, kinds=TODO_KINDS
        )
        return count_closed_todos((e.kind, e.item.id) for e in entries)
