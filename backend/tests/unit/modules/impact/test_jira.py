"""Jira tickets and links (F8 IMP-FR-02; M3.5-D12..D15; S3.5.2)."""

from dataclasses import replace
from datetime import date

import pytest

from tests.unit.modules.impact.test_import import World, at, detail, ref
from work_assistant.modules.impact.application.ports import AppTask, Ticket
from work_assistant.modules.impact.application.report import (
    ListDeliveriesHandler,
    ListTicketsHandler,
    Period,
    SummaryHandler,
)
from work_assistant.modules.impact.domain.delivery import DeliverySource, TicketRole
from work_assistant.modules.impact.domain.import_run import ImportFinished
from work_assistant.modules.impact.domain.metrics import jira_keys

NOV = Period(date(2026, 11, 1), date(2026, 11, 30))


def ticket(key: str, kind: str = "Task", day: int = 20, **over: object) -> Ticket:
    fields: dict[str, object] = {
        "key": key,
        "url": f"https://shippo.atlassian.net/browse/{key}",
        "title": f"Ticket {key}",
        "issue_type": kind,
        "priority": "High",
        "points": None,
        "project": key.split("-", maxsplit=1)[0],
        "status_category": "Done",
        "created_at": None,
        "resolved_at": at(date(2026, 11, day)),
        "assignee": "Cintia Oliveira Zago",
    }
    return Ticket(**{**fields, **over})  # type: ignore[arg-type]


def test_jira_keys_in_title_branch_and_body() -> None:
    assert jira_keys(
        "ATP-7829: pin the image",
        "atp-7829-pin-python",
        "Also fixes CET-12. Uses UTF-8 and SHA-256, see ISO-8601; not abc-1 or X-1.",
    ) == ("ATP-7829", "CET-12")
    assert jira_keys("Fix", "main", "") == ()


@pytest.fixture
def world() -> World:
    w = World()
    epic = ticket("ATP-9000", "Epic", 25, assignee="Ana")
    story = ticket("ATP-9002", "Story", 15, assignee="Ana", parent_key="ATP-9000")
    sub = ticket("ATP-9003", "Sub-task", 16, parent_key="ATP-9001")
    task = ticket("ATP-9001", "Task", 12, points=3.0, epic_link="ATP-9000")
    w.jira.mine = {"assignee": [task, sub], "copilot": [epic, story]}
    w.jira.others = [
        ticket("CET-77", day=13, assignee="Bob"),
        ticket("CET-90", "Task", 3, status_category="In Progress", resolved_at=None),
    ]
    nov = date(2026, 11, 20)
    w.github.merged = [ref(1, nov), ref(2, date(2026, 11, 22))]
    w.github.details = {
        1: replace(detail(1, date(2026, 11, 18)), head_ref="atp-9001-parse", body="Fixes CET-77."),
        2: replace(detail(2, date(2026, 11, 20)), head_ref="main", body="UTF-8 and CET-90"),
    }
    return w


async def test_m3_5_d12_d15_my_tickets_as_assignee_copilot_and_via_pr(world: World) -> None:
    await world.importer()

    tickets = {
        d.external_id: d
        for d in world.store.deliveries.values()
        if d.source is DeliverySource.JIRA_ISSUE
    }
    assert set(tickets) == {"ATP-9000", "ATP-9001", "ATP-9002", "ATP-9003", "CET-77"}
    roles = {k: d.ticket.role for k, d in tickets.items() if d.ticket}
    assert roles == {
        "ATP-9000": TicketRole.COPILOT,  # a Done Epic counts (M3.5-D15)
        "ATP-9001": TicketRole.ASSIGNEE,
        "ATP-9002": TicketRole.COPILOT,
        "ATP-9003": TicketRole.ASSIGNEE,
        "CET-77": TicketRole.VIA_PR,  # someone else's, mentioned by my PR
    }
    epics = {k: d.ticket.epic_key for k, d in tickets.items() if d.ticket}
    assert epics == {
        "ATP-9000": None,  # an Epic has no epic
        "ATP-9001": "ATP-9000",  # Epic Link
        "ATP-9002": "ATP-9000",  # parent is the Epic
        "ATP-9003": "ATP-9000",  # a sub-task: its parent's epic
        "CET-77": None,
    }
    assert tickets["ATP-9001"].ticket is not None
    assert tickets["ATP-9001"].ticket.points == 3.0
    # PR links keep real tickets only (CET-90 exists but isn't Done: linked, not imported)
    prs = world.store.deliveries
    assert prs["goshippo/rating#1"].jira_keys == ("ATP-9001", "CET-77")
    assert prs["goshippo/rating#2"].jira_keys == ("CET-90",)
    assert prs["goshippo/rating#1"].head_ref == "atp-9001-parse"
    finished = [e for e in world.store.events if isinstance(e, ImportFinished)]
    assert finished[-1].tickets == 5
    assert "5 tickets" in finished[-1].activity().summary


async def test_older_prs_are_read_once_more_for_their_keys(world: World) -> None:
    world.jira.unavailable = True  # first run: GitHub only, links wait for Jira
    await world.importer()
    run = world.store.run
    assert run is not None
    assert run.jira_error == "Jira: connect Atlassian in Settings → Integrations"
    assert run.last_error is None  # GitHub went on
    assert world.store.deliveries["goshippo/rating#1"].jira_keys is None

    world.jira.unavailable = False
    world.github.texts = {1: ("atp-9001-parse", ""), 2: ("main", "")}
    await world.importer()
    assert sorted(world.github.text_calls) == [1, 2]
    assert world.store.deliveries["goshippo/rating#1"].jira_keys == ("ATP-9001",)
    assert world.store.run is not None
    assert world.store.run.jira_error is None
    # Jira's own backfill ran although GitHub's cursor had moved on
    assert "ATP-9000" in world.store.deliveries

    world.github.text_calls.clear()
    await world.importer()
    assert world.github.text_calls == []  # read once


async def test_imp_fr_02_tickets_with_prs_and_task_and_the_summary(world: World) -> None:
    await world.importer()
    world.app.tasks = [
        AppTask("task_1", "Parse events", at(date(2026, 11, 21)), "ATP-9001", (), 3, 0.42),
        AppTask("task_2", "Rates", at(date(2026, 10, 2)), None, ("goshippo/rating#2",), 1, 0.1),
    ]
    tickets = await world.reader(ListTicketsHandler)(NOV)
    by_key = {t.key: t for t in tickets}
    assert [p.external_id for p in by_key["ATP-9001"].prs] == ["goshippo/rating#1"]
    assert by_key["ATP-9001"].task is not None
    assert by_key["ATP-9001"].task.title == "Parse events"
    assert by_key["CET-77"].role == "via_pr"
    assert by_key["ATP-9000"].issue_type == "Epic"

    prs = {d.external_id: d for d in await world.reader(ListDeliveriesHandler)(NOV)}
    assert prs["goshippo/rating#2"].task is not None  # through the task's PR outcome
    assert prs["goshippo/rating#1"].jira_keys == ["ATP-9001", "CET-77"]

    summary = await world.reader(SummaryHandler)(
        NOV, previous=Period(date(2026, 10, 1), date(2026, 10, 31))
    )
    n = summary.numbers
    assert (n.tickets_done, n.tasks_done, n.agent_runs, n.agent_cost_usd) == (5, 1, 3, 0.42)
    assert summary.previous is not None
    assert summary.previous.tasks_done == 1
