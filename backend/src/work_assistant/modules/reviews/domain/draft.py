"""DraftComment aggregate (specs/03, F4 REV-FR-04, S5.4). Pure Python: no I/O.

A comment I'm writing on a PR: on a line (``line`` and ``side``) or on a file (``line`` None,
for a finding off the diff). Posted only when I click *Post review* (S5.5).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar

from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId

MAX_BODY = 10_000
SIDES = ("new", "old")


class DraftCommentId(EntityId):
    prefix = "draft_comment"


def clean_body(body: str) -> str:
    text = body.strip()
    if not text:
        raise InvalidValue("a comment needs some text")
    if len(text) > MAX_BODY:
        raise InvalidValue(f"a comment is at most {MAX_BODY:,} characters")
    return text


@dataclass(frozen=True, kw_only=True)
class DraftCommentSaved(DomainEvent):
    event_type: ClassVar[str] = "Reviews.DraftCommentSaved"
    request_id: str


class DraftComment(AggregateRoot[DraftCommentId]):
    def __init__(
        self,
        id: DraftCommentId,  # noqa: A002
        *,
        request_id: str,
        file: str,
        line: int | None,
        side: str,
        body: str,
        finding_id: str | None,
        head_sha: str,
        created_at: datetime,
        updated_at: datetime,
        line_text: str | None = None,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        self.request_id = request_id
        self.file = file
        self.line = line
        self.side = side
        self.body = body
        self.finding_id = finding_id
        self.head_sha = head_sha
        #: The line's text when written (S5.5): how *Post review* tells a line that changed.
        self.line_text = line_text
        self.created_at = created_at
        self.updated_at = updated_at

    @classmethod
    def write(
        cls,
        *,
        request_id: str,
        file: str,
        line: int | None,
        side: str,
        body: str,
        head_sha: str,
        at: datetime,
        finding_id: str | None = None,
        line_text: str | None = None,
    ) -> "DraftComment":
        if not file.strip():
            raise InvalidValue("a comment belongs to a file")
        if side not in SIDES:
            raise InvalidValue("side is new or old")
        if line is not None and line < 1:
            raise InvalidValue("lines start at 1")
        draft = cls(
            DraftCommentId.new(),
            request_id=request_id,
            file=file,
            line=line,
            side=side,
            body=clean_body(body),
            finding_id=finding_id,
            head_sha=head_sha,
            created_at=at,
            updated_at=at,
            line_text=line_text if line is not None else None,
        )
        draft._saved(at)
        return draft

    def edit(self, body: str, *, at: datetime) -> None:
        text = clean_body(body)
        if text != self.body:
            self.body = text
            self.updated_at = at
            self._saved(at)

    def _saved(self, at: datetime) -> None:
        self._record(
            DraftCommentSaved(aggregate_id=str(self.id), occurred_at=at, request_id=self.request_id)
        )
