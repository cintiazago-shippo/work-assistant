"""Adapters for the day summary's sources (S4.1): other modules' facades, resolved when used."""

import time
from collections.abc import Sequence
from datetime import UTC, date, datetime

from work_assistant.modules.performance.application.ports import (
    ActivityRow,
    CoachRunResult,
    CoachUnavailable,
    GitHubDayRows,
    GitHubUnavailable,
    PullRequestRow,
    ReviewRequestRow,
    ReviewRow,
    TodoChanges,
    TodoRow,
)
from work_assistant.modules.todos.api import TODO_COMMANDS, TODOS, AppliedChanges, TodoView
from work_assistant.platform.activity.api import ACTIVITY_QUERIES
from work_assistant.platform.agents.api import AGENT_RUN, AGENT_RUNS, StartRun
from work_assistant.platform.integrations.api import (
    GITHUB,
    GitHubNotConnected,
    GitHubRateLimited,
    PullRequestSummary,
)
from work_assistant.shared_kernel.application.facades import FacadeNotAvailable, FacadeRegistry
from work_assistant.shared_kernel.domain.errors import DomainError
from work_assistant.shared_kernel.domain.values import WorkItemRef

CACHE_TTL_S = 600.0
MAX_REVIEWED = 30
MAX_PRS = 100
_MY_STATES = ("APPROVED", "CHANGES_REQUESTED", "COMMENTED")


def _todo(view: TodoView) -> TodoRow:
    return TodoRow(
        id=view.id,
        title=view.title,
        priority=view.priority.value,
        due_date=view.due_date,
        created_at=view.created_at,
        completed_at=view.completed_at,
    )


class FacadeTodoLists:
    """Implements ``TodoLists`` with the todos module's ``TODOS`` facade."""

    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades

    async def today_list(self, day: date) -> list[TodoRow]:
        return [_todo(v) for v in await self._facades.get(TODOS).today_list(day)]

    async def completed_between(self, start: datetime, end: datetime) -> list[TodoRow]:
        return [_todo(v) for v in await self._facades.get(TODOS).completed_between(start, end)]

    async def created_between(self, start: datetime, end: datetime) -> list[TodoRow]:
        return [_todo(v) for v in await self._facades.get(TODOS).created_between(start, end)]

    async def reschedule(self, ids: Sequence[str], due: date) -> TodoChanges:
        return _changes(await self._facades.get(TODO_COMMANDS).reschedule(ids, due))

    async def drop(self, ids: Sequence[str]) -> TodoChanges:
        return _changes(await self._facades.get(TODO_COMMANDS).drop(ids))

    async def pin(self, ids: Sequence[str], day: date) -> TodoChanges:
        return _changes(await self._facades.get(TODO_COMMANDS).pin(ids, day))

    async def add(self, title: str, due: date, priority: str = "medium") -> TodoRow:
        return _todo(await self._facades.get(TODO_COMMANDS).add(title, due, priority))


def _changes(applied: AppliedChanges) -> TodoChanges:
    return TodoChanges(list(applied.changed), list(applied.skipped))


class FacadeDayActivity:
    """Implements ``DayActivity`` with the activity log's facade."""

    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades

    async def entries(
        self, start: datetime, end: datetime, kinds: Sequence[str]
    ) -> list[ActivityRow]:
        views = await self._facades.get(ACTIVITY_QUERIES).entries(start=start, end=end, kinds=kinds)
        return [
            ActivityRow(
                kind=v.kind,
                item_module=v.item.module,
                item_type=v.item.type,
                item_id=v.item.id,
                summary=v.summary,
                metadata=dict(v.metadata),
                occurred_at=v.occurred_at,
            )
            for v in views
        ]


class FacadeRunReasons:
    """Implements ``RunReasons`` with the agents platform's ``AGENT_RUN`` facade."""

    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades

    async def reason(self, run_id: str) -> str | None:
        return (await self._facades.get(AGENT_RUN)(run_id)).status_reason


def _range(start: datetime, end: datetime) -> str:
    """A GitHub search range with exact instants and offsets."""
    return f"{start.isoformat(timespec='seconds')}..{end.isoformat(timespec='seconds')}"


def _row(pr: PullRequestSummary, at: datetime | None) -> PullRequestRow:
    return PullRequestRow(
        repo=f"{pr.owner}/{pr.repo}",
        number=pr.number,
        title=pr.title,
        url=pr.url,
        at=at or pr.updated_at,
    )


class GitHubDayReader:
    """Implements ``GitHubDay`` with the ``GITHUB`` facade (my gh login, read-only, M4-D4).
    Results are kept for 10 minutes per time range."""

    def __init__(self, facades: FacadeRegistry, orgs: Sequence[str]) -> None:
        self._facades = facades
        self._orgs = " ".join(f"org:{o}" for o in orgs if o)
        self._org_names = {o for o in orgs if o}
        self._requests: tuple[list[ReviewRequestRow], float] | None = None
        self._cache: dict[tuple[datetime, datetime], tuple[GitHubDayRows, float]] = {}

    async def read(self, start: datetime, end: datetime, *, fresh: bool = False) -> GitHubDayRows:
        key = (start, end)
        cached = self._cache.get(key)
        if cached and not fresh and cached[1] > time.monotonic():
            return cached[0]
        try:
            rows = await self._read(start, end)
        except (GitHubNotConnected, GitHubRateLimited) as error:
            raise GitHubUnavailable(str(error)) from None
        self._cache = {k: v for k, v in self._cache.items() if v[1] > time.monotonic()}
        self._cache[key] = (rows, time.monotonic() + CACHE_TTL_S)
        return rows

    async def review_requests(self) -> list[ReviewRequestRow]:
        cached = self._requests
        if cached and cached[1] > time.monotonic():
            return cached[0]
        try:
            prs = await self._facades.get(GITHUB).review_requests()
        except (GitHubNotConnected, GitHubRateLimited) as error:
            raise GitHubUnavailable(str(error)) from None
        rows = [
            ReviewRequestRow(f"{pr.repo} #{pr.number}", pr.url, pr.created_at or pr.updated_at)
            for pr in prs
            if pr.owner in self._org_names or not self._org_names
        ]
        self._requests = (rows, time.monotonic() + CACHE_TTL_S)
        return rows

    async def _read(self, start: datetime, end: datetime) -> GitHubDayRows:
        github = self._facades.get(GITHUB)
        span = _range(start, end)
        merged = await github.search_pull_requests(
            f"is:pr is:merged author:@me {self._orgs} merged:{span}", MAX_PRS
        )
        opened = await github.search_pull_requests(
            f"is:pr author:@me {self._orgs} created:{span}", MAX_PRS
        )
        me = (await github.whoami()).login
        reviewed = await github.search_pull_requests(
            f"is:pr reviewed-by:@me -author:@me {self._orgs} updated:{span}", MAX_REVIEWED
        )
        reviews: list[ReviewRow] = []
        for pr in reviewed:
            mine = [
                r
                for r in await github.reviews(pr.owner, pr.repo, pr.number)
                if r.author == me
                and r.state in _MY_STATES
                and r.submitted_at is not None
                and start <= r.submitted_at < end
            ]
            if mine:
                reviews.append(
                    ReviewRow(
                        repo=f"{pr.owner}/{pr.repo}",
                        number=pr.number,
                        title=pr.title,
                        url=pr.url,
                        author=pr.author,
                        states=tuple(r.state for r in mine),
                        at=max(r.submitted_at for r in mine if r.submitted_at),
                    )
                )
        return GitHubDayRows(
            merged=[_row(pr, pr.merged_at) for pr in merged],
            opened=[_row(pr, pr.created_at) for pr in opened],
            reviews=sorted(reviews, key=lambda r: r.at),
            checked_at=datetime.now(UTC),
        )


class FacadeCoachRuns:
    """Implements ``CoachRuns`` with the agents platform's ``AGENT_RUNS`` / ``AGENT_RUN``."""

    def __init__(self, facades: FacadeRegistry, profile: str = "day-coach") -> None:
        self._facades = facades
        self._profile = profile

    async def start(self, *, review_id: str, title: str, instructions: str) -> str:
        try:
            start = self._facades.get(AGENT_RUNS)
            run = await start(
                StartRun(
                    profile=self._profile,
                    title=title,
                    instructions=instructions,
                    owner=WorkItemRef("performance", "day", review_id),
                )
            )
        except (FacadeNotAvailable, DomainError) as error:
            raise CoachUnavailable(str(error)) from None
        return run.id

    async def result(self, run_id: str) -> CoachRunResult:
        run = await self._facades.get(AGENT_RUN)(run_id)
        return CoachRunResult(
            status=run.status.value,
            output=run.output,
            cost_usd=run.cost_usd,
            reason=run.status_reason,
        )
