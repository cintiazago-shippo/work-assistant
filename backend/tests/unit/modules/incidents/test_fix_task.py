"""S6.4: resolve, the fix task, the done hint and Waiting for you (INC-FR-07, F2, F1)."""

from datetime import UTC, datetime, timedelta

import pytest

from tests.unit.modules.incidents.fakes import Uow
from work_assistant.modules.incidents.application.fix_task import (
    FixTaskHandler,
    ResolveInvestigation,
    fix_task_description,
)
from work_assistant.modules.incidents.application.ports import Clone, FixTaskDraft, FixTaskRef
from work_assistant.modules.incidents.domain.hypotheses import Evidence, Hypothesis
from work_assistant.modules.incidents.domain.investigation import Investigation
from work_assistant.modules.incidents.domain.runs import InvestigationRun
from work_assistant.modules.incidents.domain.sources import parse_source
from work_assistant.shared_kernel.domain.errors import InvariantViolation
from work_assistant.shared_kernel.testing import FixedClock

NOW = datetime(2026, 12, 22, 16, 0, tzinfo=UTC)
CLONE = Clone("/repos/labels", "labels", "main")


class FakeTasks:
    def __init__(self) -> None:
        self.drafts: list[FixTaskDraft] = []
        self.statuses: dict[str, str] = {}
        self.notes: list[tuple[str, str]] = []

    async def add_note(self, task_id: str, note: str) -> None:
        self.notes.append((task_id, note))

    async def create(self, draft: FixTaskDraft) -> FixTaskRef:
        self.drafts.append(draft)
        task_id = f"task-{len(self.drafts)}"
        self.statuses[task_id] = "backlog"
        return FixTaskRef(task_id, draft.title, "backlog")

    async def status(self, task_id: str) -> FixTaskRef | None:
        found = self.statuses.get(task_id)
        return None if found is None else FixTaskRef(task_id, "Fix: Labels slow", found)


class FakeRepos:
    async def list(self) -> list[Clone]:
        return [CLONE, Clone("/repos/api", "api", "master")]

    async def commit(self, path: str, sha: str | None) -> tuple[str | None, str | None]:
        return None, None


class World:
    def __init__(self) -> None:
        self.uow = Uow()
        self.tasks = FakeTasks()
        self.handler = FixTaskHandler(lambda: self.uow, FixedClock(NOW), self.tasks, FakeRepos())  # type: ignore[arg-type,return-value]

    def opened(self, source: str | None = "CET-9", number: int = 3) -> Investigation:
        item = Investigation.open(
            number=number,
            title="Labels slow",
            at=NOW - timedelta(hours=2),
            source=parse_source(source) if source else None,
        )
        item.pull_events()
        self.uow.investigations.items[item.id] = item
        return item

    def hypothesis(self, item: Investigation, *, agent: bool = True) -> Hypothesis:
        if agent:
            h = Hypothesis.from_run(
                investigation_id=str(item.id), run=1, statement="The cache broke",
                confidence=0.8, evidence=(Evidence("p95 up 4x", url="https://nr/x"),),
                next_check="Check the TTL change", at=NOW,
            )  # fmt: skip
        else:
            h = Hypothesis.mine(investigation_id=str(item.id), statement="DNS", at=NOW)
        h.pull_events()
        self.uow.hypotheses.items[h.id] = h
        return h

    def run(
        self, item: Investigation, *, finished: bool = True, repo: str | None = "labels"
    ) -> None:
        run = InvestigationRun.start(
            investigation_id=str(item.id), number=len(self.uow.runs.items) + 1,
            agent_run_id=f"ar-{len(self.uow.runs.items)}", repo=repo, commit=None,
            repo_note=None, at=NOW - timedelta(hours=1),
        )  # fmt: skip
        if finished:
            run.finish(status="finished", at=NOW - timedelta(minutes=30), summary="done")
        run.pull_events()
        self.uow.runs.items[run.id] = run


@pytest.fixture
def world() -> World:
    return World()


# --- domain -------------------------------------------------------------------------------


def test_status_menu_offers_the_allowed_moves() -> None:
    item = Investigation.open(number=1, title="x", at=NOW)
    assert list(item.allowed_moves) == ["investigating", "mitigated", "resolved"]
    item.resolve(at=NOW, root_cause_md=None, unknown=True)
    assert list(item.allowed_moves) == ["investigating", "closed"]
    item.move("closed", at=NOW)
    assert list(item.allowed_moves) == ["investigating"]


def test_inc_fr_07_a_fix_task_needs_a_known_root_cause() -> None:
    item = Investigation.open(number=1, title="x", at=NOW)
    with pytest.raises(InvariantViolation):
        item.link_fix_task("t", "Fix: x", at=NOW)
    item.resolve(at=NOW, root_cause_md=None, unknown=True)
    with pytest.raises(InvariantViolation):
        item.link_fix_task("t", "Fix: x", at=NOW)


def test_description_carries_root_cause_evidence_and_next_check(world: World) -> None:
    item = world.opened()
    h = world.hypothesis(item)
    item.mark_root_cause(str(h.id), h.statement, at=NOW)
    text = fix_task_description(item, h)
    assert text.splitlines()[:3] == ["## Root cause", "", "The cache broke"]
    assert "- [p95 up 4x](https://nr/x)" in text
    assert "## Next check\n\nCheck the TTL change" in text
    assert text.endswith("From investigation #3")


# --- resolve ------------------------------------------------------------------------------


async def test_f2_resolve_with_root_cause_or_unknown(world: World) -> None:
    item = world.opened()
    with pytest.raises(InvariantViolation):
        await world.handler.resolve(ResolveInvestigation(str(item.id), None, "  "))

    view = await world.handler.resolve(ResolveInvestigation(str(item.id), None, None, True))

    assert (view.status, view.root_cause, view.allowed_moves) == (
        "resolved", "Unknown", ("investigating", "closed"),
    )  # fmt: skip
    assert item.resolved_at == NOW


# --- create fix task ----------------------------------------------------------------------


async def test_inc_fr_07_create_fix_task_from_the_marked_hypothesis(world: World) -> None:
    item = world.opened()
    h = world.hypothesis(item)
    item.mark_root_cause(str(h.id), h.statement, at=NOW)
    world.run(item)

    view = await world.handler.create(str(item.id))

    draft = world.tasks.drafts[0]
    assert draft.title == "Fix: Labels slow"
    assert (draft.jira_key, draft.jira_url) == ("CET-9", item.sources[0].url)
    assert draft.repo == CLONE
    assert draft.investigation_id == str(item.id)
    assert "Check the TTL change" in draft.description_md
    assert (view.fix_task_id, view.fix_task_title, view.fix_task_done) == (
        "task-1", "Fix: Labels slow", False,
    )  # fmt: skip

    again = await world.handler.create(str(item.id))
    assert again.fix_task_id == "task-1"
    assert len(world.tasks.drafts) == 1


async def test_inc_fr_07_without_a_root_cause_or_repo(world: World) -> None:
    item = world.opened(source=None)
    with pytest.raises(InvariantViolation):
        await world.handler.create(str(item.id))

    item.edit(at=NOW, root_cause_md="A bad deploy")
    world.run(item, repo="gone")
    await world.handler.create(str(item.id))

    draft = world.tasks.drafts[0]
    assert (draft.jira_key, draft.repo) == (None, None)
    assert "## Evidence" not in draft.description_md


async def test_p4_done_hint_follows_the_task_and_never_resolves(world: World) -> None:
    item = world.opened()
    item.edit(at=NOW, root_cause_md="Cache")
    await world.handler.create(str(item.id))

    world.tasks.statuses["task-1"] = "done"
    await world.handler.task_changed("task-1")
    assert (item.fix_task_done, item.status) == (True, "open")

    world.tasks.statuses["task-1"] = "in_progress"
    await world.handler.task_changed("task-1")
    assert item.fix_task_done is False

    await world.handler.task_changed("someone-elses-task")  # ignored


# --- waiting for you ----------------------------------------------------------------------


async def test_f1_investigation_ready_waits_for_me(world: World) -> None:
    ready = world.opened()
    world.hypothesis(ready)
    world.hypothesis(ready)
    world.hypothesis(ready, agent=False)
    world.run(ready)

    running = world.opened(number=4)
    world.hypothesis(running)
    world.run(running, finished=False)

    marked = world.opened(number=5)
    h = world.hypothesis(marked)
    marked.mark_root_cause(str(h.id), h.statement, at=NOW)
    world.run(marked)

    no_run = world.opened(number=6)
    world.hypothesis(no_run)

    waiting = await world.handler.waiting()

    assert [(w.number, w.hypotheses) for w in waiting] == [(3, 2)]
