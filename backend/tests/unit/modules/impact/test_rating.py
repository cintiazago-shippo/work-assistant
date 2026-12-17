"""The complexity rating (F8 IMP-FR-04, IMP-FR-05, IMP-NFR-03; M3.5-D6, D16 to D19; S3.5.3)."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from tests.unit.modules.impact.fakes import (
    FakeApp,
    FakeGitHub,
    FakeJira,
    FakeRater,
    Store,
    Uow,
    diff,
)
from tests.unit.modules.impact.test_jira import ticket
from work_assistant.modules.impact.application.ports import GitHubUnavailable
from work_assistant.modules.impact.application.rating import (
    AUTO_PARALLEL,
    RATER_MODEL,
    RateBatchHandler,
    RateHandler,
    RatingConfig,
    RatingRunHandler,
    RatingUnavailable,
    SetMyLevel,
    SetMyLevelHandler,
)
from work_assistant.modules.impact.application.report import (
    ImportStatusHandler,
    ListDeliveriesHandler,
    Period,
)
from work_assistant.modules.impact.domain.delivery import Delivery, TicketInfo, TicketRole
from work_assistant.modules.impact.domain.metrics import Flow, Size
from work_assistant.modules.impact.domain.rating import (
    LEVEL_DEFINITIONS,
    ComplexityLevel,
    DeliveryRated,
    RatingFailed,
    RatingOverridden,
    RatingPostponed,
    RatingStarted,
    RatingState,
)
from work_assistant.modules.impact.domain.rating_input import (
    ChangedFile,
    is_skipped_for_diffs,
    most_changed_diffs,
    pr_input,
    ticket_input,
)
from work_assistant.platform.agents.infrastructure.profiles import BUILT_IN
from work_assistant.shared_kernel.domain.errors import (
    ConcurrencyConflict,
    InvariantViolation,
    NotFound,
)
from work_assistant.shared_kernel.testing import FixedClock

NOW = datetime(2026, 12, 17, 15, 0, tzinfo=UTC)
LOW, MEDIUM, HIGH, VERY_HIGH = (
    ComplexityLevel.LOW,
    ComplexityLevel.MEDIUM,
    ComplexityLevel.HIGH,
    ComplexityLevel.VERY_HIGH,
)


def pr(number: int = 233, day: int = 20, **over: object) -> Delivery:
    merged = datetime(2026, 11, day, 12, tzinfo=UTC)
    fields: dict[str, object] = {
        "external_id": f"goshippo/rating#{number}",
        "url": f"https://github.com/goshippo/rating/pull/{number}",
        "title": f"PR {number}",
        "repo": "goshippo/rating",
        "author": "cintia",
        "opened_at": merged - timedelta(days=2),
        "merged_at": merged,
        "first_commit_at": None,
        "base": "main",
        "default_branch": "main",
        "size": Size(120, 30, 6, 2),
        "flow": Flow(3600, 1, 2, ("bob",)),
        "at": NOW,
    }
    item = Delivery.import_pr(**{**fields, **over})  # type: ignore[arg-type]
    item.pull_events()
    return item


def ticket_delivery(key: str = "CET-77", day: int = 13) -> Delivery:
    item = Delivery.import_ticket(
        key=key,
        url=f"https://shippo.atlassian.net/browse/{key}",
        title="Zone rates in the rating service",
        opened_at=datetime(2026, 11, 1, tzinfo=UTC),
        resolved_at=datetime(2026, 11, day, 12, tzinfo=UTC),
        assignee="Cintia",
        ticket=TicketInfo(
            "Story", "High", 3.0, "CET", "CET-60", "Rate caching", TicketRole.ASSIGNEE
        ),
        at=NOW,
    )
    item.pull_events()
    return item


# ------------------------------------------------------------------------------ domain


def test_levels_weights_labels_and_definitions() -> None:
    assert [lv.weight for lv in ComplexityLevel] == [1, 2, 3, 5]
    assert [lv.label for lv in ComplexityLevel] == ["Low", "Medium", "High", "Very high"]
    assert set(LEVEL_DEFINITIONS) == set(ComplexityLevel)


def test_imp_fr_04_a_run_rates_it_once_with_a_one_line_reason() -> None:
    item = pr()
    assert item.rating.state == RatingState.UNRATED
    assert item.rating.waits_for_the_job

    item.start_rating("run-1", auto=True, at=NOW)
    assert item.rating.state.value == "rating"
    assert item.rated(
        "run-1", HIGH, "  3 repos,\n new table " + "x" * 200, model="Sonnet", cost_usd=0.04, at=NOW
    )

    r = item.rating
    assert (r.state, r.level, r.ai_level, r.model, r.cost_usd) == (
        RatingState.RATED,
        HIGH,
        HIGH,
        "Sonnet",
        0.04,
    )
    assert r.reason is not None
    assert r.reason.startswith("3 repos, new table x")
    assert len(r.reason) == 160
    assert r.reason.endswith("…")
    assert not r.waits_for_the_job
    assert [type(e) for e in item.pull_events()] == [RatingStarted, DeliveryRated]
    with pytest.raises(InvariantViolation, match="only once"):
        item.start_rating("run-2", auto=True, at=NOW)


def test_one_run_at_a_time_and_other_runs_are_ignored() -> None:
    item = pr()
    item.start_rating("run-1", auto=False, at=NOW)
    with pytest.raises(InvariantViolation, match="being rated"):
        item.start_rating("run-2", auto=False, at=NOW)
    assert not item.rated("run-0", LOW, "old", model="Sonnet", cost_usd=0.01, at=NOW)
    assert not item.rating_failed("run-0", "old", cost_usd=0.01, at=NOW)
    assert item.rating.state is RatingState.RATING


def test_imp_fr_05_a_failure_leaves_it_unrated_and_the_job_doesnt_retry() -> None:
    item = pr()
    item.start_rating("run-1", auto=True, at=NOW)
    item.rating_failed("run-1", "stopped at the run budget of $0.25", cost_usd=0.25, at=NOW)

    assert item.rating.state is RatingState.FAILED
    assert item.rating.level is None
    assert item.rating.error == "stopped at the run budget of $0.25"
    assert not item.rating.waits_for_the_job
    with pytest.raises(InvariantViolation):
        item.start_rating("run-2", auto=True, at=NOW)
    item.start_rating("run-2", auto=False, at=NOW)  # Rate tries again
    assert item.rating.error is None


def test_a_postponed_rating_waits_for_the_job_again() -> None:
    item = pr()
    item.start_rating("run-1", auto=True, at=NOW)
    assert item.rating_postponed("run-1", NOW)
    assert item.rating.state is RatingState.UNRATED
    assert item.rating.waits_for_the_job
    assert isinstance(item.pull_events()[-1], RatingPostponed)


def test_imp_fr_05_m3_5_d19_my_level_wins_and_re_rate_keeps_it() -> None:
    item = pr()
    item.start_rating("run-1", auto=True, at=NOW)
    item.rated("run-1", MEDIUM, "two layers", model="Sonnet", cost_usd=0.03, at=NOW)
    item.pull_events()

    item.set_my_level(LOW, NOW)
    assert (item.rating.level, item.rating.ai_level, item.rating.my_level) == (LOW, MEDIUM, LOW)
    [event] = item.pull_events()
    assert isinstance(event, RatingOverridden)
    assert (event.level, event.ai_level) == ("low", "medium")
    item.set_my_level(LOW, NOW)
    assert item.pull_events() == []  # no change

    item.start_rating("run-2", auto=False, at=NOW)
    item.rated("run-2", HIGH, "new table", model="Sonnet", cost_usd=0.05, at=NOW)
    assert (item.rating.level, item.rating.ai_level) == (LOW, HIGH)

    item.set_my_level(None, NOW)
    assert item.rating.level is HIGH
    assert item.rating.my_level_at is None


def test_when_what_it_needs_cant_be_read_it_fails_without_a_run() -> None:
    item = pr()
    item.rating_unavailable("couldn't read it: gone", NOW)
    assert item.rating.state is RatingState.FAILED
    assert isinstance(item.pull_events()[-1], RatingFailed)


# ------------------------------------------------------------------------- the input


def test_diffs_skip_lock_generated_and_vendored_files() -> None:
    for path in (
        "package-lock.json",
        "web/yarn.lock",
        "uv.lock",
        "go.sum",
        "desktop/src/shared/api/generated/schema.ts",
        "vendor/lib/x.go",
        "static/app.min.js",
        "api/v1/rates_pb2.py",
    ):
        assert is_skipped_for_diffs(path), path
    assert not is_skipped_for_diffs("src/rating/cache.py")
    assert not is_skipped_for_diffs("docs/locking.md")


def test_the_most_changed_files_diffs_up_to_400_lines() -> None:
    files = [
        ChangedFile("package-lock.json", 5000, 4000, "+x\n" * 9000),
        ChangedFile("src/big.py", 300, 50, "\n".join(f"+line {i}" for i in range(350))),
        ChangedFile("src/mid.py", 90, 10, "\n".join(f"+m {i}" for i in range(100))),
        ChangedFile("assets/logo.png", 0, 0, None),
        ChangedFile("src/small.py", 3, 1, "+a\n+b\n+c\n-d"),
    ]

    picked = most_changed_diffs(files)

    assert [p["path"] for p in picked] == ["src/big.py", "src/mid.py"]
    assert picked[0]["diff"].count("\n") == 349
    assert "cut" not in picked[0]
    assert picked[1]["diff"].count("\n") == 49
    assert picked[1]["cut"] == 50
    assert sum(p["diff"].count("\n") + 1 for p in picked) == 400


def test_a_prs_input_has_its_description_size_and_files_not_its_review() -> None:
    item = pr(title="Warm the cache after deploy", jira_keys=("CET-102",))
    files = [ChangedFile(f"src/f{i}.py", i, 0, f"+{i}") for i in range(105)]
    files.append(ChangedFile("tests/test_cache.py", 40, 0, "+t"))

    data = pr_input(item, "Why: " + "y" * 5000, files)

    assert data["kind"] == "pull_request"
    assert data["tickets"] == ["CET-102"]
    assert data["size"] == {"additions": 120, "deletions": 30, "files": 6, "test_files": 2}
    assert len(data["description"]) == 4000 + len(" […]")
    assert len(data["files"]) == 100
    assert data["more_files"] == 6
    assert data["files"][0] == {"path": "src/f104.py", "additions": 104, "deletions": 0}
    assert {"path": "tests/test_cache.py", "additions": 40, "deletions": 0, "test": True} in data[
        "files"
    ]
    text = json.dumps(data)
    assert "bob" not in text
    assert "review" not in text
    assert "cycle" not in text


def test_a_tickets_input_has_its_fields_description_and_prs_without_diffs() -> None:
    item = ticket_delivery()
    data = ticket_input(item, "Rates by zone.", [pr(501, title="Zone rates")])

    assert data == {
        "kind": "jira_ticket",
        "key": "CET-77",
        "title": "Zone rates in the rating service",
        "type": "Story",
        "priority": "High",
        "points": 3.0,
        "epic": "Rate caching",
        "description": "Rates by zone.",
        "pull_requests": [
            {
                "pr": "goshippo/rating#501",
                "title": "Zone rates",
                "additions": 120,
                "deletions": 30,
                "files": 6,
                "test_files": 2,
                "stacked": False,
            }
        ],
    }


def test_m3_5_d18_the_model_shown_is_the_profiles() -> None:
    profile = yaml.safe_load((Path(BUILT_IN) / "complexity-rater.yaml").read_text())
    assert profile["model"] == RATER_MODEL.lower()
    assert profile["limits"]["max_cost_usd"] == 0.25
    # The prompt's definitions say what LEVEL_DEFINITIONS say.
    prompt = " ".join(profile["prompt"].split())
    for text in LEVEL_DEFINITIONS.values():
        assert text in prompt


# ------------------------------------------------------------------------ use cases


class World:
    def __init__(self, cap: float = 5.0) -> None:
        self.store = Store()
        self.clock = FixedClock(NOW)
        self.github = FakeGitHub()
        self.jira = FakeJira()
        self.rater = FakeRater()
        self.uow = lambda: Uow(self.store)
        deps = {
            "uow": self.uow,
            "clock": self.clock,
            "github": self.github,
            "jira": self.jira,
            "runs": self.rater,
        }
        self.batch = RateBatchHandler(config=RatingConfig(cap), **deps)
        self.rate = RateHandler(**deps)  # type: ignore[arg-type]
        self.finished = RatingRunHandler(
            uow=self.uow,  # type: ignore[arg-type]
            clock=self.clock,
            runs=self.rater,
            batch=self.batch,
        )
        self.set_level = SetMyLevelHandler(uow=self.uow, clock=self.clock)  # type: ignore[arg-type]

    def add(self, *items: Delivery) -> None:
        for item in items:
            self.store.deliveries[item.external_id] = item
            if item.external_id.startswith("goshippo/"):
                number = int(item.external_id.split("#")[1])
                self.github.diffs.setdefault(
                    number, diff("Body", ("src/a.py", 10, 2, "+a"), ("uv.lock", 900, 0, "+x"))
                )

    def item(self, external_id: str) -> Delivery:
        return self.store.deliveries[external_id]

    async def finish(self, run_id: str, *args: object, **kwargs: object) -> None:
        self.rater.finish(run_id, *args, **kwargs)  # type: ignore[arg-type]
        await self.finished(run_id)


@pytest.fixture
def world() -> World:
    return World()


async def test_m3_5_d17_the_job_rates_the_newest_first_3_at_a_time(world: World) -> None:
    world.add(*(pr(n, day=n) for n in range(1, 8)))

    await world.batch(timestamp=1797543000)  # as the scheduled job calls it

    assert len(world.rater.started) == AUTO_PARALLEL
    rated = [world.store.deliveries[f"goshippo/rating#{n}"] for n in (7, 6, 5)]
    assert [d.rating.state for d in rated] == [RatingState.RATING] * 3
    assert all(d.rating.run_auto for d in rated)
    assert json.loads(world.rater.started[0]["instructions"])["pr"] == "goshippo/rating#7"
    await world.batch()  # all 3 slots taken
    assert len(world.rater.started) == AUTO_PARALLEL


async def test_an_automatic_runs_end_starts_the_next(world: World) -> None:
    world.add(*(pr(n, day=n) for n in range(1, 6)))
    await world.batch()

    await world.finish("run-1", output={"level": "high", "reason": "3 repos"}, cost=0.04)
    assert world.batch._task is not None
    await world.batch._task

    item = world.item("goshippo/rating#5")
    assert (item.rating.ai_level, item.rating.reason, item.rating.model) == (
        HIGH,
        "3 repos",
        RATER_MODEL,
    )
    assert len(world.rater.started) == 4
    assert world.rater.started[3]["delivery_id"] == str(world.item("goshippo/rating#2").id)


async def test_m3_5_d17_automatic_ratings_stop_at_the_daily_cap() -> None:
    world = World(cap=0.10)
    world.add(*(pr(n, day=n) for n in range(1, 8)))
    await world.batch()
    for run in ("run-1", "run-2", "run-3"):
        world.rater.finish(run, output={"level": "low", "reason": "small"}, cost=0.04)
        await world.finished.__call__(run)
    if world.batch._task:
        await world.batch._task

    assert await world.batch.spent_today() == pytest.approx(0.12)
    assert len(world.rater.started) == 3  # $0.12 ≥ $0.10: no more today

    world.clock.advance(timedelta(days=1))
    await world.batch()
    assert len(world.rater.started) == 6


async def test_failed_items_wait_for_rate_and_the_job_skips_them(world: World) -> None:
    world.add(pr(1, day=1), pr(2, day=2))
    await world.batch()
    await world.finish("run-1", "failed", reason="the run timed out", cost=0.02)

    item = world.item("goshippo/rating#2")
    assert (item.rating.state, item.rating.error) == (RatingState.FAILED, "the run timed out")
    await world.finish("run-2", output={"level": "low", "reason": "small"})
    if world.batch._task:
        await world.batch._task
    assert len(world.rater.started) == 2  # #2 isn't retried

    rated = await world.rate(str(item.id))  # Rate retries it
    assert rated.rating.state is RatingState.RATING
    assert not rated.rating.run_auto


async def test_a_run_paused_by_the_agent_budget_is_postponed_and_cancelled(world: World) -> None:
    world.add(pr(1, day=1), pr(2, day=2), pr(3, day=3), pr(4, day=4))
    await world.batch()

    await world.finish(
        "run-1", "paused", reason="the daily agent budget ($80) is used up", cost=0.0
    )
    if world.batch._task:
        await world.batch._task

    item = world.item("goshippo/rating#4")
    assert item.rating.state is RatingState.UNRATED
    assert item.rating.waits_for_the_job
    assert world.rater.cancelled == ["run-1"]
    assert len(world.rater.started) == 3  # none until tomorrow
    world.clock.advance(timedelta(days=1))
    await world.batch()
    assert len(world.rater.started) == 4  # #4 again (runs 2 and 3 still hold two slots)
    assert world.rater.started[3]["delivery_id"] == str(item.id)


async def test_interrupted_runs_wait_for_the_job(world: World) -> None:
    world.add(pr(1))
    await world.batch()
    await world.finish("run-1", "interrupted", reason="the app stopped")
    assert world.item("goshippo/rating#1").rating.waits_for_the_job


async def test_an_answer_without_a_level_is_a_failure(world: World) -> None:
    world.add(pr(1))
    await world.rate(str(world.item("goshippo/rating#1").id))
    await world.finish("run-1", output={"level": "enormous", "reason": "?"})
    assert world.item("goshippo/rating#1").rating.error == "the rater gave no level"


async def test_github_unavailable_stops_the_batch_for_now(world: World) -> None:
    world.add(pr(1, day=1), pr(2, day=2))
    world.github.diff_error = GitHubUnavailable("GitHub rate limit")
    await world.batch()
    assert world.rater.started == []
    assert world.item("goshippo/rating#2").rating.waits_for_the_job


async def test_a_pr_that_is_gone_fails_and_the_batch_goes_on(world: World) -> None:
    world.add(pr(1, day=1))
    world.store.deliveries["goshippo/rating#2"] = pr(2, day=2)  # no diff: NotFound
    await world.batch()
    gone = world.item("goshippo/rating#2")
    assert gone.rating.state is RatingState.FAILED
    assert gone.rating.error is not None
    assert gone.rating.error.startswith("couldn't read it")
    assert len(world.rater.started) == 1


async def test_imp_fr_05_rate_ignores_the_cap_and_a_second_rate_is_refused() -> None:
    world = World(cap=0.0)
    world.add(pr(1))
    await world.batch()
    assert world.rater.started == []

    item = world.item("goshippo/rating#1")
    await world.rate(str(item.id))
    assert len(world.rater.started) == 1
    with pytest.raises(InvariantViolation, match="being rated"):
        await world.rate(str(item.id))
    with pytest.raises(NotFound):
        await world.rate("delivery_0193b0a0-0000-7000-8000-000000000000")


async def test_the_agents_refusal_reaches_rate(world: World) -> None:
    world.add(pr(1))
    world.rater.unavailable = "no profile complexity-rater"
    with pytest.raises(RatingUnavailable, match="no profile"):
        await world.rate(str(world.item("goshippo/rating#1").id))


async def test_a_ticket_is_rated_with_its_description_and_prs(world: World) -> None:
    item = ticket_delivery("CET-77")
    world.add(item, pr(501, jira_keys=("CET-77",)))
    world.jira.others = [ticket("CET-77", description="Rates by zone.")]

    await world.rate(str(item.id))

    data = json.loads(world.rater.started[0]["instructions"])
    assert data["kind"] == "jira_ticket"
    assert data["description"] == "Rates by zone."
    assert [p["pr"] for p in data["pull_requests"]] == ["goshippo/rating#501"]
    assert world.rater.started[0]["title"].startswith("Rate CET-77: ")


async def test_a_pr_is_rated_without_its_lock_file_diff(world: World) -> None:
    world.add(pr(1))
    await world.rate(str(world.item("goshippo/rating#1").id))
    data = json.loads(world.rater.started[0]["instructions"])
    assert [d["path"] for d in data["diffs"]] == ["src/a.py"]
    assert data["description"] == "Body"


async def test_settle_all_picks_up_runs_that_ended_while_closed(world: World) -> None:
    world.add(pr(1), pr(2, day=21))
    await world.batch()
    world.rater.finish("run-1", output={"level": "medium", "reason": "two layers"})
    del world.rater.results["run-2"]  # the run is gone

    await world.finished.settle_all()

    assert world.item("goshippo/rating#2").rating.ai_level is MEDIUM
    assert world.item("goshippo/rating#1").rating.waits_for_the_job


async def test_my_level_with_a_stale_version_is_refused(world: World) -> None:
    world.add(pr(1))
    item = world.item("goshippo/rating#1")

    saved = await world.set_level(SetMyLevel(str(item.id), LOW, expected_version=item.version))
    assert saved.rating.level is LOW
    with pytest.raises(ConcurrencyConflict):
        await world.set_level(SetMyLevel(str(item.id), HIGH, expected_version=item.version - 1))
    cleared = await world.set_level(SetMyLevel(str(item.id), None))
    assert cleared.rating.level is None


async def test_the_page_reads_ratings_and_the_progress(world: World) -> None:
    world.add(pr(1, day=1), pr(2, day=2))
    await world.batch()
    await world.finish("run-1", output={"level": "very_high", "reason": "4 repos"}, cost=0.06)
    if world.batch._task:
        await world.batch._task

    [newest, older] = await ListDeliveriesHandler(
        uow=world.uow,  # type: ignore[arg-type]
        clock=world.clock,
        app=FakeApp(),
    )(Period(date(2026, 11, 1), date(2026, 11, 30)))
    assert newest.rating is not None
    assert older.rating is not None
    assert (newest.rating.level, newest.rating.state, newest.rating.reason) == (
        "very_high",
        "rated",
        "4 repos",
    )
    assert older.rating.state == "rating"

    status = await ImportStatusHandler(
        uow=world.uow,  # type: ignore[arg-type]
        importer=SimpleNamespace(progress=SimpleNamespace(running=False, step=None)),  # type: ignore[arg-type]
        rater=world.batch,
    )()
    assert status.rating is not None
    assert (status.rating.rated, status.rating.rating, status.rating.waiting) == (1, 1, 0)
    assert status.rating.spent_today_usd == pytest.approx(0.06)
    assert status.rating.daily_cap_usd == 5.0
