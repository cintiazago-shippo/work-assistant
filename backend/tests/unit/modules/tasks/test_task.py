"""Task aggregate (F3, 03 Domain): creation, edits, status, outcomes."""

from datetime import UTC, datetime, timedelta

import pytest

from work_assistant.modules.tasks.application.done import pr_refs
from work_assistant.modules.tasks.domain.task import (
    JiraSnapshot,
    OutcomeAdded,
    OutcomeRemoved,
    OutcomeSource,
    Task,
    TaskCreated,
    TaskEdited,
    TaskStatus,
    TaskStatusChanged,
)
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation, NotFound
from work_assistant.shared_kernel.domain.values import ExternalSystem, OutcomeKind, WorkItemRef

NOW = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)
LATER = NOW + timedelta(minutes=5)
CET_88 = JiraSnapshot(
    key="CET-88",
    url="https://shippo.atlassian.net/browse/CET-88",
    status="To Do",
    project="CET",
    labels=("whatnot",),
)
PR = "https://github.com/goshippo/api/pull/12"


def task(**kwargs: object) -> Task:
    created = Task.create(title="Partner instrumentation", at=NOW, **kwargs)  # type: ignore[arg-type]
    created.pull_events()
    return created


def test_tsk_fr_01_a_task_from_jira_starts_in_backlog_and_logs_activity() -> None:
    created = Task.create(
        title="  Partner   instrumentation ", description_md=" AC: x ", jira=CET_88, at=NOW
    )

    assert (created.title, created.description_md, created.status) == (
        "Partner instrumentation",
        "AC: x",
        TaskStatus.BACKLOG,
    )
    [event] = created.pull_events()
    assert isinstance(event, TaskCreated)
    record = event.activity()
    assert (record.kind, record.summary, record.metadata) == (
        "tasks.task_created",
        "New task CET-88 Partner instrumentation",
        {"jira_key": "CET-88"},
    )
    assert record.item == WorkItemRef("tasks", "task", str(created.id))
    assert CET_88.ref().system is ExternalSystem.JIRA


@pytest.mark.parametrize("title", ["", "   ", "x" * 201])
def test_invalid_titles_are_rejected(title: str) -> None:
    with pytest.raises(InvalidValue):
        Task.create(title=title, at=NOW)


def test_edit_changes_only_what_differs() -> None:
    item = task()
    item.edit(title="Partner instrumentation", at=LATER)
    assert item.pull_events() == []

    item.edit(notes_md="remember the dashboard", description_md="new", at=LATER)
    assert (item.notes_md, item.description_md, item.updated_at) == (
        "remember the dashboard",
        "new",
        LATER,
    )
    assert [type(e) for e in item.pull_events()] == [TaskEdited]


def test_any_status_can_follow_any_other_and_each_change_is_logged() -> None:
    item = task()
    item.move_to(TaskStatus.IN_PROGRESS, LATER)
    item.move_to(TaskStatus.IN_PROGRESS, LATER)  # no change
    item.move_to(TaskStatus.BACKLOG, LATER)

    events = item.pull_events()
    assert [(e.previous, e.status) for e in events if isinstance(e, TaskStatusChanged)] == [
        (TaskStatus.BACKLOG, TaskStatus.IN_PROGRESS),
        (TaskStatus.IN_PROGRESS, TaskStatus.BACKLOG),
    ]
    assert events[0].activity().summary == "Partner instrumentation: backlog → in_progress"  # type: ignore[attr-defined]


def test_a_task_cannot_be_done_while_an_agent_run_is_active() -> None:
    item = task()
    item.active_run_ids = ("run_1",)
    with pytest.raises(InvariantViolation, match="still running") as error:
        item.move_to(TaskStatus.DONE, LATER)
    assert error.value.code == "TASK_RUN_ACTIVE"
    item.move_to(TaskStatus.CANCELLED, LATER)  # cancelling is fine


def test_tsk_fr_07_outcomes_are_added_once_and_removed() -> None:
    item = task()
    added = item.add_outcome(kind=OutcomeKind.PULL_REQUEST, title="", url=PR, at=LATER)

    assert added.outcome.title == PR  # the link when there's no title
    assert added.outcome.ref is not None
    assert added.outcome.ref.system is ExternalSystem.GITHUB
    assert added.source is OutcomeSource.ME
    [event] = item.pull_events()
    assert isinstance(event, OutcomeAdded)
    assert event.activity().metadata == {"outcome_kind": "pull_request", "url": PR}

    with pytest.raises(InvariantViolation, match="already an outcome"):
        item.add_outcome(kind=OutcomeKind.PULL_REQUEST, title="again", url=PR, at=LATER)
    note = item.add_outcome(
        kind=OutcomeKind.SUMMARY, title="What changed", content_md="Added a tab", at=LATER
    )
    assert note.outcome.ref is None

    item.remove_outcome(added.id, LATER)
    assert [o.id for o in item.outcomes] == [note.id]
    assert isinstance(item.pull_events()[-1], OutcomeRemoved)
    with pytest.raises(NotFound):
        item.remove_outcome(added.id, LATER)


@pytest.mark.parametrize(
    ("url", "content"),
    [("javascript:alert(1)", None), (None, None), (None, "   ")],
)
def test_an_outcome_needs_an_http_link_or_text(url: str | None, content: str | None) -> None:
    with pytest.raises(InvalidValue):
        task().add_outcome(kind=OutcomeKind.OTHER, title="x", url=url, content_md=content, at=LATER)


def test_s3_5_2_done_at_follows_the_status() -> None:
    item = task()
    assert item.done_at is None
    item.move_to(TaskStatus.DONE, LATER)
    assert item.done_at == LATER
    item.move_to(TaskStatus.IN_PROGRESS, LATER + timedelta(hours=1))
    assert item.done_at is None


def test_s3_5_2_pr_refs_from_outcomes() -> None:
    item = task()
    item.add_outcome(
        kind=OutcomeKind.PULL_REQUEST,
        title="PR",
        at=LATER,
        url="https://github.com/goshippo/rating/pull/233",
    )
    item.add_outcome(kind=OutcomeKind.DOCUMENT, title="Doc", at=LATER, url="https://x.dev/doc")
    item.add_outcome(
        kind=OutcomeKind.PULL_REQUEST,
        title="Same PR",
        at=LATER,
        url="https://github.com/goshippo/rating/pull/233/files",
    )
    assert pr_refs(item) == ("goshippo/rating#233",)
