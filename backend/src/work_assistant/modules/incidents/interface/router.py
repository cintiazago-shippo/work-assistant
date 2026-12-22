"""HTTP adapter. Translates requests to use cases; no business rules here."""

from dataclasses import fields
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, Query, Response, status
from pydantic import BaseModel, Field

from work_assistant.modules.incidents.application.analysis import (
    HypothesesHandler,
    InvestigateHandler,
    TimelineHandler,
)
from work_assistant.modules.incidents.application.fix_task import (
    FixTaskHandler,
    ResolveInvestigation,
    WaitingInvestigation,
)
from work_assistant.modules.incidents.application.reproduce import ReproduceHandler
from work_assistant.modules.incidents.application.signals import (
    NewSignal,
    PreviewView,
    SignalsHandler,
    SignalsView,
    SignalView,
)
from work_assistant.modules.incidents.application.use_cases import (
    COLLECT_JOB,
    NOT_CLOSED,
    EditInvestigation,
    Filters,
    InvestigationsHandler,
    InvestigationView,
    OpenInvestigation,
    ParsedSource,
    SourceView,
    parse,
)
from work_assistant.modules.incidents.interface.analysis_router import add_analysis_routes
from work_assistant.shared_kernel.application.ports import JobQueue

IfMatch = Annotated[int | None, Header(description="Version the change is based on")]
Kind = Literal["incident", "bug"]
Severity = Literal["SEV1", "SEV2", "SEV3", "SEV4"]
Status = Literal["open", "investigating", "mitigated", "resolved", "closed"]
StatusFilter = Literal[
    "open", "investigating", "mitigated", "resolved", "closed", "not_closed", "all"
]


class SourceResponse(BaseModel):
    system: Literal["jira", "newrelic", "incidentio", "slack"]
    key: str
    url: str
    label: str
    detail: str
    state: Literal["pending", "collecting", "collected", "failed", "not_connected"] = Field(
        description="Reading it (S6.2)"
    )
    reason: str | None = Field(description="Why it failed or isn't connected")
    collected_at: datetime | None

    @staticmethod
    def of(v: SourceView) -> "SourceResponse":
        return SourceResponse(**{f.name: getattr(v, f.name) for f in fields(v)})


class InvestigationResponse(BaseModel):
    id: str
    number: int
    kind: Kind
    title: str
    severity: Severity
    status: Status
    sources: list[SourceResponse]
    notes_md: str
    root_cause_md: str | None
    root_cause_unknown: bool
    root_cause: str | None = Field(description='First line of the root cause, "Unknown" or null')
    root_cause_hypothesis_id: str | None = Field(description="The hypothesis marked (S6.3)")
    fix_task_id: str | None = Field(description="The Task that fixes it (S6.4)")
    fix_task_title: str | None
    fix_task_done: bool = Field(description='The fix task is done: show "resolve?" (S6.4)')
    allowed_moves: list[Status] = Field(
        description="Statuses the menu offers; resolved goes through :resolve"
    )
    opened_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    closed_at: datetime | None
    version: int

    @staticmethod
    def of(v: InvestigationView) -> "InvestigationResponse":
        values = {f.name: getattr(v, f.name) for f in fields(v)}
        values["sources"] = [SourceResponse.of(s) for s in v.sources]
        values["allowed_moves"] = list(v.allowed_moves)
        return InvestigationResponse(**values)


class ResolveRequest(BaseModel):
    root_cause_md: str | None = Field(default=None, max_length=20_000)
    unknown: bool = Field(default=False, description="Root cause unknown")


class WaitingInvestigationResponse(BaseModel):
    id: str
    number: int
    title: str
    severity: Severity
    hypotheses: int = Field(description="Open agent hypotheses to review")
    finished_at: datetime

    @staticmethod
    def of(v: WaitingInvestigation) -> "WaitingInvestigationResponse":
        return WaitingInvestigationResponse(
            id=v.id, number=v.number, title=v.title, severity=v.severity,
            hypotheses=v.hypotheses, finished_at=v.finished_at,
        )  # fmt: skip


class WaitingInvestigationsResponse(BaseModel):
    items: list[WaitingInvestigationResponse]


class InvestigationListResponse(BaseModel):
    items: list[InvestigationResponse]


class OpenInvestigationRequest(BaseModel):
    source: str | None = Field(default=None, max_length=2000, description="A link or Jira key")
    title: str | None = Field(default=None, max_length=200)
    kind: Kind | None = None
    severity: Severity | None = None


class EditInvestigationRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    kind: Kind | None = None
    severity: Severity | None = None
    notes_md: str | None = Field(default=None, max_length=20_000)
    status: Status | None = None
    root_cause_md: str | None = Field(default=None, max_length=20_000)


class LinkRequest(BaseModel):
    link: str = Field(min_length=1, max_length=2000)


class ParsedSourceResponse(BaseModel):
    source: SourceResponse
    kind: Kind

    @staticmethod
    def of(p: ParsedSource) -> "ParsedSourceResponse":
        return ParsedSourceResponse(source=SourceResponse.of(p.source), kind=p.kind)


SignalKind = Literal[
    "ticket", "comments", "pull_requests", "entity", "error_rate", "errors", "deployments",
    "issue", "incident", "slack_thread", "updates", "timeline", "ai_investigation",
    "note", "stack_trace", "log_query", "metric", "link",
]  # fmt: skip
MyKind = Literal["note", "stack_trace", "log_query", "metric", "slack_thread", "link"]


class SignalResponse(BaseModel):
    id: str
    source: str | None = Field(description="system:key of its source; null for yours")
    kind: SignalKind
    title: str
    body_md: str
    data: dict[str, Any] = Field(description="Chart points, deployments, error groups…")
    url: str | None
    at: datetime | None = Field(description="When it happened, if known")
    added_by: Literal["app", "me", "agent"]
    created_at: datetime

    @staticmethod
    def of(v: SignalView) -> "SignalResponse":
        return SignalResponse(**{f.name: getattr(v, f.name) for f in fields(v)})


class SignalsResponse(BaseModel):
    items: list[SignalResponse]
    sources: list[SourceResponse]

    @staticmethod
    def of(v: SignalsView) -> "SignalsResponse":
        return SignalsResponse(
            items=[SignalResponse.of(x) for x in v.items],
            sources=[SourceResponse.of(x) for x in v.sources],
        )


class SourcePreviewResponse(BaseModel):
    source: SourceResponse
    kind: Kind
    title: str | None = Field(description="The source's title, if it answered in time")
    severity: Severity | None
    reason: str | None = Field(description="Why the source couldn't be read")

    @staticmethod
    def of(v: PreviewView) -> "SourcePreviewResponse":
        return SourcePreviewResponse(
            source=SourceResponse.of(v.source),
            kind=v.kind,
            title=v.title,
            severity=v.severity,
            reason=v.reason,
        )


class NewSignalRequest(BaseModel):
    kind: MyKind
    title: str = Field(min_length=1, max_length=200)
    body_md: str = Field(default="", max_length=20_000)
    url: str | None = Field(default=None, max_length=2000)


class EditSignalRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    body_md: str | None = Field(default=None, max_length=20_000)
    url: str | None = Field(default=None, max_length=2000)


class CollectRequest(BaseModel):
    ref: str | None = Field(default=None, description="One source (system:key); all if null")


def build_router(
    *,
    investigations: InvestigationsHandler,
    signals: SignalsHandler,
    jobs: JobQueue,
    hypotheses: HypothesesHandler,
    timeline: TimelineHandler,
    investigate: InvestigateHandler,
    fix_task: FixTaskHandler,
    reproduce: ReproduceHandler,
) -> APIRouter:
    router = APIRouter()
    add_analysis_routes(
        router,
        hypotheses=hypotheses,
        timeline=timeline,
        investigate=investigate,
        reproduce=reproduce,
    )

    @router.get(
        "/waiting",
        response_model=WaitingInvestigationsResponse,
        operation_id="listWaitingInvestigations",
    )
    async def list_waiting() -> WaitingInvestigationsResponse:
        """*Investigation ready* items for Waiting for you (S6.4, F1)."""
        return WaitingInvestigationsResponse(
            items=[WaitingInvestigationResponse.of(w) for w in await fix_task.waiting()]
        )

    @router.post(
        "/{item_id}:resolve",
        response_model=InvestigationResponse,
        operation_id="resolveInvestigation",
    )
    async def resolve_item(
        item_id: str, body: ResolveRequest, if_match: IfMatch = None
    ) -> InvestigationResponse:
        """Resolve with the root cause, or mark it unknown (F2 "Resolving")."""
        return InvestigationResponse.of(
            await fix_task.resolve(
                ResolveInvestigation(item_id, if_match, body.root_cause_md, body.unknown)
            )
        )

    @router.post(
        "/{item_id}/fix-task",
        response_model=InvestigationResponse,
        operation_id="createFixTask",
    )
    async def create_fix_task(item_id: str) -> InvestigationResponse:
        """*Create fix task* (INC-FR-07): a Task in Backlog, or the Jira ticket's open task
        linked; once per investigation."""
        return InvestigationResponse.of(await fix_task.create(item_id))

    @router.post(
        "/sources:preview",
        response_model=SourcePreviewResponse,
        operation_id="previewIncidentSource",
    )
    async def preview_source(body: LinkRequest) -> SourcePreviewResponse:
        """What a pasted link is, with the source's title and severity when it answers
        within 5 s (read-only)."""
        return SourcePreviewResponse.of(await signals.preview(body.link))

    @router.get("/{item_id}/signals", response_model=SignalsResponse, operation_id="listSignals")
    async def list_signals(item_id: str) -> SignalsResponse:
        return SignalsResponse.of(await signals.list(item_id))

    @router.post(
        "/{item_id}/sources:collect",
        status_code=status.HTTP_202_ACCEPTED,
        operation_id="collectSources",
    )
    async def collect(item_id: str, body: CollectRequest) -> Response:
        """Read the sources again (or one), in the background; the app's signals of each are
        replaced, yours stay."""
        await investigations.get(item_id)
        await jobs.enqueue(COLLECT_JOB, investigation_id=item_id, ref=body.ref)
        return Response(status_code=status.HTTP_202_ACCEPTED)

    @router.post(
        "/{item_id}/signals",
        status_code=status.HTTP_201_CREATED,
        response_model=SignalResponse,
        operation_id="addSignal",
    )
    async def add_signal(item_id: str, body: NewSignalRequest) -> SignalResponse:
        cmd = NewSignal(item_id, body.kind, body.title, body.body_md, body.url)
        return SignalResponse.of(await signals.add(cmd))

    @router.patch(
        "/{item_id}/signals/{signal_id}", response_model=SignalResponse, operation_id="editSignal"
    )
    async def edit_signal(item_id: str, signal_id: str, body: EditSignalRequest) -> SignalResponse:
        return SignalResponse.of(
            await signals.edit(
                item_id, signal_id, title=body.title, body_md=body.body_md, url=body.url
            )
        )

    @router.delete(
        "/{item_id}/signals/{signal_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        operation_id="removeSignal",
    )
    async def remove_signal(item_id: str, signal_id: str) -> Response:
        await signals.remove(item_id, signal_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post(
        "/sources:parse", response_model=ParsedSourceResponse, operation_id="parseIncidentSource"
    )
    async def parse_source(body: LinkRequest) -> ParsedSourceResponse:
        """What a pasted link or key is (Jira, New Relic, incident.io, Slack). No network."""
        return ParsedSourceResponse.of(parse(body.link))

    @router.post(
        "",
        status_code=status.HTTP_201_CREATED,
        response_model=InvestigationResponse,
        operation_id="openInvestigation",
    )
    async def open_item(body: OpenInvestigationRequest) -> InvestigationResponse:
        cmd = OpenInvestigation(body.source, body.title, body.kind, body.severity)
        return InvestigationResponse.of(await investigations.open(cmd))

    @router.get("", response_model=InvestigationListResponse, operation_id="listInvestigations")
    async def list_items(
        kind: Kind | None = None,
        severity: Severity | None = None,
        status_filter: Annotated[StatusFilter, Query(alias="status")] = "not_closed",
    ) -> InvestigationListResponse:
        statuses: tuple[str, ...] = (
            NOT_CLOSED
            if status_filter == "not_closed"
            else ()
            if status_filter == "all"
            else (status_filter,)
        )
        found = await investigations.list(
            Filters(
                kinds=(kind,) if kind else (),
                severities=(severity,) if severity else (),
                statuses=statuses,
            )
        )
        return InvestigationListResponse(items=[InvestigationResponse.of(v) for v in found])

    @router.get("/{item_id}", response_model=InvestigationResponse, operation_id="getInvestigation")
    async def get_item(item_id: str) -> InvestigationResponse:
        return InvestigationResponse.of(await investigations.get(item_id))

    @router.patch(
        "/{item_id}", response_model=InvestigationResponse, operation_id="editInvestigation"
    )
    async def edit_item(
        item_id: str, body: EditInvestigationRequest, if_match: IfMatch = None
    ) -> InvestigationResponse:
        cmd = EditInvestigation(
            item_id, if_match, body.title, body.kind, body.severity, body.notes_md, body.status,
            body.root_cause_md,
        )  # fmt: skip
        return InvestigationResponse.of(await investigations.edit(cmd))

    @router.post(
        "/{item_id}/sources",
        response_model=InvestigationResponse,
        operation_id="addInvestigationSource",
    )
    async def add_source(item_id: str, body: LinkRequest) -> InvestigationResponse:
        return InvestigationResponse.of(await investigations.add_source(item_id, body.link))

    @router.delete(
        "/{item_id}/sources/{index}",
        response_model=InvestigationResponse,
        operation_id="removeInvestigationSource",
    )
    async def remove_source(item_id: str, index: int) -> InvestigationResponse:
        return InvestigationResponse.of(await investigations.remove_source(item_id, index))

    return router
