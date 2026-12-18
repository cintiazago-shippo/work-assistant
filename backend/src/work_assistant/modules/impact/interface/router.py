"""HTTP adapter of Impact (F8): the report (S3.5.1, S3.5.2), *Refresh*, and the complexity rating
(S3.5.3): *Rate* / *Re-rate*, my level, and the level definitions."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from work_assistant.modules.impact.application.page import (
    Curate,
    CurateHandler,
    ReportHandler,
)
from work_assistant.modules.impact.application.presenting import (
    DeckHandler,
    ExportDeckHandler,
    GetSettingsHandler,
    GetWhatsNextHandler,
    SetSettingsHandler,
    SetWhatsNextHandler,
)
from work_assistant.modules.impact.application.rating import (
    RateHandler,
    SetMyLevel,
    SetMyLevelHandler,
)
from work_assistant.modules.impact.application.report import (
    ImportStatusHandler,
    ListDeliveriesHandler,
    ListReviewsHandler,
    ListTicketsHandler,
    Period,
    RatingView,
    RefreshHandler,
    SummaryHandler,
)
from work_assistant.modules.impact.domain.delivery import Delivery
from work_assistant.modules.impact.domain.rating import LEVEL_DEFINITIONS, ComplexityLevel

Day = date  # for fields next to one named ``date``
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


class _Model(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ImpactRating(_Model):
    """``level`` is mine if set, else the AI's; ``state``: unrated | rating | rated | failed."""

    level: ComplexityLevel | None
    state: str
    ai_level: ComplexityLevel | None
    reason: str | None
    model: str | None
    cost_usd: float
    rated_at: datetime | None
    my_level: ComplexityLevel | None
    error: str | None


class ImpactRatedResponse(_Model):
    id: str
    version: int
    rating: ImpactRating


class ImpactMyLevelRequest(BaseModel):
    level: ComplexityLevel | None = Field(description="My level; null goes back to the AI's")
    version: int | None = Field(default=None, description="The delivery's version (412 if stale)")


class ImpactLevelResponse(_Model):
    level: ComplexityLevel
    label: str
    weight: int
    definition: str


class ImpactRatingProgress(_Model):
    waiting: int
    rating: int
    rated: int
    failed: int
    spent_today_usd: float
    daily_cap_usd: float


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
    rating: ImpactRating
    version: int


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
    rating: ImpactRating
    version: int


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
    rating: ImpactRatingProgress | None


class ImpactPrRow(_Model):
    id: str
    external_id: str
    title: str
    url: str
    repo: str
    additions: int
    deletions: int
    merged_at: datetime
    version: int
    rating: ImpactRating


class ImpactReportDelivery(_Model):
    """A ticket with its PRs, or a PR with no ticket (M3.5-D20)."""

    id: str
    kind: str = Field(description="ticket | pr")
    ref: str
    title: str
    url: str
    done_at: datetime
    issue_type: str | None
    points: float | None
    group_kind: str = Field(description="epic | project | repo")
    group_key: str
    is_epic: bool
    task: ImpactTaskRef | None
    rating: ImpactRating
    pinned: bool
    hidden: bool
    note: str | None
    version: int
    additions: int
    deletions: int
    files: int
    test_files: int
    repos: list[str]
    stacked: bool
    cycle_time_s: int | None
    review_rounds: int
    review_comments: int
    reviewers: list[str]
    prs: list[ImpactPrRow]


class ImpactLevelCounts(_Model):
    low: int
    medium: int
    high: int
    very_high: int
    unrated: int


class ImpactComplexity(_Model):
    prs: ImpactLevelCounts
    tickets: ImpactLevelCounts
    weighted: int
    deliveries: int
    unrated: int
    previous_weighted: int | None
    previous_deliveries: int | None


class ImpactEpicGroup(_Model):
    kind: str = Field(description="epic | project | repo")
    key: str
    title: str
    url: str | None
    header_id: str | None
    tickets: int
    prs: int
    repos: list[str]
    weighted: int
    delivery_ids: list[str]


class ImpactReviewee(_Model):
    author: str
    prs: int
    comments: int


class ImpactReviewsSummary(_Model):
    prs: int
    comments: int
    median_first_response_s: int | None
    by_author: list[ImpactReviewee]


class ImpactReportResponse(_Model):
    deliveries: list[ImpactReportDelivery]
    complexity: ImpactComplexity
    epics: list[ImpactEpicGroup]
    reviews: ImpactReviewsSummary


class ImpactCurationRequest(BaseModel):
    pinned: bool | None = None
    hidden: bool | None = None
    note: str | None = Field(default=None, description="Empty clears it; at most 280 characters")
    version: int | None = Field(default=None, description="The delivery's version (412 if stale)")


class ImpactCuratedResponse(_Model):
    id: str
    version: int
    pinned: bool
    hidden: bool
    note: str | None


class ImpactChange(_Model):
    text: str
    tone: str = Field(description="up | down | flat")
    good: bool


class ImpactTile(_Model):
    label: str
    value: str
    change: ImpactChange | None


class ImpactSlideItem(_Model):
    id: str
    ref: str
    title: str
    url: str
    level: ComplexityLevel | None
    reason: str | None
    note: str | None
    signals: str


class ImpactGroupLine(_Model):
    title: str
    counts: str
    weighted: int


class ImpactAuthor(_Model):
    author: str
    prs: int
    comments: int


class ImpactSlide(_Model):
    """One slide; ``kind`` says which fields are filled."""

    kind: str = Field(
        description="title | summary | complexity | highlights | epic | other | reviews | closing"
    )
    heading: str
    subheading: str | None
    name: str | None
    tiles: list[ImpactTile]
    prs: ImpactLevelCounts | None
    tickets: ImpactLevelCounts | None
    weighted: int | None
    weighted_change: ImpactChange | None
    deliveries: int | None
    cards: list[ImpactSlideItem]
    items: list[ImpactSlideItem]
    level: ComplexityLevel | None
    url: str | None
    more: int
    groups: list[ImpactGroupLine]
    authors: list[ImpactAuthor]
    whats_next: str | None


class ImpactDeckResponse(_Model):
    title: str
    footer: str
    slides: list[ImpactSlide]


class ImpactSettingsResponse(_Model):
    name: str | None = Field(description="What I set; null uses the suggestion")
    suggestion: str | None = Field(description="My Jira name, else my GitHub name")
    shown: str | None = Field(description="The name on the slides")


class ImpactSettingsRequest(BaseModel):
    name: str | None = Field(
        default=None, description="Up to 80 characters; empty uses the suggestion"
    )


class ImpactWhatsNext(BaseModel):
    text: str | None = Field(default=None, description="Up to 1,000 characters; empty removes it")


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
    rate: RateHandler,
    set_my_level: SetMyLevelHandler,
    report: ReportHandler,
    curate: CurateHandler,
    deck: DeckHandler,
    export_deck: ExportDeckHandler,
    get_settings: GetSettingsHandler,
    set_settings: SetSettingsHandler,
    get_whats_next: GetWhatsNextHandler,
    set_whats_next: SetWhatsNextHandler,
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

    @router.get("/report", response_model=ImpactReportResponse, operation_id="getImpactReport")
    async def get_report(
        first: From,
        last: To,
        compare: bool = True,
        previous_from: Annotated[date | None, Query(description="Compare with this period")] = None,
        previous_to: date | None = None,
    ) -> ImpactReportResponse:
        """The page in one call (IMP-NFR-02): deliveries (a ticket with its PRs, or a PR with
        no ticket), complexity and weighted delivery, groups by epic, reviews by author."""
        previous = Period(previous_from, previous_to) if previous_from and previous_to else None
        page = await report(Period(first, last), compare=compare, previous=previous)
        return ImpactReportResponse.model_validate(page)

    @router.get("/deck", response_model=ImpactDeckResponse, operation_id="getImpactDeck")
    async def get_deck(
        first: From,
        last: To,
        compare: bool = True,
        previous_from: Annotated[date | None, Query(description="Compare with this period")] = None,
        previous_to: date | None = None,
    ) -> ImpactDeckResponse:
        """The slides of the period (IMP-FR-20, 22): present mode draws them, the export writes
        them. Hidden deliveries are on none."""
        previous = Period(previous_from, previous_to) if previous_from and previous_to else None
        built = await deck(Period(first, last), compare=compare, previous=previous)
        return ImpactDeckResponse.model_validate(built)

    @router.get(
        "/deck.pptx",
        operation_id="exportImpactDeck",
        response_class=Response,
        responses={200: {"content": {PPTX: {}}, "description": "The deck as a .pptx file"}},
    )
    async def export(
        first: From,
        last: To,
        compare: bool = True,
        previous_from: Annotated[date | None, Query(description="Compare with this period")] = None,
        previous_to: date | None = None,
    ) -> Response:
        """The same slides as a PowerPoint file, with speaker notes (IMP-FR-21, M3.5-D28/D29).
        The desktop saves it where I choose (D30)."""
        previous = Period(previous_from, previous_to) if previous_from and previous_to else None
        file = await export_deck(Period(first, last), compare=compare, previous=previous)
        return Response(
            content=file.content,
            media_type=PPTX,
            headers={"Content-Disposition": f'attachment; filename="{file.name}"'},
        )

    @router.get(
        "/settings", response_model=ImpactSettingsResponse, operation_id="getImpactSettings"
    )
    async def read_settings() -> ImpactSettingsResponse:
        """My name on the slides, and the suggestion (my Jira, else GitHub, name)."""
        s = await get_settings()
        return ImpactSettingsResponse(name=s.name, suggestion=s.suggestion, shown=s.shown)

    @router.put(
        "/settings", response_model=ImpactSettingsResponse, operation_id="setImpactSettings"
    )
    async def write_settings(body: ImpactSettingsRequest) -> ImpactSettingsResponse:
        s = await set_settings(body.name)
        return ImpactSettingsResponse(name=s.name, suggestion=s.suggestion, shown=s.shown)

    @router.get("/whats-next", response_model=ImpactWhatsNext, operation_id="getWhatsNext")
    async def read_whats_next(first: From, last: To) -> ImpactWhatsNext:
        """The period's "What's next" for the closing slide (M3.5-D26)."""
        return ImpactWhatsNext(text=await get_whats_next(Period(first, last)))

    @router.put("/whats-next", response_model=ImpactWhatsNext, operation_id="setWhatsNext")
    async def write_whats_next(first: From, last: To, body: ImpactWhatsNext) -> ImpactWhatsNext:
        return ImpactWhatsNext(text=await set_whats_next(Period(first, last), body.text))

    @router.put(
        "/deliveries/{item_id}/curation",
        response_model=ImpactCuratedResponse,
        operation_id="curateDelivery",
    )
    async def put_curation(item_id: str, body: ImpactCurationRequest) -> ImpactCuratedResponse:
        """Pin, hide or note a delivery (IMP-FR-14); fields left out don't change."""
        item = await curate(Curate(item_id, body.pinned, body.hidden, body.note, body.version))
        return ImpactCuratedResponse(
            id=str(item.id),
            version=item.version,
            pinned=item.curation.pinned,
            hidden=item.curation.hidden,
            note=item.curation.note,
        )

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

    @router.post(
        "/deliveries/{item_id}:rate",
        status_code=202,
        response_model=ImpactRatedResponse,
        operation_id="rateDelivery",
    )
    async def rate_delivery(item_id: str) -> ImpactRatedResponse:
        """*Rate* / *Re-rate*: a ``complexity-rater`` run starts now for this PR or ticket
        (IMP-FR-05). 409 while one is going. My level stays (M3.5-D19)."""
        return _rated(await rate(item_id))

    @router.put(
        "/deliveries/{item_id}/level",
        response_model=ImpactRatedResponse,
        operation_id="setMyLevel",
    )
    async def put_my_level(item_id: str, body: ImpactMyLevelRequest) -> ImpactRatedResponse:
        """My level for this PR or ticket, or null to use the AI's again (IMP-FR-05)."""
        return _rated(await set_my_level(SetMyLevel(item_id, body.level, body.version)))

    @router.get(
        "/levels", response_model=list[ImpactLevelResponse], operation_id="listComplexityLevels"
    )
    async def list_levels() -> list[ImpactLevelResponse]:
        """What each level means: the same words in the app, the deck and the rater's prompt."""
        return [
            ImpactLevelResponse(
                level=level, label=level.label, weight=level.weight, definition=text
            )
            for level, text in LEVEL_DEFINITIONS.items()
        ]

    return router


def _rated(item: Delivery) -> ImpactRatedResponse:
    return ImpactRatedResponse(
        id=str(item.id),
        version=item.version,
        rating=ImpactRating.model_validate(RatingView.of(item.rating)),
    )
