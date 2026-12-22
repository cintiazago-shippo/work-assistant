"""S6.3: the investigator, hypotheses and the timeline (INC-FR-03, 04, 05; INC-NFR-02)."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tests.unit.modules.incidents.fakes import Uow
from work_assistant.modules.incidents.application.analysis import (
    EvidenceInput,
    HypothesesHandler,
    InvestigateHandler,
    TimelineHandler,
    apply_output,
    context_files,
    suggest,
)
from work_assistant.modules.incidents.application.ports import (
    AgentResult,
    Clone,
    ContextFile,
    SourceRead,
)
from work_assistant.modules.incidents.application.signals import SignalsHandler
from work_assistant.modules.incidents.domain.hypotheses import Evidence, Hypothesis, ranked
from work_assistant.modules.incidents.domain.investigation import (
    Investigation,
    InvestigationStatusChanged,
    RootCauseMarked,
)
from work_assistant.modules.incidents.domain.runs import InvestigationRun
from work_assistant.modules.incidents.domain.signals import Draft, Signal
from work_assistant.modules.incidents.domain.sources import SourceRef, parse_source
from work_assistant.modules.incidents.domain.timeline import TimelineDraft, TimelineEntry
from work_assistant.modules.incidents.infrastructure.source_reader import timeline_of
from work_assistant.shared_kernel.domain.errors import (
    ConcurrencyConflict,
    InvalidValue,
    InvariantViolation,
)
from work_assistant.shared_kernel.testing import FixedClock

NOW = datetime(2026, 12, 22, 14, 0, tzinfo=UTC)


def opened(uow: Uow) -> Investigation:
    item = Investigation.open(number=1, title="Labels slow", at=NOW, source=parse_source("CET-9"))
    item.pull_events()
    uow.investigations.items[item.id] = item
    return item


# --- domain -------------------------------------------------------------------------------


def test_inc_fr_04_hypothesis_rules() -> None:
    mine = Hypothesis.mine(investigation_id="i", statement="  The  cache   broke ", at=NOW)
    assert (mine.statement, mine.added_by, mine.confidence, mine.run) == (
        "The cache broke", "me", 0.5, None,
    )  # fmt: skip
    with pytest.raises(InvalidValue):
        Hypothesis.mine(investigation_id="i", statement=" ", at=NOW)
    with pytest.raises(InvalidValue):
        Hypothesis.mine(investigation_id="i", statement="x", at=NOW, confidence=1.2)
    with pytest.raises(InvalidValue):
        Hypothesis.from_run(
            investigation_id="i", run=1, statement="x", confidence=0.5, evidence=(),
            next_check="", at=NOW,
        )  # fmt: skip
    with pytest.raises(InvalidValue):
        Evidence("x", url="ftp://x")
    agent = Hypothesis.from_run(
        investigation_id="i", run=1, statement="Deploy #402", confidence=0.784,
        evidence=(Evidence("error rate 0.2% → 3.1%"),), next_check="compare", at=NOW,
    )  # fmt: skip
    assert (agent.confidence, agent.run_may_update) == (0.78, True)
    agent.update_from_run(run=2, confidence=0.9, evidence=(), next_check="", at=NOW)
    assert (agent.confidence, agent.updated_by_run, agent.next_check) == (0.9, 2, "compare")
    agent.edit(at=NOW, statement="Deploy #402 removed the cache")
    assert agent.edited
    assert not agent.run_may_update
    with pytest.raises(InvariantViolation):
        agent.update_from_run(run=3, confidence=0.1, evidence=(), next_check="", at=NOW)
    mine.set_status("rejected", at=NOW)
    later = Hypothesis.mine(investigation_id="i", statement="USPS", at=NOW + timedelta(1))
    assert [h.statement for h in ranked([mine, later, agent])] == [
        "Deploy #402 removed the cache", "USPS", "The cache broke",
    ]  # fmt: skip
    with pytest.raises(InvalidValue):
        mine.set_status("maybe", at=NOW)


def test_inc_fr_04_one_root_cause_on_the_investigation() -> None:
    item = Investigation.open(number=3, title="Labels slow", at=NOW)
    item.pull_events()
    item.mark_root_cause("hypothesis_a", "Deploy #402 removed the cache", at=NOW)
    events = item.pull_events()
    marked = next(e for e in events if isinstance(e, RootCauseMarked))
    assert (
        marked.activity().summary == "Marked the root cause of #3 · Deploy #402 removed the cache"
    )
    item.mark_root_cause("hypothesis_b", "USPS slower", at=NOW)
    assert (item.root_cause_hypothesis_id, item.root_cause_md) == ("hypothesis_b", "USPS slower")
    item.edit(at=NOW, root_cause_md="USPS slower since 10:30")
    assert item.root_cause_md == "USPS slower since 10:30"
    item.unmark_root_cause(at=NOW)
    assert item.root_cause_hypothesis_id is None
    assert item.root_cause_md is None


def test_status_changes_are_events_for_the_timeline() -> None:
    item = Investigation.open(number=1, title="x", at=NOW)
    item.pull_events()
    item.start_investigating(at=NOW)
    item.start_investigating(at=NOW)  # only from open
    item.move("mitigated", at=NOW)
    changes = [
        (e.previous, e.status)
        for e in item.pull_events()
        if isinstance(e, InvestigationStatusChanged)
    ]
    assert changes == [("open", "investigating"), ("investigating", "mitigated")]


def test_timeline_entries() -> None:
    with pytest.raises(InvalidValue):
        TimelineEntry.new(
            investigation_id="i", kind="me", created=NOW,
            draft=TimelineDraft(datetime(2026, 12, 22), "naive"),
        )  # fmt: skip
    source = TimelineEntry.new(
        investigation_id="i", kind="source", created=NOW, draft=TimelineDraft(NOW, "Deploy")
    )
    with pytest.raises(InvariantViolation):
        source.edit(at=NOW, when=None, what="x", url=None)


def test_source_timeline_from_drafts() -> None:
    drafts = [
        Draft("deployments", "1 deployment", data={"events": [
            {"at": "2026-12-22T13:35:00+00:00", "what": "#402", "commit": "a1c9e07f"},
            {"at": None, "what": "unknown time"},
        ]}),
        Draft("incident", "INC-221 · Labels slow", at=NOW, url="https://app.incident.io/x"),
        Draft("timeline", "Timeline", data={"items": [
            {"at": "2026-12-22T13:40:00+00:00", "what": "Incident reported"}
        ]}),
        Draft("ticket", "CET-9", at=NOW),
    ]  # fmt: skip
    assert [(t.at.strftime("%H:%M"), t.what) for t in timeline_of(drafts)] == [
        ("13:35", "Deploy: #402 (a1c9e07)"),
        ("14:00", "Incident reported: INC-221 · Labels slow"),
        ("13:40", "Incident reported"),
    ]


# --- hypotheses and the timeline handlers -------------------------------------------------


async def test_inc_fr_04_hypotheses_handler() -> None:
    uow = Uow()
    item = opened(uow)
    iid = str(item.id)
    handler = HypothesesHandler(lambda: uow, FixedClock(NOW))  # type: ignore[arg-type,return-value]
    a = await handler.add(
        iid, statement="Deploy #402", confidence=0.8,
        evidence=[EvidenceInput("errors start at 13:39")],
    )  # fmt: skip
    b = await handler.add(iid, statement="USPS slower", confidence=0.4)
    listed = await handler.list(iid)
    assert [h.statement for h in listed.items] == ["Deploy #402", "USPS slower"]

    marked = await handler.mark_root_cause(iid, a.id)
    assert (marked.root_cause_id, marked.root_cause_md) == (a.id, "Deploy #402")
    assert next(h for h in marked.items if h.id == a.id).status == "confirmed"
    assert next(h for h in marked.items if h.id == a.id).root_cause
    moved = await handler.mark_root_cause(iid, b.id)
    assert moved.root_cause_id == b.id
    assert sum(h.root_cause for h in moved.items) == 1

    # rejecting the root cause unmarks it
    await handler.edit(iid, b.id, expected_version=None, status="rejected")
    assert (await handler.list(iid)).root_cause_id is None
    with pytest.raises(InvariantViolation):
        await handler.mark_root_cause(iid, b.id)
    with pytest.raises(ConcurrencyConflict):
        await handler.edit(iid, a.id, expected_version=99, statement="x")
    edited = await handler.edit(iid, a.id, expected_version=None, next_check="compare calls")
    assert edited.next_check == "compare calls"
    assert not edited.edited  # mine


async def test_inc_fr_05_timeline_handler() -> None:
    uow = Uow()
    item = opened(uow)
    iid = str(item.id)
    handler = TimelineHandler(lambda: uow, FixedClock(NOW))  # type: ignore[arg-type,return-value]
    note = await handler.add_note(iid, what="Rolled back", url=None, at=NOW - timedelta(hours=1))
    await handler.status_changed(iid, "open", "investigating")
    entries = await handler.list(iid)
    assert [(e.kind, e.what) for e in entries] == [
        ("me", "Rolled back"), ("status", "Status: Open → Investigating"),
    ]  # fmt: skip
    edited = await handler.edit_note(iid, note.id, what="Rolled back #402", url=None, at=None)
    assert edited.what == "Rolled back #402"
    status = entries[1]
    with pytest.raises(InvariantViolation):
        await handler.remove_note(iid, status.id)
    await handler.remove_note(iid, note.id)
    assert [e.kind for e in await handler.list(iid)] == ["status"]


async def test_collection_replaces_a_sources_timeline() -> None:
    uow = Uow()
    item = opened(uow)
    iid = str(item.id)

    class Reader:
        def __init__(self) -> None:
            self.timeline = [TimelineDraft(NOW, "Deploy: #402")]

        async def read(self, source: SourceRef) -> SourceRead:
            return SourceRead([Draft("ticket", "CET-9")], timeline=self.timeline)

        async def preview(self, source: SourceRef) -> SourceRead:
            return SourceRead([])

    reader = Reader()
    signals = SignalsHandler(lambda: uow, reader, FixedClock(NOW))  # type: ignore[arg-type,return-value]
    await TimelineHandler(lambda: uow, FixedClock(NOW)).add_note(  # type: ignore[arg-type,return-value]
        iid, what="mine", url=None, at=None
    )
    await signals.collect(iid)
    reader.timeline = [TimelineDraft(NOW, "Deploy: #403")]
    await signals.collect(iid)
    whats = sorted(e.what for e in await uow.timeline.for_investigation(iid))
    assert whats == ["Deploy: #403", "mine"]


# --- the investigator ---------------------------------------------------------------------


def test_p3_the_repo_suggestion() -> None:
    clones = [
        Clone("/p/label-service", "label-service", "main", "goshippo/label-service"),
        Clone("/p/webhooks", "webhooks", "main", "goshippo/webhooks"),
    ]

    def signal(kind: str, title: str, body: str = "", data: dict[str, Any] | None = None) -> Signal:
        return Signal.from_source(
            investigation_id="i", source="x:1", created=NOW,
            draft=Draft(kind, title, body, data=data),
        )  # fmt: skip

    prs = signal("pull_requests", "1 PR", "- goshippo/webhooks#402 dedupe · ana · open")
    entity = signal("entity", "Label_Service")
    deploys = signal("deployments", "1", data={"events": [{"commit": "a1c9e07"}]})
    assert suggest(clones, [prs, entity, deploys]) == ("/p/webhooks", "a1c9e07")
    assert suggest(clones, [entity]) == ("/p/label-service", None)
    assert suggest(clones, []) == (None, None)


def test_p2_context_files() -> None:
    item = Investigation.open(number=7, title="Labels slow", at=NOW, source=parse_source("CET-9"))
    item.edit(at=NOW, notes_md="p95 jumped")
    signal = Signal.from_source(
        investigation_id=str(item.id), source="jira:CET-9", created=NOW,
        draft=Draft("ticket", "CET-9 · Labels slow", "Bug · High"),
    )  # fmt: skip
    hypothesis = Hypothesis.mine(investigation_id=str(item.id), statement="Deploy", at=NOW)
    hypothesis.set_status("rejected", at=NOW)
    files = context_files(item, [signal], [hypothesis])
    assert [f.name for f in files] == ["investigation.md", "signals.md", "hypotheses.md"]
    assert "p95 jumped" in files[0].text
    assert f"[{signal.id}] CET-9 · Labels slow" in files[1].text
    assert "_rejected · added by me" in files[2].text
    assert [f.name for f in context_files(item, [], [])] == ["investigation.md", "signals.md"]


async def test_p4_applying_a_run_keeps_updates_and_adds() -> None:
    uow = Uow()
    item = opened(uow)
    iid = str(item.id)
    signal = Signal.from_source(
        investigation_id=iid, source="jira:CET-9", created=NOW, draft=Draft("ticket", "CET-9")
    )
    await uow.signals.add(signal)
    open_agent = Hypothesis.from_run(
        investigation_id=iid, run=1, statement="Deploy #402", confidence=0.6,
        evidence=(Evidence("errors after deploy"),), next_check="", at=NOW,
    )  # fmt: skip
    rejected = Hypothesis.from_run(
        investigation_id=iid, run=1, statement="Connection pool", confidence=0.3,
        evidence=(Evidence("pool waits"),), next_check="", at=NOW,
    )  # fmt: skip
    rejected.set_status("rejected", at=NOW)
    for h in (open_agent, rejected):
        await uow.hypotheses.add(h)
    output = {
        "summary": "Deploy #402.",
        "hypotheses": [
            {"statement": "ignored", "confidence": 0.95, "same_as": str(open_agent.id),
             "evidence": [{"text": "3 calls per purchase", "signal_id": str(signal.id)},
                          {"text": "bad link", "url": "javascript:x"}],
             "next_check": "count calls"},
            {"statement": "should not reopen", "confidence": 0.9, "same_as": str(rejected.id),
             "evidence": [{"text": "x"}], "next_check": ""},
            {"statement": "USPS slower", "confidence": 2, "evidence": [{"text": "p95 4s"}],
             "next_check": "check USPS"},
            {"statement": "no evidence", "confidence": 0.5, "evidence": [], "next_check": ""},
        ],
        "timeline": [
            {"at": "2026-12-22T13:35:00-03:00", "what": "Deploy #402", "signal_id": "nope"},
            {"at": "yesterday", "what": "skipped"},
        ],
        "signals": [
            {"kind": "log_query", "title": "NRQL calls", "body": "SELECT … → 3"},
            {"kind": "stack_trace", "title": "not allowed? it is mine", "body": "x"},
            {"kind": "ticket", "title": "not an agent kind", "body": "x"},
        ],
    }  # fmt: skip
    applied = await apply_output(uow, iid, 2, output, NOW)  # type: ignore[arg-type]
    assert (applied.added, applied.updated, applied.timeline, applied.signals) == (1, 1, 1, 2)
    assert (open_agent.confidence, open_agent.updated_by_run, open_agent.statement) == (
        0.95, 2, "Deploy #402",
    )  # fmt: skip
    assert [e.signal_id for e in open_agent.evidence] == [str(signal.id), None]
    assert rejected.status == "rejected"
    new = next(h for h in uow.hypotheses.items.values() if h.statement == "USPS slower")
    assert (new.run, new.confidence, new.added_by) == (2, 1.0, "agent")
    entry = next(iter(uow.timeline.items.values()))
    assert (entry.kind, entry.run, entry.signal_id) == ("agent", 2, None)
    agent_signals = [s for s in uow.signals.items.values() if s.added_by == "agent"]
    assert {s.source for s in agent_signals} == {"agent:run-2"}


class FakeAgent:
    def __init__(self) -> None:
        self.started: list[dict[str, Any]] = []
        self.results: dict[str, AgentResult] = {}

    async def start(
        self,
        *,
        investigation_id: str,
        title: str,
        repo_path: str | None,
        commit: str | None,
        files: list[ContextFile],
        branch: str | None = None,
    ) -> str:
        run_id = f"run_{len(self.started) + 1}"
        self.started.append(
            {
                "title": title, "repo": repo_path, "commit": commit,
                "files": [f.name for f in files], "branch": branch,
                "text": {f.name: f.text for f in files},
            }
        )  # fmt: skip
        return run_id

    async def result(self, agent_run_id: str) -> AgentResult:
        return self.results[agent_run_id]


class FakeRepos:
    async def list(self) -> list[Clone]:
        return [Clone("/p/label-service", "label-service", "main", "goshippo/label-service")]

    async def commit(self, path: str, sha: str | None) -> tuple[str | None, str | None]:
        return ("a1c9e07" + "0" * 33, None) if sha else ("f" * 40, None)


async def test_inc_fr_03_investigate_and_apply() -> None:
    uow = Uow()
    item = opened(uow)
    iid = str(item.id)
    agent = FakeAgent()
    handler = InvestigateHandler(lambda: uow, FixedClock(NOW), agent, FakeRepos())  # type: ignore[arg-type,return-value]
    with pytest.raises(InvalidValue):
        await handler.start(iid, "/somewhere/else")
    run = await handler.start(iid, "/p/label-service")
    assert (run.number, run.status, run.repo, run.commit) == (
        1,
        "running",
        "label-service",
        "f" * 40,
    )
    assert agent.started[0]["files"] == ["investigation.md", "signals.md"]
    assert agent.started[0]["title"] == "Investigate #1 · Labels slow"
    assert item.status == "investigating"
    with pytest.raises(InvariantViolation, match="already running"):
        await handler.start(iid, None)

    agent.results["run_1"] = AgentResult(
        "succeeded", None,
        {"summary": "Deploy #402.", "hypotheses": [
            {"statement": "Deploy #402", "confidence": 0.8, "evidence": [{"text": "x"}],
             "next_check": "y"}], "timeline": [], "signals": []},
        1.84,
    )  # fmt: skip
    await handler.finished("run_1")
    await handler.finished("run_1")  # once only
    [done] = await handler.runs(iid)
    assert (done.status, done.summary, done.cost_usd, done.counts["added"]) == (
        "finished", "Deploy #402.", 1.84, 1,
    )  # fmt: skip

    again = await handler.start(iid, None)  # no repo: signals and MCP only (Q2)
    assert (again.number, again.repo, again.commit) == (2, None, None)
    assert agent.started[1]["files"] == ["investigation.md", "signals.md", "hypotheses.md"]
    agent.results["run_2"] = AgentResult("paused", "the daily agent budget is spent", None, 0.4)
    await handler.finished("run_2")
    latest = (await handler.runs(iid))[0]
    assert (latest.status, latest.reason) == ("failed", "the daily agent budget is spent")
    await handler.finished("unknown")  # not ours


def test_runs() -> None:
    run = InvestigationRun.start(
        investigation_id="i", number=1, agent_run_id="r", repo=None, commit=None, repo_note=None,
        at=NOW,
    )  # fmt: skip
    with pytest.raises(InvalidValue):
        run.finish(status="running", at=NOW)
    run.finish(status="stopped", at=NOW, reason="you stopped it")
    with pytest.raises(InvariantViolation):
        run.finish(status="finished", at=NOW)
