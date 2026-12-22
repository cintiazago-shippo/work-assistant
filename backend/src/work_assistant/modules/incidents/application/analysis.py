"""The investigator, hypotheses and the timeline (S6.3; INC-FR-03, 04, 05).

*Investigate* stages what the investigation knows as files, picks the repo and commit, and
starts the read-only ``incident-investigator`` run. When the run finishes, its output is
applied: hypotheses (keep, update the ones it continues, add new — your answer Q1), timeline
entries and new signals. I confirm, reject, edit or add hypotheses and mark exactly one as
the root cause (kept on the Investigation), and add notes to the timeline.
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from structlog import get_logger

from work_assistant.modules.incidents.application.ports import (
    Clone,
    ContextFile,
    IncidentsUnitOfWork,
    InvestigatorAgent,
    LocalRepos,
)
from work_assistant.modules.incidents.domain.hypotheses import (
    MAX_EVIDENCE,
    MAX_HYPOTHESES,
    Evidence,
    Hypothesis,
    HypothesisId,
    ranked,
)
from work_assistant.modules.incidents.domain.investigation import Investigation, InvestigationId
from work_assistant.modules.incidents.domain.runs import (
    InvestigationRun,
    ReproResult,
    by_profile,
)
from work_assistant.modules.incidents.domain.signals import MAX_SIGNALS, Signal
from work_assistant.modules.incidents.domain.timeline import (
    MAX_ENTRIES,
    TimelineDraft,
    TimelineEntry,
    TimelineEntryId,
    in_order,
)
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import (
    ConcurrencyConflict,
    InvalidValue,
    InvariantViolation,
    NotFound,
)

log = get_logger(__name__)

_REMOTE = re.compile(r"\b([\w.-]+/[\w.-]+)#\d+")
_STATUS_WORDS = {
    "open": "Open",
    "investigating": "Investigating",
    "mitigated": "Mitigated",
    "resolved": "Resolved",
    "closed": "Closed",
}


# --- views ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HypothesisView:
    id: str
    statement: str
    confidence: float
    evidence: tuple[Evidence, ...]
    next_check: str
    status: str
    added_by: str
    run: int | None
    updated_by_run: int | None
    edited: bool
    root_cause: bool
    created_at: datetime
    version: int

    @staticmethod
    def of(h: Hypothesis, root_cause_id: str | None) -> "HypothesisView":
        return HypothesisView(
            str(h.id), h.statement, h.confidence, h.evidence, h.next_check, h.status,
            h.added_by, h.run, h.updated_by_run, h.edited, str(h.id) == root_cause_id,
            h.created_at, h.version,
        )  # fmt: skip


@dataclass(frozen=True, slots=True)
class HypothesesView:
    items: tuple[HypothesisView, ...]
    root_cause_md: str | None
    root_cause_id: str | None


@dataclass(frozen=True, slots=True)
class TimelineEntryView:
    id: str
    at: datetime
    what: str
    kind: str
    url: str | None
    signal_id: str | None
    source: str | None
    run: int | None

    @staticmethod
    def of(e: TimelineEntry) -> "TimelineEntryView":
        return TimelineEntryView(
            str(e.id), e.at, e.what, e.kind, e.url, e.signal_id, e.source, e.run
        )


INVESTIGATOR = "investigator"


@dataclass(frozen=True, slots=True)
class RunView:
    id: str
    number: int
    agent_run_id: str
    status: str
    summary: str
    reason: str | None
    repo: str | None
    commit: str | None
    repo_note: str | None
    cost_usd: float | None
    counts: dict[str, int]
    started_at: datetime
    finished_at: datetime | None
    profile: str = "investigator"
    hypothesis_id: str | None = None
    branch: str | None = None
    repro: ReproResult | None = None

    @staticmethod
    def of(r: InvestigationRun) -> "RunView":
        return RunView(
            str(r.id), r.number, r.agent_run_id, r.status, r.summary, r.reason, r.repo,
            r.commit, r.repo_note, r.cost_usd, r.counts, r.started_at, r.finished_at,
            r.profile, r.hypothesis_id, r.branch, r.repro,
        )  # fmt: skip


@dataclass(frozen=True, slots=True)
class ReposView:
    clones: tuple[Clone, ...]
    #: The suggested clone's path, from the signals (P3); None when nothing fits.
    suggested: str | None
    #: The commit a deployment named, when there is one.
    commit: str | None


@dataclass(frozen=True, slots=True)
class EvidenceInput:
    text: str
    signal_id: str | None = None
    url: str | None = None


def _evidence(items: Sequence[EvidenceInput] | None) -> tuple[Evidence, ...] | None:
    if items is None:
        return None
    return tuple(Evidence(e.text, e.signal_id or None, e.url or None) for e in items)


async def _investigation(uow: IncidentsUnitOfWork, investigation_id: str) -> Investigation:
    return await uow.investigations.get(InvestigationId.parse(investigation_id))


# --- hypotheses -----------------------------------------------------------------------------


class HypothesesHandler:
    def __init__(self, uow: Callable[[], IncidentsUnitOfWork], clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def list(self, investigation_id: str) -> HypothesesView:
        async with self._uow() as uow:
            item = await _investigation(uow, investigation_id)
            found = await uow.hypotheses.for_investigation(investigation_id)
        return HypothesesView(
            tuple(HypothesisView.of(h, item.root_cause_hypothesis_id) for h in ranked(found)),
            item.root_cause_md,
            item.root_cause_hypothesis_id,
        )

    async def add(
        self,
        investigation_id: str,
        *,
        statement: str,
        confidence: float = 0.5,
        evidence: Sequence[EvidenceInput] = (),
        next_check: str = "",
    ) -> HypothesisView:
        now = self._clock.now()
        async with self._uow() as uow:
            item = await _investigation(uow, investigation_id)
            if await uow.hypotheses.count(investigation_id) >= MAX_HYPOTHESES:
                raise InvariantViolation(f"at most {MAX_HYPOTHESES} hypotheses")
            hypothesis = Hypothesis.mine(
                investigation_id=investigation_id, statement=statement, at=now,
                confidence=confidence, evidence=_evidence(evidence) or (),
                next_check=next_check,
            )  # fmt: skip
            await uow.hypotheses.add(hypothesis)
            await uow.commit()
        return HypothesisView.of(hypothesis, item.root_cause_hypothesis_id)

    async def edit(
        self,
        investigation_id: str,
        hypothesis_id: str,
        *,
        expected_version: int | None,
        statement: str | None = None,
        confidence: float | None = None,
        evidence: Sequence[EvidenceInput] | None = None,
        next_check: str | None = None,
        status: str | None = None,
    ) -> HypothesisView:
        now = self._clock.now()
        async with self._uow() as uow:
            item = await _investigation(uow, investigation_id)
            hypothesis = await self._one(uow, investigation_id, hypothesis_id, expected_version)
            hypothesis.edit(
                at=now, statement=statement, confidence=confidence,
                evidence=_evidence(evidence), next_check=next_check,
            )  # fmt: skip
            if status is not None:
                hypothesis.set_status(status, at=now)
                if status == "rejected" and item.root_cause_hypothesis_id == str(hypothesis.id):
                    item.unmark_root_cause(at=now)  # a rejected cause isn't the root cause
                    await uow.investigations.save(item)
            await uow.hypotheses.save(hypothesis)
            await uow.commit()
        return HypothesisView.of(hypothesis, item.root_cause_hypothesis_id)

    async def mark_root_cause(
        self, investigation_id: str, hypothesis_id: str | None
    ) -> HypothesesView:
        """Exactly one (INC-FR-04): marking another moves the mark; None unmarks. The marked
        one is confirmed."""
        now = self._clock.now()
        async with self._uow() as uow:
            item = await _investigation(uow, investigation_id)
            if hypothesis_id is None:
                item.unmark_root_cause(at=now)
            else:
                hypothesis = await self._one(uow, investigation_id, hypothesis_id, None)
                if hypothesis.status == "rejected":
                    raise InvariantViolation("a rejected hypothesis can't be the root cause")
                hypothesis.set_status("confirmed", at=now)
                await uow.hypotheses.save(hypothesis)
                item.mark_root_cause(str(hypothesis.id), hypothesis.statement, at=now)
            await uow.investigations.save(item)
            await uow.commit()
        return await self.list(investigation_id)

    @staticmethod
    async def _one(
        uow: IncidentsUnitOfWork,
        investigation_id: str,
        hypothesis_id: str,
        expected_version: int | None,
    ) -> Hypothesis:
        hypothesis = await uow.hypotheses.get(HypothesisId.parse(hypothesis_id))
        if hypothesis.investigation_id != investigation_id:
            raise NotFound(f"hypothesis {hypothesis_id} not found")
        if expected_version is not None and hypothesis.version != expected_version:
            raise ConcurrencyConflict("the hypothesis changed meanwhile: reload it")
        return hypothesis


# --- timeline -------------------------------------------------------------------------------


class TimelineHandler:
    def __init__(self, uow: Callable[[], IncidentsUnitOfWork], clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    async def list(self, investigation_id: str) -> list[TimelineEntryView]:
        async with self._uow() as uow:
            await _investigation(uow, investigation_id)
            found = await uow.timeline.for_investigation(investigation_id)
        return [TimelineEntryView.of(e) for e in in_order(found)]

    async def add_note(
        self, investigation_id: str, *, what: str, url: str | None, at: datetime | None
    ) -> TimelineEntryView:
        now = self._clock.now()
        async with self._uow() as uow:
            await _investigation(uow, investigation_id)
            if await uow.timeline.count(investigation_id) >= MAX_ENTRIES:
                raise InvariantViolation(f"a timeline has at most {MAX_ENTRIES} entries")
            entry = TimelineEntry.new(
                investigation_id=investigation_id, kind="me",
                draft=TimelineDraft(at or now, what, url), created=now,
            )  # fmt: skip
            await uow.timeline.add(entry)
            await uow.commit()
        return TimelineEntryView.of(entry)

    async def edit_note(
        self,
        investigation_id: str,
        entry_id: str,
        *,
        what: str | None,
        url: str | None,
        at: datetime | None,
    ) -> TimelineEntryView:
        async with self._uow() as uow:
            entry = await self._one(uow, investigation_id, entry_id)
            entry.edit(at=self._clock.now(), when=at, what=what, url=url)
            await uow.timeline.save(entry)
            await uow.commit()
        return TimelineEntryView.of(entry)

    async def remove_note(self, investigation_id: str, entry_id: str) -> None:
        async with self._uow() as uow:
            entry = await self._one(uow, investigation_id, entry_id)
            if entry.kind != "me":
                raise InvariantViolation("only your notes can be removed")
            await uow.timeline.remove(entry)
            await uow.commit()

    async def status_changed(self, investigation_id: str, previous: str, status: str) -> None:
        """Event handler: a status entry (P6)."""
        now = self._clock.now()
        what = (
            f"Status: {_STATUS_WORDS.get(previous, previous)} → {_STATUS_WORDS.get(status, status)}"
        )
        async with self._uow() as uow:
            try:
                await _investigation(uow, investigation_id)
            except NotFound:
                return
            await uow.timeline.add(
                TimelineEntry.new(
                    investigation_id=investigation_id, kind="status",
                    draft=TimelineDraft(now, what), created=now,
                )
            )  # fmt: skip
            await uow.commit()

    @staticmethod
    async def _one(uow: IncidentsUnitOfWork, investigation_id: str, entry_id: str) -> TimelineEntry:
        entry = await uow.timeline.get(TimelineEntryId.parse(entry_id))
        if entry.investigation_id != investigation_id:
            raise NotFound(f"timeline entry {entry_id} not found")
        return entry


# --- the investigator -----------------------------------------------------------------------


def suggest(clones: Sequence[Clone], signals: Sequence[Signal]) -> tuple[str | None, str | None]:
    """The clone to read and the commit a deployment named (P3): a repo named in the PRs
    signal first, then a clone whose name matches the New Relic entity's name."""
    by_remote = {(c.remote or "").lower(): c for c in clones if c.remote}
    for signal in signals:
        if signal.kind == "pull_requests":
            for remote in _REMOTE.findall(signal.body_md):
                clone = by_remote.get(remote.lower())
                if clone:
                    return clone.path, _commit(signals)
    names = {_norm(c.name): c for c in clones}
    for signal in signals:
        if signal.kind == "entity":
            clone = names.get(_norm(signal.title))
            if clone:
                return clone.path, _commit(signals)
    return None, _commit(signals)


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _commit(signals: Sequence[Signal]) -> str | None:
    for signal in signals:
        if signal.kind == "deployments":
            events = signal.data.get("events") if isinstance(signal.data, Mapping) else None
            for event in events or []:
                commit = event.get("commit") if isinstance(event, Mapping) else None
                if isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{7,40}", commit):
                    return commit
    return None


def context_files(
    item: Investigation, signals: Sequence[Signal], hypotheses: Sequence[Hypothesis]
) -> list[ContextFile]:
    """What the investigator is given (P2), as files."""
    lines = [
        f"# #{item.number} · {item.title}",
        "",
        f"- Kind: {item.kind}",
        f"- Severity: {item.severity}",
        f"- Status: {item.status}",
        f"- Opened: {item.opened_at.isoformat()}",
    ]
    lines += [f"- Source: {s.label} ({s.url}) — {s.state}" for s in item.sources]
    if item.notes_md.strip():
        lines += ["", "## My notes", "", item.notes_md.strip()]
    if item.root_cause_md:
        lines += ["", "## Root cause (marked by me)", "", item.root_cause_md]
    files = [ContextFile("investigation.md", "The investigation", "\n".join(lines) + "\n")]
    blocks = []
    for s in signals:
        head = f"## [{s.id}] {s.title}"
        meta = " · ".join(
            v for v in (s.kind, s.source or "added by me", s.at.isoformat() if s.at else "") if v
        )
        blocks.append(f"{head}\n_{meta}_{chr(10) + s.url if s.url else ''}\n\n{s.body_md}".strip())
    files.append(
        ContextFile(
            "signals.md",
            "The signals (each with its id in brackets)",
            "\n\n".join(blocks) + "\n" if blocks else "No signals yet.\n",
        )
    )
    if hypotheses:
        text = "\n\n".join(
            f"## [{h.id}] {h.statement}\n_{h.status} · added by {h.added_by}"
            f"{f' (run {h.run})' if h.run else ''} · confidence {h.confidence:.2f}"
            f"{' · edited by me' if h.edited else ''}_\n"
            + "\n".join(f"- {e.text}" for e in h.evidence)
            + (f"\nNext check: {h.next_check}" if h.next_check else "")
            for h in hypotheses
        )
        files.append(
            ContextFile("hypotheses.md", "The hypotheses so far (with their ids)", text + "\n")
        )
    return files


@dataclass(frozen=True, slots=True)
class Applied:
    added: int
    updated: int
    timeline: int
    signals: int


def _float(value: object, default: float = 0.5) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return min(max(number, 0.0), 1.0)


def _time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _str(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _link(value: object) -> str | None:
    url = _str(value)
    return url if url.startswith(("http://", "https://")) else None


def _run_evidence(raw: object, signal_ids: set[str]) -> tuple[Evidence, ...]:
    out = []
    for e in (raw if isinstance(raw, list) else [])[:MAX_EVIDENCE]:
        if not isinstance(e, Mapping) or not _str(e.get("text")):
            continue
        signal_id = _str(e.get("signal_id")) or None
        try:
            out.append(
                Evidence(
                    _str(e.get("text")),
                    signal_id if signal_id in signal_ids else None,
                    _link(e.get("url")),
                )
            )
        except InvalidValue:
            continue
    return tuple(out)


async def _apply_hypotheses(
    uow: IncidentsUnitOfWork,
    investigation_id: str,
    run: int,
    *,
    items: object,
    signal_ids: set[str],
    now: datetime,
) -> tuple[int, int]:
    known = {str(h.id): h for h in await uow.hypotheses.for_investigation(investigation_id)}
    room = MAX_HYPOTHESES - len(known)
    added = updated = 0
    for raw in items if isinstance(items, list) else []:
        if not isinstance(raw, Mapping):
            continue
        evidence = _run_evidence(raw.get("evidence"), signal_ids)
        earlier = known.get(_str(raw.get("same_as")))
        try:
            if earlier is not None and earlier.run_may_update:
                earlier.update_from_run(
                    run=run, confidence=_float(raw.get("confidence")), evidence=evidence,
                    next_check=_str(raw.get("next_check")), at=now,
                )  # fmt: skip
                await uow.hypotheses.save(earlier)
                updated += 1
            elif earlier is None and room > 0:
                await uow.hypotheses.add(
                    Hypothesis.from_run(
                        investigation_id=investigation_id, run=run,
                        statement=_str(raw.get("statement")),
                        confidence=_float(raw.get("confidence")), evidence=evidence,
                        next_check=_str(raw.get("next_check")), at=now,
                    )
                )  # fmt: skip
                room -= 1
                added += 1
        except InvalidValue as error:
            log.info("incidents.hypothesis_skipped", reason=str(error))
    return added, updated


async def _apply_timeline(
    uow: IncidentsUnitOfWork,
    investigation_id: str,
    run: int,
    *,
    items: object,
    signal_ids: set[str],
    now: datetime,
) -> int:
    space = MAX_ENTRIES - await uow.timeline.count(investigation_id)
    entries = 0
    for raw in (items if isinstance(items, list) else [])[: max(space, 0)]:
        if not isinstance(raw, Mapping):
            continue
        at = _time(raw.get("at"))
        signal_id = _str(raw.get("signal_id")) or None
        if at is None or not _str(raw.get("what")):
            continue
        draft = TimelineDraft(
            at,
            _str(raw.get("what")),
            _link(raw.get("url")),
            signal_id if signal_id in signal_ids else None,
        )
        try:
            await uow.timeline.add(
                TimelineEntry.new(
                    investigation_id=investigation_id, kind="agent", run=run, created=now,
                    draft=draft,
                )
            )  # fmt: skip
        except InvalidValue:
            continue
        entries += 1
    return entries


async def _apply_signals(
    uow: IncidentsUnitOfWork,
    investigation_id: str,
    run: int,
    *,
    items: object,
    room: int,
    now: datetime,
) -> int:
    found = 0
    for raw in (items if isinstance(items, list) else [])[: max(room, 0)]:
        if not isinstance(raw, Mapping):
            continue
        try:
            await uow.signals.add(
                Signal.from_agent(
                    investigation_id=investigation_id, run=run,
                    kind=_str(raw.get("kind")) or "note", title=_str(raw.get("title")),
                    body_md=_str(raw.get("body")), url=_link(raw.get("url")), at=now,
                )
            )  # fmt: skip
        except InvalidValue:
            continue
        found += 1
    return found


async def apply_output(
    uow: IncidentsUnitOfWork,
    investigation_id: str,
    run: int,
    output: Mapping[str, Any],
    now: datetime,
) -> Applied:
    """Store what a run returned (P4): mine, confirmed, rejected and edited hypotheses are
    never changed; ``same_as`` an open agent one updates it; anything else is added."""
    signal_ids = {str(s.id) for s in await uow.signals.for_investigation(investigation_id)}
    added, updated = await _apply_hypotheses(
        uow, investigation_id, run,
        items=output.get("hypotheses"), signal_ids=signal_ids, now=now,
    )  # fmt: skip
    entries = await _apply_timeline(
        uow, investigation_id, run,
        items=output.get("timeline"), signal_ids=signal_ids, now=now,
    )  # fmt: skip
    found = await _apply_signals(
        uow, investigation_id, run,
        items=output.get("signals"), room=MAX_SIGNALS - len(signal_ids), now=now,
    )  # fmt: skip
    return Applied(added, updated, entries, found)


class InvestigateHandler:
    def __init__(
        self,
        uow: Callable[[], IncidentsUnitOfWork],
        clock: Clock,
        agent: InvestigatorAgent,
        repos: LocalRepos,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._agent = agent
        self._repos = repos

    async def repos(self, investigation_id: str) -> ReposView:
        async with self._uow() as uow:
            await _investigation(uow, investigation_id)
            signals = await uow.signals.for_investigation(investigation_id)
        clones = await self._repos.list()
        suggested, commit = suggest(clones, signals)
        return ReposView(tuple(clones), suggested, commit)

    async def runs(self, investigation_id: str) -> list[RunView]:
        async with self._uow() as uow:
            await _investigation(uow, investigation_id)
            found = await uow.runs.for_investigation(investigation_id)
        found.sort(key=lambda r: r.started_at, reverse=True)
        return [RunView.of(r) for r in found]

    async def start(self, investigation_id: str, repo_path: str | None) -> RunView:
        """*Investigate* (INC-FR-03): one run at a time; no repo means signals and MCP only
        (your answer Q2)."""
        async with self._uow() as uow:
            item = await _investigation(uow, investigation_id)
            earlier = by_profile(await uow.runs.for_investigation(investigation_id), INVESTIGATOR)
            signals = await uow.signals.for_investigation(investigation_id)
            hypotheses = await uow.hypotheses.for_investigation(investigation_id)
        if any(r.status == "running" for r in earlier):
            raise InvariantViolation("the investigator is already running")
        clone: Clone | None = None
        commit = note = None
        if repo_path:
            clones = await self._repos.list()
            clone = next((c for c in clones if c.path == repo_path), None)
            if clone is None:
                raise InvalidValue("pick one of the clones under the repos folder")
            commit, note = await self._repos.commit(clone.path, _commit(signals))
        agent_run_id = await self._agent.start(
            investigation_id=investigation_id,
            title=f"Investigate #{item.number} · {item.title}",
            repo_path=clone.path if clone else None,
            commit=commit,
            files=context_files(item, signals, ranked(hypotheses)),
        )
        now = self._clock.now()
        async with self._uow() as uow:
            item = await _investigation(uow, investigation_id)
            number = (
                max(
                    (
                        r.number
                        for r in by_profile(
                            await uow.runs.for_investigation(investigation_id), INVESTIGATOR
                        )
                    ),
                    default=0,
                )
                + 1
            )
            run = InvestigationRun.start(
                investigation_id=investigation_id, number=number, agent_run_id=agent_run_id,
                repo=clone.name if clone else None, commit=commit, repo_note=note, at=now,
            )  # fmt: skip
            await uow.runs.add(run)
            item.start_investigating(at=now)
            await uow.investigations.save(item)
            await uow.commit()
        return RunView.of(run)

    async def finished(self, agent_run_id: str) -> None:
        """Event handler (agents' ``RunFinished``): apply the output, or record why not."""
        async with self._uow() as uow:
            run = await uow.runs.by_agent_run(agent_run_id)
        if run is None or run.status != "running" or run.profile != INVESTIGATOR:
            return
        result = await self._agent.result(agent_run_id)
        now = self._clock.now()
        async with self._uow() as uow:
            run = await uow.runs.by_agent_run(agent_run_id)
            if run is None or run.status != "running":
                return
            if result.status == "succeeded" and isinstance(result.output, Mapping):
                applied = await apply_output(
                    uow, run.investigation_id, run.number, result.output, now
                )
                run.finish(
                    status="finished", at=now, summary=_str(result.output.get("summary")),
                    cost_usd=result.cost_usd,
                    counts={
                        "added": applied.added, "updated": applied.updated,
                        "timeline": applied.timeline, "signals": applied.signals,
                    },
                )  # fmt: skip
            else:
                stopped = result.status in ("cancelled", "canceled", "stopped")
                run.finish(
                    status="stopped" if stopped else "failed", at=now,
                    reason=result.reason or f"the run ended as {result.status}",
                    cost_usd=result.cost_usd,
                )  # fmt: skip
            await uow.runs.save(run)
            await uow.commit()
