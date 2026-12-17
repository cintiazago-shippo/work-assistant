"""Impact's measures and records (F8 IMP-FR-03; M3.5-D9..D11; S3.5.1)."""

from datetime import UTC, date, datetime, timedelta

import pytest

from work_assistant.modules.impact.domain.delivery import Delivery, DeliveryImported
from work_assistant.modules.impact.domain.import_run import (
    ImportChecked,
    ImportFailed,
    ImportFinished,
    ImportRun,
    months_back,
)
from work_assistant.modules.impact.domain.metrics import (
    Flow,
    ReviewEvent,
    Size,
    cycle_time_s,
    is_bot,
    is_test_file,
    review_rounds,
    reviewers,
)
from work_assistant.modules.impact.domain.review import MyReviewing, ReviewDone
from work_assistant.shared_kernel.domain.errors import InvalidValue

T = datetime(2026, 11, 10, 12, 0, tzinfo=UTC)


def h(hours: float) -> datetime:
    return T + timedelta(hours=hours)


@pytest.mark.parametrize(
    ("path", "test"),
    [
        ("tests/unit/test_rates.py", True),
        ("src/test/java/RateTest.java", True),
        ("web/__tests__/rates.tsx", True),
        ("spec/models/rate_spec.rb", True),
        ("pkg/rates/rates_test.go", True),
        ("src/rates.test.ts", True),
        ("src/rates.spec.ts", True),
        ("src/test_utils_helpers.py", True),
        ("src/rates.py", False),
        ("src/contest/entry.py", False),
        ("docs/testing.md", False),
    ],
)
def test_imp_fr_03_test_files(path: str, test: bool) -> None:
    assert is_test_file(path) is test


def test_m3_5_d11_bots() -> None:
    assert is_bot("dependabot[bot]")
    assert is_bot("renovate", flagged=True)
    assert not is_bot("ana")


def test_m3_5_d10_cycle_time_from_the_first_commit_or_the_opening() -> None:
    assert cycle_time_s(h(0), h(5), h(26)) == 26 * 3600
    assert cycle_time_s(None, h(5), h(26)) == 21 * 3600


def test_imp_fr_03_review_rounds_count_pushes_that_answered_a_review() -> None:
    reviews = [
        ReviewEvent("bob", h(2)),
        ReviewEvent("carol", h(2.5)),  # answered by the same push as bob's
        ReviewEvent("bob", h(6)),
        ReviewEvent("cintia", h(7)),  # my own comment review: not a round
        ReviewEvent("bot", h(1), by_bot=True),
    ]
    commits = [h(0), h(3), h(8), h(30)]  # h(30) is after the merge
    assert review_rounds(reviews, commits, author="cintia", merged_at=h(10)) == 3
    assert review_rounds([], commits, author="cintia", merged_at=h(10)) == 0
    assert review_rounds(reviews[:1], [h(0)], author="cintia", merged_at=h(10)) == 1
    assert reviewers(reviews, author="cintia") == ("bob", "carol")


def pr(**overrides: object) -> Delivery:
    fields: dict[str, object] = {
        "external_id": "goshippo/rating#233",
        "url": "https://github.com/goshippo/rating/pull/233",
        "title": "  Rate   shop  ",
        "repo": "goshippo/rating",
        "author": "cintia",
        "opened_at": h(0),
        "merged_at": h(24),
        "first_commit_at": h(-2),
        "base": "main",
        "default_branch": "main",
        "size": Size(120, 30, 6, 2),
        "flow": Flow(26 * 3600, 2, 5, ("bob",)),
        "at": h(48),
    }
    return Delivery.import_pr(**{**fields, **overrides})  # type: ignore[arg-type]


def test_a_merged_pr_becomes_a_delivery() -> None:
    d = pr()
    assert d.title == "Rate shop"
    assert not d.stacked
    assert d.size.lines == 150
    [event] = d.pull_events()
    assert isinstance(event, DeliveryImported)
    assert event.external_id == "goshippo/rating#233"


def test_stacked_when_the_base_is_not_the_default_branch() -> None:
    assert pr(base="wa/CET-1-1-model").stacked
    assert not pr(base="develop", default_branch="").stacked  # unknown default


@pytest.mark.parametrize("overrides", [{"external_id": "rating-233"}, {"merged_at": h(-1)}])
def test_invalid_deliveries(overrides: dict[str, object]) -> None:
    with pytest.raises(InvalidValue):
        pr(**overrides)


def reviewing(states: tuple[str, ...] = ("COMMENTED",), at: float = 3) -> MyReviewing:
    return MyReviewing(states, 2, h(at))


def test_m3_5_d11_a_review_refreshes_while_open_then_freezes() -> None:
    r = ReviewDone.record(
        external_id="goshippo/api#9",
        url="u",
        title="Fix",
        repo="goshippo/api",
        author="ana",
        opened_at=h(0),
        mine=reviewing(),
        pr_state="open",
        pr_merged_at=None,
        at=h(4),
    )
    assert r.first_response_s == 3 * 3600
    r.pull_events()
    r.refresh(reviewing(("COMMENTED", "APPROVED")), "merged", h(9), h(10))
    assert r.mine.states == ("COMMENTED", "APPROVED")
    assert r.frozen
    assert len(r.pull_events()) == 1
    r.refresh(reviewing(("CHANGES_REQUESTED",)), "merged", h(9), h(11))
    assert r.mine.states == ("COMMENTED", "APPROVED")  # frozen
    assert r.pull_events() == []
    with pytest.raises(InvalidValue):
        ReviewDone.record(
            external_id="x/y#1",
            url="u",
            title="t",
            repo="x/y",
            author="a",
            opened_at=h(0),
            mine=MyReviewing((), 0, h(1)),
            pr_state="open",
            pr_merged_at=None,
            at=h(1),
        )


def test_m3_5_d9_months_back_newest_first() -> None:
    windows = months_back(date(2026, 12, 17), 6)
    assert windows[0] == (date(2026, 12, 1), date(2026, 12, 17))
    assert windows[1] == (date(2026, 11, 1), date(2026, 11, 30))
    assert windows[-1] == (date(2026, 6, 1), date(2026, 6, 30))
    assert len(windows) == 7
    assert months_back(date(2026, 1, 3), 1)[1] == (date(2025, 12, 1), date(2025, 12, 31))


def test_the_backfill_then_from_the_cursor_minus_two_days() -> None:
    run = ImportRun.new()
    assert len(run.windows(date(2026, 12, 17), 6)) == 7
    run.finished(cursor=datetime(2026, 12, 1, 10, tzinfo=UTC), prs=3, reviews=0, at=h(0))
    assert run.backfilled
    assert run.windows(date(2026, 12, 17), 6) == [
        (date(2026, 12, 1), date(2026, 12, 17)),
        (date(2026, 11, 29), date(2026, 11, 30)),
    ]
    [event] = run.pull_events()
    assert isinstance(event, ImportFinished)
    assert event.activity().summary == "Impact: imported 3 PRs and 0 reviews"


def test_nothing_new_is_no_activity_and_a_failure_keeps_the_progress() -> None:
    run = ImportRun.new()
    run.failed("GitHub rate limit", h(1), retry_at=h(2), cursor=h(0))
    assert run.cursor is None  # a partial backfill starts again (known PRs are skipped)
    assert (run.last_error, run.retry_at) == ("GitHub rate limit", h(2))
    run.finished(cursor=None, prs=0, reviews=0, at=h(3))
    assert run.cursor == h(3)
    assert run.last_error is None
    run.failed("signed out", h(4), cursor=h(5))
    assert run.cursor == h(5)
    events = run.pull_events()
    assert [type(e) for e in events] == [ImportFailed, ImportChecked, ImportFailed]
