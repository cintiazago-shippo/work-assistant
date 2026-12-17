"""HTTP adapter of Impact (F8, S3.5.1). Read only, plus *Refresh*."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict

from work_assistant.modules.impact.application.report import (
    ImportStatusHandler,
    ListDeliveriesHandler,
    ListReviewsHandler,
    ListTicketsHandler,
    Period,
    RefreshHandler,
    SummaryHandler,
)

Day = date  # for fields next to one named ``date``


class _Model(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ImpactTaskRef(_Model):
    id: str
    title: str


class ImpactLinkedPr(_Model):
    external_id: str
    title: str
    url: str
    additions: int
    deletions: int


class ImpactTicketResponse(_Model):
    id: str
    key: str
    url: str
    title: str
    issue_type: str
    priority: str | None
    points: float | None
    project: str
    epic_key: str | None
    epic_title: str | None
    role: str
    resolved_at: datetime
    prs: list[ImpactLinkedPr]
    task: ImpactTaskRef | None


class ImpactDeliveryResponse(_Model):
    id: str
    external_id: str
    url: str
    title: str
    repo: str
    opened_at: datetime
    merged_at: datetime
    stacked: bool
    additions: int
    deletions: int
    files: int
    test_files: int
    cycle_time_s: int | None
    review_rounds: int
    review_comments: int
    reviewers: list[str]
    jira_keys: list[str]
    task: ImpactTaskRef | None


class ImpactReviewResponse(_Model):
    id: str
    external_id: str
    url: str
    title: str
    repo: str
    author: str
    states: list[str]
    comments: int
    first_review_at: datetime
    first_response_s: int
    pr_state: str


class ImpactNumbersResponse(_Model):
    prs_merged: int
    prs_reviewed: int
    repos: int
    additions: int
    deletions: int
    files: int
    tests_pct: int | None
    median_cycle_time_s: int | None
    median_review_rounds: float | None
    tickets_done: int
    tasks_done: int
    agent_runs: int
    agent_cost_usd: float


class ImpactSummaryResponse(_Model):
    first: Day
    last: Day
    numbers: ImpactNumbersResponse
    previous_first: Day | None
    previous_last: Day | None
    previous: ImpactNumbersResponse | None


class ImpactImportStatusResponse(_Model):
    running: bool
    step: str | None
    last_success_at: datetime | None
    last_error: str | None
    retry_at: datetime | None
    prs: int
    reviews: int
    backfilled: bool
    tickets: int
    jira_error: str | None


From = Annotated[date, Query(alias="from", description="First day, YYYY-MM-DD")]
To = Annotated[date, Query(alias="to", description="Last day (inclusive)")]


def build_router(
    *,
    deliveries: ListDeliveriesHandler,
    tickets: ListTicketsHandler,
    reviews: ListReviewsHandler,
    summary: SummaryHandler,
    status: ImportStatusHandler,
    refresh: RefreshHandler,
) -> APIRouter:
    router = APIRouter()

    @router.get(
        "/deliveries", response_model=list[ImpactDeliveryResponse], operation_id="listDeliveries"
    )
    async def list_deliveries(first: From, last: To) -> list[ImpactDeliveryResponse]:
        """My PRs merged in the period, newest first, with size and flow (IMP-FR-03)."""
        return [
            ImpactDeliveryResponse.model_validate(d) for d in await deliveries(Period(first, last))
        ]

    @router.get("/tickets", response_model=list[ImpactTicketResponse], operation_id="listTickets")
    async def list_tickets(first: From, last: To) -> list[ImpactTicketResponse]:
        """Jira tickets resolved in the period (mine as assignee or Copilot, or mentioned by my
        PRs), newest first, with their PRs and their task in the app (IMP-FR-02)."""
        return [ImpactTicketResponse.model_validate(t) for t in await tickets(Period(first, last))]

    @router.get("/reviews", response_model=list[ImpactReviewResponse], operation_id="listReviews")
    async def list_reviews(first: From, last: To) -> list[ImpactReviewResponse]:
        """PRs by others I first reviewed in the period, newest first (IMP-FR-17)."""
        return [ImpactReviewResponse.model_validate(r) for r in await reviews(Period(first, last))]

    @router.get("/summary", response_model=ImpactSummaryResponse, operation_id="getImpactSummary")
    async def get_summary(
        first: From,
        last: To,
        compare: bool = True,
        previous_from: Annotated[date | None, Query(description="Compare with this period")] = None,
        previous_to: date | None = None,
    ) -> ImpactSummaryResponse:
        """Counts and medians, with the previous period (the same number of days before, or
        the one given — the page sends the previous calendar month) (IMP-FR-11, 12)."""
        previous = Period(previous_from, previous_to) if previous_from and previous_to else None
        result = await summary(Period(first, last), compare=compare, previous=previous)
        return ImpactSummaryResponse.model_validate(result)

    @router.get(
        "/status", response_model=ImpactImportStatusResponse, operation_id="getImpactStatus"
    )
    async def get_status() -> ImpactImportStatusResponse:
        """The GitHub import: running (and which month), last success, last error."""
        return ImpactImportStatusResponse.model_validate(await status())

    @router.post(
        ":refresh", response_model=ImpactImportStatusResponse, operation_id="refreshImpact"
    )
    async def do_refresh() -> ImpactImportStatusResponse:
        """Import now, in the background (ignored while a run is going)."""
        return ImpactImportStatusResponse.model_validate(await refresh())

    return router
