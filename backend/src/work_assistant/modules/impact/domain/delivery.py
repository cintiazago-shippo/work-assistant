"""What I delivered (F8 Domain). S3.5.1 fills GitHub PRs; Jira, links, rating and curation
arrive in later slices. Pure Python."""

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


class DeliveryId(EntityId):
    prefix = "delivery"


class DeliverySource(StrEnum):
    GITHUB_PR = "github_pr"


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
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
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
