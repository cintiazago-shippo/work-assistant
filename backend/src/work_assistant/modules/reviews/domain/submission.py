"""Posting my review (S5.5, REV-FR-05, SEC-NFR-16). Pure Python: no I/O.

What the preview shows and what *Post review* checks again: the event and summary rules, and
which ticked comments are on a line that changed since I wrote them (by the line's text).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from work_assistant.modules.reviews.domain.diff import Hunk
from work_assistant.modules.reviews.domain.draft import MAX_BODY, DraftComment
from work_assistant.modules.reviews.domain.review_request import REVIEW_EVENTS
from work_assistant.shared_kernel.domain.errors import InvalidValue

#: (side, line number) → the line's text, for one file of the current diff.
type FileLines = Mapping[tuple[str, int], str]


def line_texts(file_hunks: Iterable[Hunk]) -> dict[tuple[str, int], str]:
    """Every line an inline comment can go on: ``new`` for added and unchanged lines, ``old``
    for removed ones (as GitHub's RIGHT / LEFT)."""
    lines: dict[tuple[str, int], str] = {}
    for hunk in file_hunks:
        for line in hunk.lines:
            if line.kind == "del" and line.old is not None:
                lines["old", line.old] = line.text
            elif line.new is not None:
                lines["new", line.new] = line.text
    return lines


def check_review(event: str, body: str, ticked: int) -> str:
    """The summary, trimmed. Request changes needs a summary; Comment needs a summary or a
    ticked comment."""
    if event not in REVIEW_EVENTS:
        raise InvalidValue("the event is COMMENT, APPROVE or REQUEST_CHANGES")
    text = body.strip()
    if len(text) > MAX_BODY:
        raise InvalidValue(f"the summary is at most {MAX_BODY:,} characters")
    if event == "REQUEST_CHANGES" and not text:
        raise InvalidValue("requesting changes needs a summary")
    if event == "COMMENT" and not text and not ticked:
        raise InvalidValue("a comment review needs a summary or at least one comment")
    return text


@dataclass(frozen=True, slots=True)
class Flag:
    draft_id: str
    reason: str


def flags(
    drafts: Sequence[DraftComment], head_sha: str, files: Mapping[str, FileLines]
) -> list[Flag]:
    """Ticked comments to check before posting: written on an older commit and their line is
    gone from the diff or its text changed (a draft without its line's text: any older commit).
    A file comment is flagged only when the file left the PR."""
    found: list[Flag] = []
    for draft in drafts:
        lines = files.get(draft.file)
        if lines is None:
            found.append(Flag(str(draft.id), "the file is no longer in this PR"))
            continue
        if draft.line is None or draft.head_sha == head_sha:
            continue
        now = lines.get((draft.side, draft.line))
        if now is None:
            found.append(Flag(str(draft.id), "the line is no longer in the diff"))
        elif draft.line_text is None:
            found.append(Flag(str(draft.id), "written on an older commit"))
        elif now != draft.line_text:
            found.append(Flag(str(draft.id), "the line changed since you wrote this"))
    return found
