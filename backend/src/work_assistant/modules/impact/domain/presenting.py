"""What present mode shows besides the report (F8 IMP-FR-20, M3.5-D26, D27, S3.5.5). Pure Python.

My name on the slides (Settings → Impact) and the "What's next" text of a period, both mine and
stored only in the app.
"""

from work_assistant.shared_kernel.domain.errors import InvalidValue

MAX_NAME = 80
MAX_WHATS_NEXT = 1000


def clean_name(text: str | None) -> str | None:
    """One line, at most 80 characters; empty → no name (the suggestion is used)."""
    line = " ".join((text or "").split())
    if len(line) > MAX_NAME:
        raise InvalidValue(f"a name is at most {MAX_NAME} characters")
    return line or None


def clean_whats_next(text: str | None) -> str | None:
    """A few sentences, at most 1,000 characters; line breaks kept, ends trimmed."""
    value = "\n".join(line.rstrip() for line in (text or "").strip().splitlines())
    if len(value) > MAX_WHATS_NEXT:
        raise InvalidValue(f"What's next is at most {MAX_WHATS_NEXT:,} characters")
    return value or None
