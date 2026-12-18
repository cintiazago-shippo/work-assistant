"""Importing from GitHub and reading the report (F8 IMP-FR-01, 03, 11, 12, 17; S3.5.1)."""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest

from tests.unit.modules.impact.fakes import FakeApp, FakeGitHub, FakeJira, Store, Uow
from work_assistant.modules.impact.application.importer import (
    ImportConfig,
    ImportGitHubHandler,
    StartImportIfNeverRan,
)
from work_assistant.modules.impact.application.ports import (
    GitHubUnavailable,
    PrComment,
    PrDetail,
    PrRef,
    PrReview,
)
from work_assistant.modules.impact.application.report import (
    ImportStatusHandler,
    ListDeliveriesHandler,
    ListReviewsHandler,
    Period,
    SummaryHandler,
)
from work_assistant.modules.impact.domain.import_run import ImportChecked, ImportFinished
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.testing import FixedClock

NOW = datetime(2026, 12, 17, 15, 0, tzinfo=UTC)


def at(day: date, hour: int = 12) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=UTC)


def ref(
    number: int,
    merged: date | None,
    *,
    author: str = "cintia",
    bot: bool = False,
    updated: date | None = None,
    state: str = "closed",
) -> PrRef:
    return PrRef(
        owner="goshippo",
        repo="rating",
        number=number,
        title=f"PR {number}",
        url=f"https://github.com/goshippo/rating/pull/{number}",
        author=author,
        author_is_bot=bot,
        created_at=at((merged or updated or NOW.date()) - timedelta(days=2)),
        updated_at=at(updated or merged or NOW.date()),
        merged_at=at(merged) if merged else None,
        state="merged" if merged else state,
    )


def detail(number: int, opened: date, *, files: list[str] | None = None) -> PrDetail:
    o = at(opened)
    return PrDetail(
        ref=ref(number, None),
        base="main",
        default_branch="main",
        additions=100,
        deletions=20,
        changed_files=len(files or ["src/a.py", "tests/test_a.py"]),
        files=files or ["src/a.py", "tests/test_a.py"],
        commits=[(o - timedelta(hours=5), o - timedelta(hours=5)), (o + timedelta(hours=8),) * 2],
        reviews=[
            PrReview("bob", "CHANGES_REQUESTED", o + timedelta(hours=4)),
            PrReview("cintia", "COMMENTED", o + timedelta(hours=5)),
            PrReview("bob", "APPROVED", o + timedelta(hours=10)),
        ],
        comments=[
            PrComment("bob", False, "review"),
            PrComment("cintia", False, "review"),
            PrComment("ci[bot]", True, "conversation"),
        ],
    )


class World:
    def __init__(self, backfill: int = 2) -> None:
        self.store = Store()
        self.clock = FixedClock(NOW)
        self.github = FakeGitHub()
        self.jira = FakeJira()
        self.app = FakeApp()
        self.uow = lambda: Uow(self.store)
        self.importer = ImportGitHubHandler(
            uow=self.uow,  # type: ignore[arg-type]
            clock=self.clock,
            github=self.github,
            jira=self.jira,
            config=ImportConfig(backfill),
        )

    def reader[R](self, cls: type[R]) -> R:
        return cls(uow=self.uow, clock=self.clock, app=self.app)  # type: ignore[call-arg]


@pytest.fixture
def world() -> World:
    w = World()
    nov = date(2026, 11, 20)
    w.github.merged = [ref(1, nov), ref(2, date(2026, 12, 3)), ref(3, nov, author="x[bot]")]
    w.github.details = {1: detail(1, date(2026, 11, 18)), 2: detail(2, date(2026, 12, 1))}
    w.github.reviewed = [
        ref(10, date(2026, 11, 25), author="ana"),
        ref(11, None, author="ana", updated=date(2026, 12, 10), state="open"),
        ref(12, date(2026, 11, 2), author="renovate", bot=True),
    ]
    rd = detail(10, date(2026, 11, 22))
    w.github.details[10] = PrDetail(
        ref=rd.ref,
        base="",
        default_branch="",
        additions=0,
        deletions=0,
        changed_files=0,
        reviews=[
            PrReview("cintia", "COMMENTED", at(date(2026, 11, 23))),
            PrReview("cintia", "APPROVED", at(date(2026, 11, 24))),
            PrReview("cintia", "COMMENTED", at(date(2026, 11, 24), 15)),
        ],
        comments=[PrComment("cintia", False, "review")] * 3,
    )
    w.github.details[11] = PrDetail(
        ref=rd.ref,
        base="",
        default_branch="",
        additions=0,
        deletions=0,
        changed_files=0,
        reviews=[PrReview("cintia", "PENDING", at(date(2026, 12, 10)))],
    )
    return w


async def test_imp_fr_01_first_import_backfills_month_by_month_newest_first(world: World) -> None:
    await world.importer()

    assert [s[1] for s in world.github.searches if s[0] == "merged"] == [
        date(2026, 12, 1),
        date(2026, 11, 1),
        date(2026, 10, 1),
    ]
    assert set(world.store.deliveries) == {"goshippo/rating#1", "goshippo/rating#2"}  # no bots
    d = world.store.deliveries["goshippo/rating#1"]
    assert (d.size.additions, d.size.files, d.size.test_files) == (100, 2, 1)
    assert d.flow.review_rounds == 2  # bob's change request answered by the h+8 push
    assert d.flow.review_comments == 1  # bob's; mine and the bot's don't count
    assert d.flow.reviewers == ("bob",)
    assert d.flow.cycle_time_s == int(
        (at(date(2026, 11, 20)) - (at(date(2026, 11, 18)) - timedelta(hours=5))).total_seconds()
    )
    # Reviews: ana's PR with my states in order; only-pending and bots' PRs are skipped
    assert set(world.store.reviews) == {"goshippo/rating#10"}
    r = world.store.reviews["goshippo/rating#10"]
    assert (r.mine.states, r.mine.comments) == (("COMMENTED", "APPROVED"), 3)
    run = world.store.run
    assert run is not None
    assert run.backfilled
    assert (run.prs, run.reviews) == (2, 1)
    finished = [e for e in world.store.events if isinstance(e, ImportFinished)]
    assert finished[0].activity().summary == "Impact: imported 2 PRs and 1 review"


async def test_details_are_fetched_once_and_nothing_new_is_quiet(world: World) -> None:
    await world.importer()
    calls = len(world.github.detail_calls)
    world.github.searches.clear()
    await world.importer()
    assert next(s for s in world.github.searches if s[0] == "merged")[1] == date(2026, 12, 1)
    # Known PRs and frozen reviews are skipped; an open PR with only a pending review of
    # mine is looked at again
    assert world.github.detail_calls[calls:] == [11]
    assert isinstance(world.store.events[-1], ImportChecked)


async def test_imp_nfr_04_rate_limit_stops_keeps_what_it_has_and_resumes(world: World) -> None:
    world.github.fail_on_search = 3  # December done; November's merged search fails
    world.github.error = GitHubUnavailable("GitHub rate limit — continues at 10:42", NOW)
    await world.importer()
    assert set(world.store.deliveries) == {"goshippo/rating#2"}
    run = world.store.run
    assert run is not None
    assert (run.last_error, run.retry_at, run.backfilled) == (
        "GitHub rate limit — continues at 10:42",
        NOW,
        False,
    )
    status = await ImportStatusHandler(uow=world.uow, importer=world.importer)()  # type: ignore[arg-type]
    assert status.last_error is not None
    assert not status.running

    world.github.fail_on_search = None
    await world.importer()
    assert set(world.store.deliveries) == {"goshippo/rating#1", "goshippo/rating#2"}
    assert world.github.detail_calls.count(2) == 1


async def test_a_pr_gone_since_the_search_is_skipped(world: World) -> None:
    del world.github.details[1]
    await world.importer()
    assert set(world.store.deliveries) == {"goshippo/rating#2"}
    assert world.store.run is not None
    assert world.store.run.last_error is None


async def test_one_run_at_a_time_and_the_first_import_starts_by_itself(world: World) -> None:
    start = StartImportIfNeverRan(uow=world.uow, importer=world.importer, delay_s=0)  # type: ignore[arg-type]
    assert await start()
    assert not world.importer.start()  # already running
    assert world.importer.progress.running
    assert world.importer._task is not None
    await world.importer._task
    assert not await start()  # it ran
    assert world.importer.start(delay_s=30)
    assert not world.importer.running  # waiting: not importing yet
    assert world.importer.start()  # Refresh replaces the waiting start
    assert world.importer.running
    await world.importer.stop()  # shutdown cancels the run
    assert not world.importer.running


async def test_imp_fr_12_summary_with_the_previous_period(world: World) -> None:
    await world.importer()
    nov = Period(date(2026, 11, 1), date(2026, 11, 30))
    summary = await world.reader(SummaryHandler)(
        Period(date(2026, 12, 1), date(2026, 12, 31)), previous=nov
    )
    assert summary.numbers.prs_merged == 1
    assert summary.previous is not None
    assert (summary.previous.prs_merged, summary.previous.prs_reviewed) == (1, 1)
    assert summary.previous.tests_pct == 50
    assert summary.previous.median_review_rounds == 2.0
    assert summary.numbers.additions == 100

    assert [d.external_id for d in await world.reader(ListDeliveriesHandler)(nov)] == [
        "goshippo/rating#1"
    ]
    [review] = await world.reader(ListReviewsHandler)(nov)
    assert review.first_response_s == 0  # opened Nov 23, my first review the same moment
    assert Period(date(2026, 12, 1), date(2026, 12, 31)).previous() == Period(
        date(2026, 10, 31), date(2026, 11, 30)
    )


def test_periods_are_checked() -> None:
    with pytest.raises(InvalidValue):
        Period(date(2026, 12, 2), date(2026, 12, 1))
    with pytest.raises(InvalidValue):
        Period(date(2025, 1, 1), date(2026, 12, 1))


async def test_an_import_ending_during_the_status_read_still_shows_as_running() -> None:
    """The status never says "stopped" with the row from before the run (flaky CI, S3.5.5)."""
    store = Store()
    importer = SimpleNamespace(progress=SimpleNamespace(running=True, step="Importing…"))

    class EndsWhileReading(Uow):
        async def __aenter__(self) -> "EndsWhileReading":
            importer.progress = SimpleNamespace(running=False, step=None)  # the run ends now
            return self

    handler = ImportStatusHandler(
        uow=lambda: EndsWhileReading(store),  # type: ignore[arg-type,return-value]
        importer=importer,  # type: ignore[arg-type]
    )
    status = await handler()

    assert status.running  # read before the database: still running, poll again
    assert status.last_success_at is None
