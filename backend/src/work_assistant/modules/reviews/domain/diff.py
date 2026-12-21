"""Which lines of a unified diff GitHub takes an inline comment on (S5.3). Pure.

A comment goes on a line inside a hunk: on the new side for added and unchanged lines, on the
old side for removed ones. A finding on any other line becomes a file note.
"""

import re
from dataclasses import dataclass

_HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


@dataclass(frozen=True, slots=True)
class DiffLines:
    """Line numbers, as ``(first, last)`` ranges, a comment can go on."""

    new: tuple[tuple[int, int], ...] = ()
    old: tuple[tuple[int, int], ...] = ()

    def has(self, side: str, line: int) -> bool:
        ranges = self.new if side == "new" else self.old
        return any(first <= line <= last for first, last in ranges)


def _ranges(lines: list[int]) -> tuple[tuple[int, int], ...]:
    out: list[tuple[int, int]] = []
    for n in sorted(set(lines)):
        if out and n == out[-1][1] + 1:
            out[-1] = (out[-1][0], n)
        else:
            out.append((n, n))
    return tuple(out)


def diff_lines(patch: str) -> DiffLines:
    new: list[int] = []
    old: list[int] = []
    new_at = old_at = 0
    in_hunk = False
    for line in patch.splitlines():
        hunk = _HUNK.match(line)
        if hunk:
            old_at, new_at, in_hunk = int(hunk[1]), int(hunk[2]), True
            continue
        if not in_hunk or line.startswith("\\"):
            continue
        if line.startswith("+"):
            new.append(new_at)
            new_at += 1
        elif line.startswith("-"):
            old.append(old_at)
            old_at += 1
        else:
            new.append(new_at)
            old.append(old_at)
            new_at += 1
            old_at += 1
    return DiffLines(_ranges(new), _ranges(old))


@dataclass(frozen=True, slots=True)
class DiffLine:
    """One line of a hunk: ``add`` (new side), ``del`` (old side) or ``ctx`` (both)."""

    kind: str
    old: int | None
    new: int | None
    text: str


@dataclass(frozen=True, slots=True)
class Hunk:
    header: str
    lines: tuple[DiffLine, ...]


def hunks(patch: str) -> tuple[Hunk, ...]:
    """The hunks of a file's patch, each line with its old and new numbers (S5.4)."""
    out: list[Hunk] = []
    header: str | None = None
    lines: list[DiffLine] = []
    old_at = new_at = 0
    for raw in patch.splitlines():
        match = _HUNK.match(raw)
        if match:
            if header is not None:
                out.append(Hunk(header, tuple(lines)))
            header, lines = raw, []
            old_at, new_at = int(match[1]), int(match[2])
            continue
        if header is None or raw.startswith("\\"):
            continue
        if raw.startswith("+"):
            lines.append(DiffLine("add", None, new_at, raw[1:]))
            new_at += 1
        elif raw.startswith("-"):
            lines.append(DiffLine("del", old_at, None, raw[1:]))
            old_at += 1
        else:
            lines.append(DiffLine("ctx", old_at, new_at, raw[1:]))
            old_at += 1
            new_at += 1
    if header is not None:
        out.append(Hunk(header, tuple(lines)))
    return tuple(out)
