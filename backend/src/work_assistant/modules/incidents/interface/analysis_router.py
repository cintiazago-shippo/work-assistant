"""HTTP adapter for the investigator, hypotheses and the timeline (S6.3; INC-FR-03, 04, 05)."""

from dataclasses import asdict, fields
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Response, status
from pydantic import BaseModel, Field

from work_assistant.modules.incidents.application.analysis import (
    EvidenceInput,
    HypothesesHandler,
    HypothesesView,
    HypothesisView,
    InvestigateHandler,
    ReposView,
    RunView,
    TimelineEntryView,
    TimelineHandler,
)
from work_assistant.modules.incidents.application.reproduce import ReproduceHandler, StartRepro

IfMatch = Annotated[int | None, Header(description="Version the change is based on")]
HypothesisStatus = Literal["open", "confirmed", "rejected"]


class EvidenceModel(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    signal_id: str | None = Field(default=None, max_length=80)
    url: str | None = Field(default=None, max_length=2000)


class HypothesisResponse(BaseModel):
    id: str
    statement: str
    confidence: float
    evidence: list[EvidenceModel]
    next_check: str
    status: HypothesisStatus
    added_by: Literal["agent", "me"]
    run: int | None = Field(description="The investigator run that proposed it; null for yours")
    updated_by_run: int | None = Field(description="A later run that updated it")
    edited: bool = Field(description="An agent hypothesis you edited (runs leave it alone)")
    root_cause: bool
    created_at: datetime
    version: int

    @staticmethod
    def of(v: HypothesisView) -> "HypothesisResponse":
        values = {f.name: getattr(v, f.name) for f in fields(v)}
        values["evidence"] = [
            EvidenceModel(text=e.text, signal_id=e.signal_id, url=e.url) for e in v.evidence
        ]
        return HypothesisResponse(**values)


class HypothesesResponse(BaseModel):
    items: list[HypothesisResponse] = Field(description="Ranked: confidence, then newest")
    root_cause_md: str | None
    root_cause_id: str | None

    @staticmethod
    def of(v: HypothesesView) -> "HypothesesResponse":
        return HypothesesResponse(
            items=[HypothesisResponse.of(h) for h in v.items],
            root_cause_md=v.root_cause_md,
            root_cause_id=v.root_cause_id,
        )


class NewHypothesisRequest(BaseModel):
    statement: str = Field(min_length=1, max_length=1000)
    confidence: float = Field(default=0.5, ge=0, le=1)
    evidence: list[EvidenceModel] = Field(default_factory=list, max_length=10)
    next_check: str = Field(default="", max_length=1000)


class EditHypothesisRequest(BaseModel):
    statement: str | None = Field(default=None, max_length=1000)
    confidence: float | None = Field(default=None, ge=0, le=1)
    evidence: list[EvidenceModel] | None = Field(default=None, max_length=10)
    next_check: str | None = Field(default=None, max_length=1000)
    status: HypothesisStatus | None = None


class RootCauseRequest(BaseModel):
    hypothesis_id: str | None = Field(description="The hypothesis to mark; null unmarks")


class TimelineEntryResponse(BaseModel):
    id: str
    at: datetime
    what: str
    kind: Literal["source", "agent", "me", "status"]
    url: str | None
    signal_id: str | None
    source: str | None = Field(description="system:key, for a source's entries")
    run: int | None

    @staticmethod
    def of(v: TimelineEntryView) -> "TimelineEntryResponse":
        return TimelineEntryResponse(**{f.name: getattr(v, f.name) for f in fields(v)})


class TimelineResponse(BaseModel):
    items: list[TimelineEntryResponse] = Field(description="Oldest first")


class NoteRequest(BaseModel):
    what: str = Field(min_length=1, max_length=500)
    url: str | None = Field(default=None, max_length=2000)
    at: datetime | None = Field(default=None, description="When it happened; now if null")


class EditNoteRequest(BaseModel):
    what: str | None = Field(default=None, max_length=500)
    url: str | None = Field(default=None, max_length=2000)
    at: datetime | None = None


class ReproResponse(BaseModel):
    test_path: str
    test_name: str
    test_command: str
    failure: str = Field(description="The failure line the agent reported")
    why: str
    verdict: Literal["fails_as_expected", "not_reproduced", "fails_otherwise", "could_not_run"] = (
        Field(description="The app's, after running the test again")
    )
    output: str = Field(description="The last 60 lines of the app's run")


class InvestigatorRunResponse(BaseModel):
    id: str
    number: int
    agent_run_id: str
    status: Literal["running", "finished", "failed", "stopped"]
    summary: str
    reason: str | None
    repo: str | None
    commit: str | None
    repo_note: str | None
    cost_usd: float | None
    counts: dict[str, int] = Field(description="added, updated, timeline, signals")
    started_at: datetime
    finished_at: datetime | None
    profile: Literal["investigator", "reproducer"] = Field(description="S6.5")
    hypothesis_id: str | None = Field(description="Reproducer: the hypothesis (null: root cause)")
    branch: str | None = Field(description="Reproducer: its local branch (not pushed)")
    repro: ReproResponse | None = Field(description="Reproducer: the test and the verdict")

    @staticmethod
    def of(v: RunView) -> "InvestigatorRunResponse":
        values = {f.name: getattr(v, f.name) for f in fields(v)}
        values["repro"] = ReproResponse(**asdict(v.repro)) if v.repro else None
        return InvestigatorRunResponse(**values)


class InvestigatorRunsResponse(BaseModel):
    items: list[InvestigatorRunResponse] = Field(description="Newest first")


class InvestigateRequest(BaseModel):
    repo_path: str | None = Field(
        default=None, max_length=2000, description="A clone to read; none for signals only"
    )


class ReproRequest(BaseModel):
    repo_path: str = Field(max_length=2000, description="A clone under the repos folder")
    commit: str | None = Field(default=None, max_length=64, description="Default: its head")
    hypothesis_id: str | None = Field(default=None, description="Null: the root cause")


class CloneResponse(BaseModel):
    path: str
    name: str
    base_branch: str
    remote: str | None


class ReposResponse(BaseModel):
    clones: list[CloneResponse]
    suggested: str | None = Field(description="The clone the signals point at")
    commit: str | None = Field(description="The commit a deployment named")

    @staticmethod
    def of(v: ReposView) -> "ReposResponse":
        return ReposResponse(
            clones=[
                CloneResponse(path=c.path, name=c.name, base_branch=c.base_branch, remote=c.remote)
                for c in v.clones
            ],
            suggested=v.suggested,
            commit=v.commit,
        )


def _evidence(items: list[EvidenceModel] | None) -> list[EvidenceInput] | None:
    if items is None:
        return None
    return [EvidenceInput(e.text, e.signal_id, e.url) for e in items]


def add_analysis_routes(
    router: APIRouter,
    *,
    hypotheses: HypothesesHandler,
    timeline: TimelineHandler,
    investigate: InvestigateHandler,
    reproduce: ReproduceHandler,
) -> None:
    @router.post(
        "/{item_id}/repro-runs",
        response_model=InvestigatorRunResponse,
        status_code=status.HTTP_202_ACCEPTED,
        operation_id="writeFailingTest",
    )
    async def reproduce_bug(item_id: str, body: ReproRequest) -> InvestigatorRunResponse:
        """*Write a failing test* (INC-FR-06): the bug-reproducer (Opus, up to $5) on a new
        local branch from the clone; nothing is pushed. One at a time."""
        return InvestigatorRunResponse.of(
            await reproduce.start(
                StartRepro(item_id, body.repo_path, body.commit, body.hypothesis_id)
            )
        )

    @router.get(
        "/{item_id}/repos", response_model=ReposResponse, operation_id="listInvestigationRepos"
    )
    async def repos(item_id: str) -> ReposResponse:
        """The clones to *Investigate with*, and the one the signals point at."""
        return ReposResponse.of(await investigate.repos(item_id))

    @router.get(
        "/{item_id}/runs",
        response_model=InvestigatorRunsResponse,
        operation_id="listInvestigationRuns",
    )
    async def runs(item_id: str) -> InvestigatorRunsResponse:
        return InvestigatorRunsResponse(
            items=[InvestigatorRunResponse.of(r) for r in await investigate.runs(item_id)]
        )

    @router.post(
        "/{item_id}/runs",
        response_model=InvestigatorRunResponse,
        status_code=status.HTTP_202_ACCEPTED,
        operation_id="investigate",
    )
    async def start(item_id: str, body: InvestigateRequest) -> InvestigatorRunResponse:
        """*Investigate*: the read-only investigator (Opus, up to $3) on the signals and,
        when given, a read-only checkout of the clone. One run at a time."""
        return InvestigatorRunResponse.of(await investigate.start(item_id, body.repo_path))

    @router.get(
        "/{item_id}/hypotheses", response_model=HypothesesResponse, operation_id="listHypotheses"
    )
    async def list_hypotheses(item_id: str) -> HypothesesResponse:
        return HypothesesResponse.of(await hypotheses.list(item_id))

    @router.post(
        "/{item_id}/hypotheses",
        response_model=HypothesisResponse,
        status_code=status.HTTP_201_CREATED,
        operation_id="addHypothesis",
    )
    async def add_hypothesis(item_id: str, body: NewHypothesisRequest) -> HypothesisResponse:
        return HypothesisResponse.of(
            await hypotheses.add(
                item_id,
                statement=body.statement,
                confidence=body.confidence,
                evidence=_evidence(body.evidence) or [],
                next_check=body.next_check,
            )
        )

    @router.patch(
        "/{item_id}/hypotheses/{hypothesis_id}",
        response_model=HypothesisResponse,
        operation_id="editHypothesis",
    )
    async def edit_hypothesis(
        item_id: str, hypothesis_id: str, body: EditHypothesisRequest, if_match: IfMatch = None
    ) -> HypothesisResponse:
        return HypothesisResponse.of(
            await hypotheses.edit(
                item_id,
                hypothesis_id,
                expected_version=if_match,
                statement=body.statement,
                confidence=body.confidence,
                evidence=_evidence(body.evidence),
                next_check=body.next_check,
                status=body.status,
            )
        )

    @router.post(
        "/{item_id}:root-cause", response_model=HypothesesResponse, operation_id="markRootCause"
    )
    async def root_cause(item_id: str, body: RootCauseRequest) -> HypothesesResponse:
        """Exactly one root cause (INC-FR-04): marking another moves it; null unmarks."""
        return HypothesesResponse.of(await hypotheses.mark_root_cause(item_id, body.hypothesis_id))

    @router.get("/{item_id}/timeline", response_model=TimelineResponse, operation_id="listTimeline")
    async def list_timeline(item_id: str) -> TimelineResponse:
        return TimelineResponse(
            items=[TimelineEntryResponse.of(e) for e in await timeline.list(item_id)]
        )

    @router.post(
        "/{item_id}/timeline",
        response_model=TimelineEntryResponse,
        status_code=status.HTTP_201_CREATED,
        operation_id="addTimelineNote",
    )
    async def add_note(item_id: str, body: NoteRequest) -> TimelineEntryResponse:
        return TimelineEntryResponse.of(
            await timeline.add_note(item_id, what=body.what, url=body.url, at=body.at)
        )

    @router.patch(
        "/{item_id}/timeline/{entry_id}",
        response_model=TimelineEntryResponse,
        operation_id="editTimelineNote",
    )
    async def edit_note(
        item_id: str, entry_id: str, body: EditNoteRequest
    ) -> TimelineEntryResponse:
        return TimelineEntryResponse.of(
            await timeline.edit_note(item_id, entry_id, what=body.what, url=body.url, at=body.at)
        )

    @router.delete(
        "/{item_id}/timeline/{entry_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        operation_id="removeTimelineNote",
    )
    async def remove_note(item_id: str, entry_id: str) -> Response:
        await timeline.remove_note(item_id, entry_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
