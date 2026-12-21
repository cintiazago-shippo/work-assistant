"""HTTP adapter. Translates requests to use cases; no business rules here."""

from dataclasses import fields
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, status
from pydantic import BaseModel, Field

from work_assistant.modules.incidents.application.use_cases import (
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
    opened_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    closed_at: datetime | None
    version: int

    @staticmethod
    def of(v: InvestigationView) -> "InvestigationResponse":
        values = {f.name: getattr(v, f.name) for f in fields(v)}
        values["sources"] = [SourceResponse.of(s) for s in v.sources]
        return InvestigationResponse(**values)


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


class LinkRequest(BaseModel):
    link: str = Field(min_length=1, max_length=2000)


class ParsedSourceResponse(BaseModel):
    source: SourceResponse
    kind: Kind

    @staticmethod
    def of(p: ParsedSource) -> "ParsedSourceResponse":
        return ParsedSourceResponse(source=SourceResponse.of(p.source), kind=p.kind)


def build_router(*, investigations: InvestigationsHandler) -> APIRouter:
    router = APIRouter()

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
            item_id, if_match, body.title, body.kind, body.severity, body.notes_md, body.status
        )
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
