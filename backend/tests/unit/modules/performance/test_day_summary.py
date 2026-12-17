"""The day summary from its sources (F6 PRF-FR-11, M4-D4, M4-D7, S4.1)."""

from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from types import TracebackType
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from work_assistant.modules.performance.application.day_review import GetDayHandler
from work_assistant.modules.performance.application.days import (
    DayConfig,
    OpenDayHandler,
    _DayService,
)
from work_assistant.modules.performance.application.ports import (
    ActivityRow,
    GitHubDayRows,
    GitHubUnavailable,
    PullRequestRow,
    ReviewRequestRow,
    ReviewRow,
    TodoChanges,
    TodoRow,
)
from work_assistant.modules.performance.domain.day import DailyReview
from work_assistant.modules.performance.domain.goal import Goal, GoalId, GoalKind
from work_assistant.modules.performance.domain.reminder import Reminder
from work_assistant.shared_kernel.domain.errors import ConcurrencyConflict, InvalidValue
from work_assistant.shared_kernel.domain.values import Period, PeriodKind

TZ = ZoneInfo("America/Sao_Paulo")
NOW = datetime(2026, 12, 16, 18, 0, tzinfo=TZ)  # Wednesday 18:00
TODAY = date(2026, 12, 16)


class Clock:
    def __init__(self, now: datetime = NOW) -> None:
        self.at = now

    def now(self) -> datetime:
        return self.at.astimezone(UTC)

    def user_timezone(self) -> ZoneInfo:
        return TZ

    def today(self) -> date:
        return self.at.date()


class Days:
    def __init__(self, store: dict[date, DailyReview]) -> None:
        self.store = store
        self.conflict_once = False

    async def add(self, review: DailyReview) -> None:
        if self.conflict_once or review.date in self.store:
            self.conflict_once = False
            self.store.setdefault(review.date, review)
            raise ConcurrencyConflict("exists")
        review.version = 1
        self.store[review.date] = review

    async def by_date(self, day: date) -> DailyReview | None:
        return self.store.get(day)

    async def by_id(self, review_id: str) -> DailyReview | None:
        return next((r for r in self.store.values() if str(r.id) == review_id), None)

    async def in_range(self, first: date, last: date) -> list[DailyReview]:
        return sorted(
            (r for d, r in self.store.items() if first <= d <= last),
            key=lambda r: r.date,
            reverse=True,
        )

    async def closed_after(self, day: date) -> bool:
        return any(d > day and r.status.value == "closed" for d, r in self.store.items())

    async def save(self, review: DailyReview, *, expected_version: int | None = None) -> None:
        self.store[review.date] = review


class Goals:
    def __init__(self, goals: list[Goal]) -> None:
        self.goals = goals

    async def active_in(self, periods: list[Period]) -> list[Goal]:
        return [g for g in self.goals if g.period in periods and not g.is_archived]

    async def get(self, goal_id: GoalId) -> Goal:
        return next(g for g in self.goals if g.id == goal_id)

    async def add(self, goal: Goal) -> None:
        self.goals.append(goal)

    async def save(self, goal: Goal, *, expected_version: int | None = None) -> None:
        return None


class Reminders:
    def __init__(self) -> None:
        self.item: Reminder | None = None

    async def get(self) -> Reminder | None:
        return self.item

    async def add(self, reminder: Reminder) -> None:
        reminder.version = 1
        self.item = reminder

    async def save(self, reminder: Reminder) -> None:
        if reminder.pending_events:
            reminder.version += 1
        reminder.pull_events()


class Uow:
    def __init__(self, world: "World") -> None:
        self.days = world.days
        self.goals = world.goals
        self.reminder = world.reminder

    async def __aenter__(self) -> "Uow":
        return self

    async def __aexit__(
        self, t: type[BaseException] | None, e: BaseException | None, tb: TracebackType | None
    ) -> None:
        return None

    async def commit(self) -> None:
        return None


def todo(
    i: str, *, created: datetime = NOW - timedelta(days=1), done: datetime | None = None
) -> TodoRow:
    return TodoRow(i, f"todo {i}", "none", TODAY, created, done)


class Todos:
    def __init__(self) -> None:
        self.today: list[TodoRow] = []
        self.done: list[TodoRow] = []
        self.created: list[TodoRow] = []
        self.rescheduled: list[tuple[list[str], date]] = []
        self.dropped: list[str] = []
        self.added: list[TodoRow] = []
        self.pinned: list[tuple[list[str], date]] = []

    async def today_list(self, day: date) -> list[TodoRow]:
        return list(self.today)

    async def completed_between(self, start: datetime, end: datetime) -> list[TodoRow]:
        return [t for t in self.done if t.completed_at and start <= t.completed_at < end]

    async def created_between(self, start: datetime, end: datetime) -> list[TodoRow]:
        return [t for t in self.created if start <= t.created_at < end]

    async def reschedule(self, ids: Sequence[str], due: date) -> TodoChanges:
        self.rescheduled.append((list(ids), due))
        return TodoChanges([i for i in ids if i != "gone"], [i for i in ids if i == "gone"])

    async def drop(self, ids: Sequence[str]) -> TodoChanges:
        self.dropped.extend(ids)
        return TodoChanges(list(ids), [])

    async def add(self, title: str, due: date, priority: str = "medium") -> TodoRow:
        row = TodoRow(f"new-{len(self.added)}", title, priority, due, NOW, None)
        self.added.append(row)
        return row

    async def pin(self, ids: Sequence[str], day: date) -> TodoChanges:
        self.pinned.append((list(ids), day))
        return TodoChanges(list(ids), [])


class Activity:
    def __init__(self) -> None:
        self.rows: list[ActivityRow] = []
        self.asked: list[tuple[datetime, datetime]] = []

    async def entries(
        self, start: datetime, end: datetime, kinds: Sequence[str]
    ) -> list[ActivityRow]:
        self.asked.append((start, end))
        return [r for r in self.rows if r.kind in kinds]


class GitHub:
    def __init__(self) -> None:
        self.rows: GitHubDayRows | None = None
        self.fresh: list[bool] = []
        self.requests: list[ReviewRequestRow] = []

    async def review_requests(self) -> list[ReviewRequestRow]:
        return list(self.requests)

    async def read(self, start: datetime, end: datetime, *, fresh: bool = False) -> GitHubDayRows:
        self.fresh.append(fresh)
        if self.rows is None:
            raise GitHubUnavailable("gh isn't logged in to GitHub: run `gh auth login`")
        return self.rows


class Runs:
    async def reason(self, run_id: str) -> str | None:
        return "Postgres didn't start"


class World:
    def __init__(self) -> None:
        self.clock = Clock()
        self.days = Days({})
        self.goals = Goals([])
        self.reminder = Reminders()
        self.todos = Todos()
        self.activity = Activity()
        self.github = GitHub()

    def uow(self) -> Uow:
        return Uow(self)

    def get(self) -> GetDayHandler:
        return self.handler(GetDayHandler)

    def handler[H: _DayService](self, cls: type[H]) -> H:
        return cls(
            uow=self.uow,  # type: ignore[arg-type]
            clock=self.clock,
            config=DayConfig(time(4, 0)),
            todos=self.todos,
            activity=self.activity,
            github=self.github,
            runs=Runs(),
        )

    def open(self) -> OpenDayHandler:
        return OpenDayHandler(self.uow, self.clock, DayConfig(time(4, 0)), self.todos)  # type: ignore[arg-type]


def entry(kind: str, item: str, summary: str, **metadata: Any) -> ActivityRow:
    module = kind.split(".", maxsplit=1)[0]
    return ActivityRow(kind, module, "x", item, summary, metadata, NOW)


@pytest.fixture
def world() -> World:
    return World()


async def test_m4_d7_open_day_takes_the_today_list_once(world: World) -> None:
    world.todos.today = [todo("a"), todo("b")]
    await world.open()()
    world.todos.today = [todo("a"), todo("b"), todo("c")]
    await world.open()()  # the job again: the snapshot stays
    assert [p.todo_id for p in world.days.store[TODAY].planned] == ["a", "b"]


async def test_two_openings_at_once_keep_one_record(world: World) -> None:
    world.days.conflict_once = True
    await world.open()()
    assert list(world.days.store) == [TODAY]


async def test_before_4am_the_day_is_yesterday(world: World) -> None:
    world.clock.at = datetime(2026, 12, 17, 2, 0, tzinfo=TZ)
    view = await world.get()("today")
    assert view.date == TODAY
    assert view.start == datetime(2026, 12, 16, 4, 0, tzinfo=TZ)


async def test_prf_fr_11_todos_planned_done_added_and_unfinished(world: World) -> None:
    done = NOW - timedelta(hours=2)
    world.todos.today = [todo("a"), todo("b"), todo("c")]
    await world.open()()
    world.todos.done = [
        todo("a", done=done),
        todo("n1", created=NOW - timedelta(hours=3), done=done),
    ]
    world.todos.created = [
        todo("n1", created=NOW - timedelta(hours=3)),
        todo("n2", created=NOW - timedelta(hours=1)),
    ]
    world.todos.today = [todo("b"), todo("c"), todo("n2")]

    view = await world.get()("today")

    t = view.summary.todos
    assert (t.planned, t.done_of_planned, t.added_done, t.done_total) == (3, 1, 1, 2)
    assert [(a.id, a.done) for a in t.added] == [("n1", True), ("n2", False)]
    assert [u.id for u in t.unfinished] == ["b", "c", "n2"]
    s = view.summary.stats
    assert (s.todos_done_of_planned, s.todos_planned, s.todos_added) == (1, 3, 2)
    assert view.status == "open"
    assert view.planned_at is not None


async def test_goals_tasks_and_agents(world: World) -> None:
    day = Period.containing(PeriodKind.DAY, TODAY)
    hit = Goal.create(title="Review 3 PRs", period=day, kind=GoalKind.COUNTER, target=3, at=NOW)
    hit.set_progress(3, NOW)
    missed = Goal.create(
        title="Ship step 2", period=day, kind=GoalKind.CHECKBOX, target=None, at=NOW
    )
    world.goals.goals = [hit, missed]
    world.activity.rows = [
        entry("tasks.plan_approved", "task1", "Plan approved: CET-88"),
        entry("tasks.pull_request_opened", "task2", "Draft PR #412 opened", url="https://gh/412"),
        entry("tasks.step_finished", "task1", "Step 1 finished: CET-88"),
        entry(
            "agents.run_finished",
            "run1",
            "Agent run finished: x",
            status="succeeded",
            cost_usd=1.25,
        ),
        entry("agents.run_finished", "run2", "Agent run failed: y", status="failed", cost_usd=0.5),
        entry("performance.goal_achieved", "g", "Achieved week goal: Merge 3", period="week"),
        entry("performance.goal_achieved", "g2", "Achieved day goal: Review 3 PRs", period="day"),
    ]

    summary = (await world.get()("today")).summary

    assert [(g.title, g.achieved) for g in summary.goals.day] == [
        ("Review 3 PRs", True),
        ("Ship step 2", False),
    ]
    assert summary.goals.achieved_longer == ["Achieved week goal: Merge 3"]
    assert [(g.task_id, len(g.entries)) for g in summary.tasks] == [("task1", 2), ("task2", 1)]
    assert summary.tasks[1].entries[0].url == "https://gh/412"
    assert (summary.agents.runs, summary.agents.cost_usd) == (2, 1.75)
    (failed,) = summary.agents.failed
    assert (failed.run_id, failed.reason) == ("run2", "Postgres didn't start")
    assert (summary.stats.goals_hit, summary.stats.goals_total, summary.stats.agent_failed) == (
        1,
        2,
        1,
    )
    start, end = world.activity.asked[0]
    assert (start, end) == (
        datetime(2026, 12, 16, 7, tzinfo=UTC),
        datetime(2026, 12, 17, 7, tzinfo=UTC),
    )


async def test_m4_d4_github_section_and_its_failure(world: World) -> None:
    pr = PullRequestRow("goshippo/rating", 412, "Cache keys", "https://gh/412", NOW)
    review = ReviewRow(
        "goshippo/webhooks", 405, "Retries", "https://gh/405", "ana", ("APPROVED",), NOW
    )
    world.github.rows = GitHubDayRows([pr], [pr], [review], NOW)
    summary = (await world.get()("today")).summary
    assert summary.github.status == "ok"
    assert (summary.stats.prs_merged, summary.stats.prs_opened, summary.stats.reviews) == (1, 1, 1)

    world.github.rows = None
    view = await world.get()("today", fresh_github=True)
    assert view.summary.github.status == "unavailable"
    assert "gh auth login" in (view.summary.github.reason or "")
    assert view.summary.stats.prs_merged is None
    assert view.summary.todos.planned == 0  # the rest still answers
    assert world.github.fresh[0] is False
    assert world.github.fresh[-1] is True


async def test_past_future_and_bad_dates(world: World) -> None:
    past = await world.get()("2026-12-10")
    assert (past.status, past.planned) == ("none", [])
    assert TODAY not in world.days.store
    assert date(2026, 12, 10) not in world.days.store
    with pytest.raises(InvalidValue, match="hasn't started"):
        await world.get()("2026-12-17")
    with pytest.raises(InvalidValue, match="not a date"):
        await world.get()("yesterday")
