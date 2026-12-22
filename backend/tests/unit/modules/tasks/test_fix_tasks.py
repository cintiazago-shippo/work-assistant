"""S6.4: Tasks' FIX_TASKS facade — a task from an investigation's root cause (INC-FR-07)."""

from tests.unit.modules.tasks.test_use_cases import NOW, World
from work_assistant.modules.tasks.application.fix_tasks import FixTaskRequest, FixTasksHandler
from work_assistant.modules.tasks.domain.task import JiraSnapshot, Task, TaskStatus
from work_assistant.shared_kernel.domain.values import WorkItemRef
from work_assistant.shared_kernel.testing import FixedClock

ORIGIN = WorkItemRef("incidents", "investigation", "inv-1")


def request(**kw: object) -> FixTaskRequest:
    values: dict[str, object] = {
        "title": "Fix: Labels slow",
        "description_md": "## Root cause\n\nThe cache broke\n\nFrom investigation #3",
        "origin": ORIGIN,
        "note": "Root cause (investigation #3): The cache broke",
    }
    return FixTaskRequest(**(values | kw))  # type: ignore[arg-type]


async def test_inc_fr_07_creates_a_backlog_task_with_its_origin_and_repo() -> None:
    world = World()
    fix = FixTasksHandler(lambda: world.uow, FixedClock(NOW))

    made = await fix.create(
        request(repo_path="/r/labels", repo_name="labels", repo_base_branch="main")
    )

    task = next(iter(world.uow.store.values()))
    assert (made.title, made.status, made.existing) == ("Fix: Labels slow", "backlog", False)
    assert task.status is TaskStatus.BACKLOG
    assert task.origin == ORIGIN
    assert "From investigation #3" in task.description_md
    assert [r.name for r in task.repos] == ["labels"]
    assert (await fix.status(made.task_id)) == made


async def test_inc_fr_07_links_the_jira_tickets_open_task_instead() -> None:
    world = World()
    existing = Task.create(
        title="CET-9 Labels slow", at=NOW, jira=JiraSnapshot(key="CET-9", url="https://j/CET-9")
    )
    existing.pull_events()
    world.uow.store[existing.id] = existing
    fix = FixTasksHandler(lambda: world.uow, FixedClock(NOW))

    made = await fix.create(request(jira_key="CET-9", jira_url="https://j/CET-9"))

    assert (made.task_id, made.existing) == (str(existing.id), True)
    assert len(world.uow.store) == 1
    assert existing.origin == ORIGIN
    assert "Root cause (investigation #3)" in existing.notes_md


async def test_status_of_an_unknown_task_is_none() -> None:
    fix = FixTasksHandler(lambda: World().uow, FixedClock(NOW))
    assert await fix.status("not-an-id") is None
