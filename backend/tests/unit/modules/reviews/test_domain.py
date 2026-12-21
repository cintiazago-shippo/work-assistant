"""S5.1 domain: the review request, its score and the queue order (REV-FR-01, 02)."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from work_assistant.modules.reviews.domain.queue import key_between, next_day_start, order
from work_assistant.modules.reviews.domain.review_request import (
    Ci,
    PrFacts,
    PrRef,
    ReviewRequest,
    ReviewRequested,
    ReviewRequestLeft,
)
from work_assistant.modules.reviews.domain.score import MINUS, score, weekday_hours
from work_assistant.shared_kernel.domain.errors import InvariantViolation

SP = ZoneInfo("America/Sao_Paulo")
# Friday 2026-12-18 15:00 in São Paulo
NOW = datetime(2026, 12, 18, 18, 0, tzinfo=UTC)


def facts(**over: object) -> PrFacts:
    base: dict[str, object] = {
        "url": "https://github.com/goshippo/webhooks/pull/418",
        "title": "Webhook signature v2",
        "author": "ana",
        "author_is_bot": False,
        "draft": False,
        "labels": (),
        "additions": 412,
        "deletions": 88,
        "changed_files": 6,
        "head_sha": "a1",
        "head_branch": "feat/sig-v2",
        "ci": Ci.PASSING,
        "stacked": 0,
        "to_me": True,
        "teams": (),
    }
    return PrFacts(**{**base, **over})  # type: ignore[arg-type]


def request(
    at: datetime = NOW, requested_at: datetime | None = None, **over: object
) -> ReviewRequest:
    return ReviewRequest.found(
        PrRef("goshippo", "webhooks", 418),
        facts(**over),
        requested_at=requested_at or at - timedelta(hours=2),
        at=at,
    )


# --- weekday hours ---------------------------------------------------------------------


def test_weekday_hours_skip_the_weekend() -> None:
    friday_noon = datetime(2026, 12, 18, 12, 0, tzinfo=SP)
    monday_10 = datetime(2026, 12, 21, 10, 0, tzinfo=SP)
    assert weekday_hours(friday_noon, monday_10, SP) == pytest.approx(22.0)
    assert weekday_hours(monday_10, friday_noon, SP) == 0.0
    saturday = datetime(2026, 12, 19, 9, 0, tzinfo=SP)
    sunday = datetime(2026, 12, 20, 21, 0, tzinfo=SP)
    assert weekday_hours(saturday, sunday, SP) == 0.0


# --- score -------------------------------------------------------------------------------


def test_rev_fr_02_score_parts_and_reasons() -> None:
    r = request(requested_at=NOW - timedelta(hours=26), labels=("Urgent",), stacked=1)
    s = score(r, NOW, SP)
    assert [(x.label, x.points) for x in s.reasons] == [
        ("Waiting 26 h", 26),
        ("Requested from you", 15),
        ("Label urgent", 30),
        ("1 open PR stacked on it", 12),
        ("CI passing", 10),
    ]  # a 500-line PR gets 0 for size, so no reason is shown
    assert s.total == 26 + 15 + 30 + 12 + 10


def test_size_ci_and_team_points() -> None:
    small = score(
        request(
            additions=40, deletions=10, ci=Ci.FAILING, to_me=False, teams=("goshippo/payments",)
        ),
        NOW,
        SP,
    )
    labels = {x.label: x.points for x in small.reasons}
    assert labels[f"Size +40 / {MINUS}10"] == 10
    assert labels["CI failing"] == -10
    assert "Requested from you" not in labels
    assert labels["Waiting 2 h"] == 2
    huge = score(request(additions=900, deletions=300), NOW, SP)
    assert {x.label: x.points for x in huge.reasons}[f"Size +900 / {MINUS}300"] == -5
    mid = score(request(additions=300, deletions=100), NOW, SP)
    assert {x.label: x.points for x in mid.reasons}[f"Size +300 / {MINUS}100"] == 7
    big = score(request(additions=600, deletions=100), NOW, SP)
    assert f"Size +600 / {MINUS}100" not in {x.label: x.points for x in big.reasons}


def test_waiting_is_capped_at_72() -> None:
    old = score(request(requested_at=NOW - timedelta(days=20)), NOW, SP)
    assert old.reasons[0].points == 72
    assert old.reasons[0].label.endswith(" d")  # long waits read in days


# --- the aggregate -----------------------------------------------------------------------


def test_found_records_requested_and_starts_pending() -> None:
    r = request()
    assert r.active
    assert r.status == "pending"
    assert [type(e) for e in r.pending_events] == [ReviewRequested]


def test_snooze_until_a_time_and_until_new_commits() -> None:
    r = request()
    r.snooze_until(NOW + timedelta(hours=1), at=NOW)
    assert r.is_snoozed(NOW)
    assert not r.is_snoozed(NOW + timedelta(hours=2))
    r.snooze_until_new_commits(at=NOW)
    assert r.is_snoozed(NOW + timedelta(days=3))
    r.refresh(facts(head_sha="a2"), requested_at=r.requested_at, at=NOW)
    assert not r.is_snoozed(NOW)
    assert r.snooze is None
    with pytest.raises(InvariantViolation):
        r.snooze_until(NOW - timedelta(minutes=1), at=NOW)


def test_leaving_clears_snooze_and_order_and_coming_back_restarts_the_clock() -> None:
    r = request()
    r.snooze_until_new_commits(at=NOW)
    r.move(5.5, at=NOW)
    r.leave(at=NOW)
    assert not r.active
    assert r.snooze is None
    assert r.order_key is None
    assert isinstance(r.pending_events[-1], ReviewRequestLeft)
    with pytest.raises(InvariantViolation):
        r.snooze_until_new_commits(at=NOW)
    later = NOW + timedelta(days=1)
    r.refresh(facts(), requested_at=later - timedelta(minutes=5), at=later)
    assert r.active
    assert r.requested_at == later - timedelta(minutes=5)
    assert isinstance(r.pending_events[-1], ReviewRequested)


def test_refresh_without_changes_records_nothing() -> None:
    r = request()
    r.pull_events()
    r.refresh(facts(), requested_at=r.requested_at, at=NOW + timedelta(minutes=5))
    assert r.pending_events == ()
    r.refresh(facts(ci=Ci.FAILING), requested_at=r.requested_at, at=NOW + timedelta(minutes=10))
    assert len(r.pending_events) == 1
    assert r.facts.ci is Ci.FAILING


# --- queue order -------------------------------------------------------------------------


def test_order_by_score_manual_keys_snoozed_and_drafts() -> None:
    old = request(requested_at=NOW - timedelta(hours=30))
    new = ReviewRequest.found(PrRef("goshippo", "rating", 1), facts(), requested_at=NOW, at=NOW)
    draft = ReviewRequest.found(
        PrRef("goshippo", "api", 2),
        facts(draft=True),
        requested_at=NOW - timedelta(hours=50),
        at=NOW,
    )
    sleepy = ReviewRequest.found(
        PrRef("goshippo", "api", 3), facts(), requested_at=NOW - timedelta(hours=60), at=NOW
    )
    sleepy.snooze_until(NOW + timedelta(hours=1), at=NOW)
    gone = ReviewRequest.found(PrRef("goshippo", "api", 4), facts(), requested_at=NOW, at=NOW)
    gone.leave(at=NOW)

    q = order([new, old, draft, sleepy, gone], NOW, SP)
    assert [i.request for i in q.items] == [old, new]
    assert [i.request for i in q.drafts] == [draft]
    assert [i.request for i in q.snoozed] == [sleepy]

    new.move(key_between(None, q.items[0].key), at=NOW)
    assert [i.request for i in order([new, old], NOW, SP).items] == [new, old]


def test_key_between() -> None:
    assert key_between(10.0, 6.0) == 8.0
    assert key_between(None, 6.0) == 7.0
    assert key_between(10.0, None) == 9.0
    assert key_between(None, None) == 0.0


def test_next_day_start() -> None:
    four = time(4, 0)
    afternoon = datetime(2026, 12, 18, 15, 0, tzinfo=SP)
    assert next_day_start(afternoon, four, SP) == datetime(2026, 12, 19, 4, 0, tzinfo=SP)
    small_hours = datetime(2026, 12, 19, 2, 0, tzinfo=SP)  # still Friday's work day
    assert next_day_start(small_hours, four, SP) == datetime(2026, 12, 19, 4, 0, tzinfo=SP)
    ny = ZoneInfo("America/New_York")
    before_dst = datetime(2027, 3, 13, 20, 0, tzinfo=ny)
    assert next_day_start(before_dst, four, ny) == datetime(2027, 3, 14, 4, 0, tzinfo=ny)
