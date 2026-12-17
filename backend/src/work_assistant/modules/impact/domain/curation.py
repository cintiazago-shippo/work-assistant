"""What I present (F8 IMP-FR-14, M3.5-D23, S3.5.4). Pure Python.

A delivery is pinned (leads the highlights and the presentation), hidden (never in the
presentation or the export; the page's numbers keep it) and may carry a short note.
"""

from dataclasses import dataclass, replace
from typing import ClassVar

from work_assistant.shared_kernel.domain.errors import InvalidValue
from work_assistant.shared_kernel.domain.events import DomainEvent

MAX_NOTE = 280


@dataclass(frozen=True, slots=True)
class Curation:
    pinned: bool = False
    hidden: bool = False
    note: str | None = None

    def changed(
        self, *, pinned: bool | None = None, hidden: bool | None = None, note: str | None = None
    ) -> "Curation":
        """``None`` keeps a field; an empty note removes it."""
        return replace(
            self,
            pinned=self.pinned if pinned is None else pinned,
            hidden=self.hidden if hidden is None else hidden,
            note=self.note if note is None else clean_note(note),
        )


def clean_note(text: str) -> str | None:
    """One paragraph, at most 280 characters (a line for a slide); empty → no note."""
    line = " ".join(text.split())
    if len(line) > MAX_NOTE:
        raise InvalidValue(f"a note is at most {MAX_NOTE} characters")
    return line or None


@dataclass(frozen=True, kw_only=True)
class DeliveryCurated(DomainEvent):
    event_type: ClassVar[str] = "Impact.DeliveryCurated"
    pinned: bool
    hidden: bool
    note: str | None
