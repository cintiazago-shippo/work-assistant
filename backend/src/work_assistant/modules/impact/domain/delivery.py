"""What I delivered (F8 Domain). S3.5.1 fills GitHub PRs; Jira, links, rating and curation
arrive in later slices. Pure Python."""

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import ClassVar

from work_assistant.modules.impact.domain.metrics import Flow, Size
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId

MAX_TITLE = 300
ISSUE_KEY = re.compile(r"^[A-Z][A-Z0-9]{1,9}-[1-9][0-9]*$")


class DeliveryId(EntityId):
    prefix = "delivery"


class DeliverySource(StrEnum):
    GITHUB_PR = "github_pr"
    JIRA_ISSUE = "jira_issue"


class TicketRole(StrEnum):
    """How a ticket is mine (M3.5-D12)."""

    ASSIGNEE = "assignee"
    COPILOT = "copilot"
    #: Someone else's, mentioned by a merged PR of mine.
    VIA_PR = "via_pr"


@dataclass(frozen=True, slots=True)
class TicketInfo:
    """A Jira ticket's fields at Done (S3.5.2)."""

    issue_type: str
    priority: str | None
    points: float | None
    project: str
    #: The epic it belongs to; an Epic has none (it groups others, M3.5-D15).
    epic_key: str | None
    epic_title: str | None
    role: TicketRole

    @property
    def is_epic(self) -> bool:
        return self.issue_type.lower() == "epic"


@dataclass(frozen=True, kw_only=True)
class DeliveryLinked(DomainEvent):
    """A PR's ticket keys were read (S3.5.2)."""

    event_type: ClassVar[str] = "Impact.DeliveryLinked"
    jira_keys: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class DeliveryImported(DomainEvent):
    event_type: ClassVar[str] = "Impact.DeliveryImported"
    source: str
    external_id: str


def pr_external_id(owner: str, repo: str, number: int) -> str:
    """``goshippo/rating#233``: unique per delivery."""
    return f"{owner}/{repo}#{number}"


class Delivery(AggregateRoot[DeliveryId]):
    """A merged PR of mine, measured once when imported (details are fetched once)."""

    def __init__(
        self,
        id: DeliveryId,  # noqa: A002
        *,
        source: DeliverySource,
        external_id: str,
        url: str,
        title: str,
        repo: str,
        author: str,
        opened_at: datetime,
        merged_at: datetime,
        first_commit_at: datetime | None,
        base: str,
        stacked: bool,
        size: Size,
        flow: Flow,
        imported_at: datetime,
        head_ref: str | None = None,
        jira_keys: tuple[str, ...] | None = None,
        ticket: TicketInfo | None = None,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        #: PRs: the branch, and the real tickets its title / branch / body name; None until
        #: read (PRs imported before S3.5.2 are read once more).
        self.head_ref = head_ref
        self.jira_keys = jira_keys
        #: Tickets only.
        self.ticket = ticket
        self.source = source
        self.external_id = external_id
        self.url = url
        self.title = title
        self.repo = repo
        self.author = author
        self.opened_at = opened_at
        self.merged_at = merged_at
        self.first_commit_at = first_commit_at
        self.base = base
        self.stacked = stacked
        self.size = size
        self.flow = flow
        self.imported_at = imported_at

    @classmethod
    def import_pr(
        cls,
        *,
        external_id: str,
        url: str,
        title: str,
        repo: str,
        author: str,
        opened_at: datetime,
        merged_at: datetime,
        first_commit_at: datetime | None,
        base: str,
        default_branch: str,
        size: Size,
        flow: Flow,
        at: datetime,
        head_ref: str | None = None,
        jira_keys: tuple[str, ...] | None = None,
    ) -> "Delivery":
        if not external_id or "#" not in external_id:
            raise InvalidValue(f"{external_id!r} is not owner/repo#number")
        if merged_at < opened_at:
            raise InvalidValue("a PR can't be merged before it was opened")
        item = cls(
            DeliveryId.new(),
            source=DeliverySource.GITHUB_PR,
            external_id=external_id,
            url=url,
            title=" ".join(title.split())[:MAX_TITLE] or external_id,
            repo=repo,
            author=author,
            opened_at=opened_at,
            merged_at=merged_at,
            first_commit_at=first_commit_at,
            base=base,
            # Stacked: the base isn't the repo's default branch (unknown default: not stacked).
            stacked=bool(default_branch) and base != default_branch,
            size=size,
            flow=flow,
            imported_at=at,
            head_ref=head_ref,
            jira_keys=jira_keys,
        )
        item._record(
            DeliveryImported(
                aggregate_id=str(item.id),
                occurred_at=at,
                source=item.source.value,
                external_id=external_id,
            )
        )
        return item

    @classmethod
    def import_ticket(
        cls,
        *,
        key: str,
        url: str,
        title: str,
        opened_at: datetime,
        resolved_at: datetime,
        assignee: str,
        ticket: TicketInfo,
        at: datetime,
    ) -> "Delivery":
        """A Jira ticket that reached Done; ``merged_at`` holds its resolution time."""
        if not ISSUE_KEY.match(key):
            raise InvalidValue(f"{key!r} is not a Jira key")
        item = cls(
            DeliveryId.new(),
            source=DeliverySource.JIRA_ISSUE,
            external_id=key,
            url=url,
            title=" ".join(title.split())[:MAX_TITLE] or key,
            repo="",
            author=assignee,
            opened_at=min(opened_at, resolved_at),
            merged_at=resolved_at,
            first_commit_at=None,
            base="",
            stacked=False,
            size=Size(),
            flow=Flow(),
            imported_at=at,
            ticket=ticket,
        )
        item._record(
            DeliveryImported(
                aggregate_id=str(item.id), occurred_at=at, source=item.source.value, external_id=key
            )
        )
        return item

    @property
    def resolved_at(self) -> datetime:
        return self.merged_at

    def link(self, head_ref: str, keys: tuple[str, ...], at: datetime) -> None:
        """A PR's ticket keys, read once (S3.5.2)."""
        if self.source is not DeliverySource.GITHUB_PR:
            raise InvalidValue("only PRs link to tickets by key")
        if (self.head_ref, self.jira_keys) == (head_ref, keys):
            return
        self.head_ref, self.jira_keys = head_ref, keys
        self._record(DeliveryLinked(aggregate_id=str(self.id), occurred_at=at, jira_keys=keys))
