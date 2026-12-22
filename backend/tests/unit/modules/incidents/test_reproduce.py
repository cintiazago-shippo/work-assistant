"""S6.5: the bug reproducer — branch, verdict, start rules and the fix task (INC-FR-06)."""

from datetime import UTC, datetime

import pytest

from tests.unit.modules.incidents.fakes import Uow
from tests.unit.modules.incidents.test_analysis import FakeAgent, FakeRepos
from tests.unit.modules.incidents.test_fix_task import FakeTasks
from work_assistant.modules.incidents.application.fix_task import FixTaskHandler
from work_assistant.modules.incidents.application.ports import AgentResult, CheckResult
from work_assistant.modules.incidents.application.reproduce import ReproduceHandler, StartRepro
from work_assistant.modules.incidents.domain.hypotheses import Evidence, Hypothesis
from work_assistant.modules.incidents.domain.investigation import Investigation
from work_assistant.modules.incidents.domain.runs import (
    FailingTestWritten,
    InvestigationRun,
    repro_branch,
    tail,
    verdict,
)
from work_assistant.modules.incidents.domain.sources import parse_source
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.testing import FixedClock

NOW = datetime(2026, 12, 22, 17, 0, tzinfo=UTC)
CLONE = "/p/label-service"
FAILURE = "AssertionError: rating.quote called 3 times, expected 1"
OUTPUT = {
    "summary": "A test that buys one label and counts quote calls.",
    "reproduced": True,
    "test_path": "tests/labels/test_purchase_quotes.py",
    "test_name": "test_purchase_quotes_once",
    "test_command": "pytest tests/labels/test_purchase_quotes.py -q",
    "failure": FAILURE,
    "why": "The cache is gone, so each purchase re-quotes.",
}


class FakeChecker:
    def __init__(self, result: CheckResult) -> None:
        self.result = result
        self.calls: list[tuple[str, str]] = []

    async def run(self, path: str, command: str) -> CheckResult:
        self.calls.append((path, command))
        return self.result


def failing() -> CheckResult:
    return CheckResult(1, f"F\n{FAILURE}\n1 failed in 0.84s", "5e0b9d1" + "0" * 33)


class World:
    def __init__(self, check: CheckResult | None = None) -> None:
        self.uow = Uow()
        self.agent = FakeAgent()
        self.tasks = FakeTasks()
        self.checker = FakeChecker(check or failing())
        self.handler = ReproduceHandler(
            uow=lambda: self.uow,  # type: ignore[arg-type,return-value]
            clock=FixedClock(NOW),
            agent=self.agent,
            repos=FakeRepos(),
            checker=self.checker,
            tasks=self.tasks,
        )
        item = Investigation.open(
            number=12, title="Labels slow", at=NOW, source=parse_source("CET-9")
        )
        item.edit(at=NOW, root_cause_md="Deploy #402 removed the quote cache")
        item.pull_events()
        self.uow.investigations.items[item.id] = item
        self.item = item

    def finish_agent(self, run_id: str = "run_1", **over: object) -> None:
        self.agent.results[run_id] = AgentResult(
            status="succeeded", reason=None, output={**OUTPUT, **over}, cost_usd=1.12,
            workspace_path="/home/.work-assistant/worktrees/r1", branch="wa/inv-12-repro",
        )  # fmt: skip

    def run(self) -> InvestigationRun:
        run: InvestigationRun = next(iter(self.uow.runs.items.values()))
        return run


# --- domain -------------------------------------------------------------------------------


def test_repro_branch_names() -> None:
    assert [repro_branch(12, n) for n in (1, 2, 3)] == [
        "wa/inv-12-repro", "wa/inv-12-repro-2", "wa/inv-12-repro-3",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("reproduced", "code", "output", "expected"),
    [
        (True, 1, f"x\n{FAILURE}\n", "fails_as_expected"),
        (True, 0, "1 passed", "not_reproduced"),
        (False, 1, FAILURE, "not_reproduced"),
        (True, 2, "ImportError: no module named labels", "fails_otherwise"),
        (True, None, "not an allowed test runner", "could_not_run"),
    ],
)
def test_inc_fr_06_verdict(reproduced: bool, code: int | None, output: str, expected: str) -> None:
    assert (
        verdict(reproduced=reproduced, exit_code=code, output=output, failure=FAILURE) == expected
    )


def test_output_keeps_the_last_60_lines() -> None:
    text = "\n".join(str(n) for n in range(100))
    assert tail(text).splitlines() == [str(n) for n in range(40, 100)]


# --- start --------------------------------------------------------------------------------


async def test_inc_fr_06_start_on_the_root_cause_one_at_a_time() -> None:
    world = World()
    iid = str(world.item.id)
    with pytest.raises(InvalidValue):
        await world.handler.start(StartRepro(iid, "/elsewhere"))

    run = await world.handler.start(StartRepro(iid, CLONE, "a1c9e07"))

    started = world.agent.started[0]
    assert (started["branch"], started["repo"], started["commit"]) == (
        "wa/inv-12-repro", CLONE, "a1c9e07" + "0" * 33,
    )  # fmt: skip
    assert started["files"][0] == "target.md"
    assert "Deploy #402 removed the quote cache" in started["text"]["target.md"]
    assert (run.profile, run.number, run.branch, run.hypothesis_id) == (
        "reproducer", 1, "wa/inv-12-repro", None,
    )  # fmt: skip
    with pytest.raises(InvariantViolation):
        await world.handler.start(StartRepro(iid, CLONE))


async def test_inc_fr_06_on_a_hypothesis_needs_it_not_rejected() -> None:
    world = World()
    iid = str(world.item.id)
    h = Hypothesis.from_run(
        investigation_id=iid, run=1, statement="USPS is slower", confidence=0.3,
        evidence=(Evidence("p95 4 s"),), next_check="USPS latency by hour", at=NOW,
    )  # fmt: skip
    h.pull_events()
    world.uow.hypotheses.items[h.id] = h

    await world.handler.start(StartRepro(iid, CLONE, hypothesis_id=str(h.id)))
    assert "USPS is slower" in world.agent.started[0]["text"]["target.md"]
    assert world.run().hypothesis_id == str(h.id)

    h.set_status("rejected", at=NOW)
    world.finish_agent()
    await world.handler.finished("run_1")
    with pytest.raises(InvariantViolation):
        await world.handler.start(StartRepro(iid, CLONE, hypothesis_id=str(h.id)))


async def test_inc_fr_06_needs_a_root_cause_without_a_hypothesis() -> None:
    world = World()
    world.item.root_cause_md = None
    with pytest.raises(InvariantViolation):
        await world.handler.start(StartRepro(str(world.item.id), CLONE))


async def test_numbers_and_branches_follow_earlier_reproducer_runs() -> None:
    world = World()
    iid = str(world.item.id)
    await world.handler.start(StartRepro(iid, CLONE))
    world.finish_agent()
    await world.handler.finished("run_1")
    run = await world.handler.start(StartRepro(iid, CLONE))
    assert (run.number, run.branch) == (2, "wa/inv-12-repro-2")


# --- finished -----------------------------------------------------------------------------


async def test_inc_fr_06_the_app_runs_the_test_again_and_records_the_verdict() -> None:
    world = World()
    await world.handler.start(StartRepro(str(world.item.id), CLONE))
    world.finish_agent()

    await world.handler.finished("run_1")
    await world.handler.finished("run_1")  # a second event changes nothing

    run = world.run()
    assert world.checker.calls == [
        ("/home/.work-assistant/worktrees/r1", OUTPUT["test_command"]),
    ]
    assert run.status == "finished"
    assert run.commit == "5e0b9d1" + "0" * 33
    assert run.repro is not None
    assert (run.repro.verdict, run.repro.test_name) == (
        "fails_as_expected", "test_purchase_quotes_once",
    )  # fmt: skip
    assert FAILURE in run.repro.output
    entries = list(world.uow.timeline.items.values())
    assert [e.what for e in entries] == ["Failing test on wa/inv-12-repro (fails as expected)"]
    assert world.tasks.notes == []  # no fix task yet


async def test_a_failure_for_another_reason_is_not_a_reproduction() -> None:
    world = World(CheckResult(2, "ImportError: cannot import name 'quote'", None))
    await world.handler.start(StartRepro(str(world.item.id), CLONE))
    world.finish_agent()
    await world.handler.finished("run_1")
    run = world.run()
    assert run.repro is not None
    assert run.repro.verdict == "fails_otherwise"
    assert world.uow.timeline.items  # still on the timeline, with its verdict


async def test_a_failed_run_records_why() -> None:
    world = World()
    await world.handler.start(StartRepro(str(world.item.id), CLONE))
    world.agent.results["run_1"] = AgentResult("failed", "budget", None, 5.0)
    await world.handler.finished("run_1")
    run = world.run()
    assert (run.status, run.reason, run.repro) == ("failed", "budget", None)
    assert world.checker.calls == []


def test_activity_only_for_a_test_that_fails_as_expected() -> None:
    run = InvestigationRun.start(
        investigation_id="i", number=1, agent_run_id="a", repo=None, commit=None,
        repo_note=None, at=NOW, profile="reproducer", branch="wa/inv-1-repro",
    )  # fmt: skip
    with pytest.raises(InvariantViolation):
        run.failing_test_written(investigation_number=1, title="x", at=NOW)


# --- the fix task -------------------------------------------------------------------------


async def test_s6_5_q3_an_existing_fix_task_gets_a_note() -> None:
    world = World()
    world.item.fix_task_id = "task-9"
    await world.handler.start(StartRepro(str(world.item.id), CLONE))
    world.finish_agent()
    await world.handler.finished("run_1")
    [(task_id, note)] = world.tasks.notes
    assert task_id == "task-9"
    assert "`wa/inv-12-repro` at `5e0b9d100000` (local, not pushed)" in note
    assert f"Fails with: {FAILURE}" in note


async def test_p7_create_fix_task_includes_the_failing_test() -> None:
    world = World()
    await world.handler.start(StartRepro(str(world.item.id), CLONE))
    world.finish_agent()
    await world.handler.finished("run_1")
    fix = FixTaskHandler(lambda: world.uow, FixedClock(NOW), world.tasks, FakeRepos())  # type: ignore[arg-type,return-value]

    await fix.create(str(world.item.id))

    description = world.tasks.drafts[0].description_md
    assert "## Failing test" in description
    assert (
        "- Test: `tests/labels/test_purchase_quotes.py::test_purchase_quotes_once`" in description
    )
    assert world.tasks.drafts[0].repo is None  # no investigator run read a clone


def test_failing_test_written_is_an_activity() -> None:
    event = FailingTestWritten(
        aggregate_id="r", occurred_at=NOW, investigation_id="i", investigation_number=12,
        title="Labels slow", branch="wa/inv-12-repro",
    )  # fmt: skip
    assert event.activity().summary == "Wrote a failing test for #12 · Labels slow"
