"""Quick-add syntax (TOD-FR-01)."""

from datetime import date

import pytest

from work_assistant.modules.todos.domain.quick_add import extract_links, parse_quick_add
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.values import ExternalRef, ExternalSystem, Priority, Tag

TUESDAY = date(2026, 12, 8)
JIRA = "https://shippo.atlassian.net"


def parse(text: str) -> object:
    return parse_quick_add(text, today=TUESDAY, jira_base_url=JIRA)


def test_tod_fr_01_acceptance_review_cet_88_high_tomorrow() -> None:
    todo = parse_quick_add("Review CET-88 !high @tomorrow", today=TUESDAY, jira_base_url=JIRA)

    assert todo.title == "Review CET-88"
    assert todo.priority is Priority.HIGH
    assert todo.due_date == date(2026, 12, 9)
    assert todo.links == (
        ExternalRef(ExternalSystem.JIRA, "CET-88", "https://shippo.atlassian.net/browse/CET-88"),
    )


def test_tod_fr_01_defaults_are_medium_today_no_tags() -> None:
    todo = parse_quick_add("  Write   the plan ", today=TUESDAY)

    assert (todo.title, todo.priority, todo.due_date, todo.tags, todo.links) == (
        "Write the plan",
        Priority.MEDIUM,
        TUESDAY,
        (),
        (),
    )


@pytest.mark.parametrize(
    ("token", "priority"),
    [
        ("!low", Priority.LOW),
        ("!med", Priority.MEDIUM),
        ("!HIGH", Priority.HIGH),
        ("!urgent", Priority.URGENT),
    ],
)
def test_tod_fr_01_priorities(token: str, priority: Priority) -> None:
    assert parse_quick_add(f"Ship {token}", today=TUESDAY).priority is priority


def test_tod_fr_01_tags_are_lowercase_and_unique() -> None:
    todo = parse_quick_add("Read #Study #study #deep-work", today=TUESDAY)

    assert todo.tags == (Tag("study"), Tag("deep-work"))
    assert todo.title == "Read"


@pytest.mark.parametrize(
    ("token", "due"),
    [
        ("@today", TUESDAY),
        ("@tmr", date(2026, 12, 9)),
        ("@fri", date(2026, 12, 11)),
        ("@Friday", date(2026, 12, 11)),
        ("@mon", date(2026, 12, 14)),
        ("@tue", date(2026, 12, 15)),  # M1-D9: the next Tuesday, never today
        ("@2026-12-24", date(2026, 12, 24)),
    ],
)
def test_tod_fr_01_due_dates(token: str, due: date) -> None:
    assert parse_quick_add(f"Plan {token}", today=TUESDAY).due_date == due


@pytest.mark.parametrize(("token", "message"), [("@2026-12-07", "past"), ("@2026-13-01", "valid")])
def test_tod_fr_01_bad_dates_are_rejected(token: str, message: str) -> None:
    with pytest.raises(InvalidValue, match=message):
        parse_quick_add(f"Plan {token}", today=TUESDAY)


def test_unknown_syntax_stays_in_the_title() -> None:
    todo = parse_quick_add("Ask @maria about !soon", today=TUESDAY)

    assert todo.title == "Ask @maria about !soon"
    assert todo.priority is Priority.MEDIUM


def test_a_title_is_required() -> None:
    with pytest.raises(InvalidValue, match="needs a title"):
        parse_quick_add("!high #x @tomorrow", today=TUESDAY)


def test_tod_fr_01_pr_and_jira_urls_become_short_links() -> None:
    title, links = extract_links(
        "Review https://github.com/goshippo/api/pull/42/files and "
        "https://shippo.atlassian.net/browse/CET-7, then https://example.com/doc."
    )

    assert title == "Review goshippo/api#42 and CET-7, then https://example.com/doc."
    assert links == (
        ExternalRef(
            ExternalSystem.GITHUB, "goshippo/api#42", "https://github.com/goshippo/api/pull/42"
        ),
        ExternalRef(ExternalSystem.JIRA, "CET-7", "https://shippo.atlassian.net/browse/CET-7"),
        ExternalRef(ExternalSystem.URL, "https://example.com/doc", "https://example.com/doc"),
    )


def test_short_pr_references_and_repeated_keys() -> None:
    title, links = extract_links("Fix (CET-9) in goshippo/api#7, see CET-9", jira_base_url=JIRA)

    assert title == "Fix (CET-9) in goshippo/api#7, see CET-9"
    assert [link.key for link in links] == ["CET-9", "goshippo/api#7"]  # as they appear


def test_jira_keys_without_a_site_have_no_url() -> None:
    _, links = extract_links("Look at CET-1")

    assert links == (ExternalRef(ExternalSystem.JIRA, "CET-1", None),)


@pytest.mark.parametrize("text", ["Fix UTF-8 parsing", "Use SHA-256", "Read RFC-9457", "x-CET-1"])
def test_standards_are_not_jira_keys(text: str) -> None:
    assert extract_links(text)[1] == ()
