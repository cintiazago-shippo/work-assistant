"""Ports: what Impact's use cases need from the outside world."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol

from work_assistant.modules.impact.domain.delivery import Delivery
from work_assistant.modules.impact.domain.import_run import ImportRun
from work_assistant.modules.impact.domain.review import ReviewDone
from work_assistant.shared_kernel.application.ports import UnitOfWork


class DeliveryRepository(Protocol):
    async def add(self, item: Delivery) -> None: ...

    async def save(self, item: Delivery) -> None: ...

    async def by_external_ids(self, external_ids: Sequence[str]) -> dict[str, Delivery]: ...

    async def unlinked_prs(self, limit: int) -> list[Delivery]:
        """PRs whose ticket keys weren't read yet (imported before S3.5.2), oldest first."""
        ...

    async def prs_for_keys(self, keys: Sequence[str]) -> list[Delivery]:
        """PRs linked to any of these tickets."""
        ...

    async def known(self, external_ids: Sequence[str]) -> set[str]:
        """Which of these are imported already (details are fetched once)."""
        ...

    async def merged_between(self, start: datetime, end: datetime) -> list[Delivery]:
        """PRs merged in ``[start, end)``, newest first."""
        ...

    async def resolved_between(self, start: datetime, end: datetime) -> list[Delivery]:
        """Tickets resolved in ``[start, end)``, newest first."""
        ...


class ReviewRepository(Protocol):
    async def by_external_id(self, external_id: str) -> ReviewDone | None: ...

    async def add(self, item: ReviewDone) -> None: ...

    async def save(self, item: ReviewDone) -> None: ...

    async def reviewed_between(self, start: datetime, end: datetime) -> list[ReviewDone]:
        """My first review in ``[start, end)``, newest first."""
        ...


class ImportRunRepository(Protocol):
    async def get(self) -> ImportRun | None: ...

    async def add(self, item: ImportRun) -> None: ...

    async def save(self, item: ImportRun) -> None: ...


class ImpactUnitOfWork(UnitOfWork, Protocol):
    @property
    def deliveries(self) -> DeliveryRepository: ...

    @property
    def reviews(self) -> ReviewRepository: ...

    @property
    def imports(self) -> ImportRunRepository: ...


# ------------------------------------------------------------------------------- GitHub


@dataclass(frozen=True, slots=True)
class PrRef:
    """A PR as the search lists it."""

    owner: str
    repo: str
    number: int
    title: str
    url: str
    author: str
    author_is_bot: bool
    created_at: datetime
    updated_at: datetime
    merged_at: datetime | None
    state: str  # open | closed | merged


@dataclass(frozen=True, slots=True)
class PrReview:
    author: str
    state: str
    submitted_at: datetime
    by_bot: bool = False


@dataclass(frozen=True, slots=True)
class PrComment:
    author: str
    by_bot: bool
    kind: str  # review | conversation


@dataclass(frozen=True, slots=True)
class PrDetail:
    ref: PrRef
    base: str
    default_branch: str
    additions: int
    deletions: int
    changed_files: int
    files: list[str] = field(default_factory=list)
    #: (authored, committed), oldest first.
    commits: list[tuple[datetime, datetime]] = field(default_factory=list)
    reviews: list[PrReview] = field(default_factory=list)
    comments: list[PrComment] = field(default_factory=list)
    head_ref: str = ""
    body: str = ""


class GitHubUnavailable(Exception):
    """Signed out, unreachable or rate limited: the import stops and keeps what it has."""

    def __init__(self, message: str, retry_at: datetime | None = None) -> None:
        super().__init__(message)
        self.retry_at = retry_at


class GitHubReader(Protocol):
    """Read-only, my ``gh`` login (IMP-NFR-01, SEC-NFR-14). Raises ``GitHubUnavailable``."""

    async def me(self) -> str: ...

    async def merged_by_me(self, first: date, last: date) -> list[PrRef]:
        """My merged PRs, merged between the two dates (inclusive), in the set orgs."""
        ...

    async def reviewed_by_me(self, first: date, last: date) -> list[PrRef]:
        """Others' PRs I reviewed, updated between the two dates, in the set orgs."""
        ...

    async def pr_text(self, owner: str, repo: str, number: int) -> tuple[str, str]:
        """The PR's head branch and body (to find ticket keys in older imports)."""
        ...

    async def merged_detail(self, ref: PrRef) -> PrDetail:
        """Everything to measure a PR of mine: files, commits, reviews, comments."""
        ...

    async def review_detail(self, ref: PrRef) -> PrDetail:
        """Reviews and comments only (for a PR I reviewed)."""
        ...


# --------------------------------------------------------------------------------- Jira


@dataclass(frozen=True, slots=True)
class Ticket:
    key: str
    url: str
    title: str
    issue_type: str
    priority: str | None
    points: float | None
    project: str
    status_category: str
    created_at: datetime | None
    resolved_at: datetime | None
    assignee: str
    parent_key: str | None = None
    parent_title: str | None = None
    epic_link: str | None = None


class JiraUnavailable(Exception):
    """Atlassian not connected, signed out or failing: the Jira part waits for the next run."""


class JiraReader(Protocol):
    """Read-only, the app's Atlassian sign-in (IMP-NFR-01). Raises ``JiraUnavailable``."""

    async def done_by_me(self, first: date, last: date, *, as_copilot: bool) -> list[Ticket]:
        """My tickets resolved between the two dates (inclusive): assigned to me, or (with
        ``as_copilot``) where I'm in the Copilot field; [] when the site has no such field."""
        ...

    async def existing(self, keys: Sequence[str]) -> list[Ticket]:
        """Which of these keys are real tickets, in any status."""
        ...

    async def issue(self, key: str) -> Ticket | None:
        """One ticket (a parent, to find an epic); None when it doesn't exist."""
        ...


# ---------------------------------------------------------------------------- the app


@dataclass(frozen=True, slots=True)
class AppTask:
    id: str
    title: str
    done_at: datetime
    jira_key: str | None
    prs: tuple[str, ...]  # owner/repo#n
    agent_runs: int = 0
    agent_cost_usd: float = 0.0


class AppReader(Protocol):
    async def tasks_done(self, start: datetime, end: datetime) -> list[AppTask]:
        """Tasks done in ``[start, end)``, with their agent runs and cost."""
        ...
