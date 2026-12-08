"""Time-sortable identifiers (UUIDv7, RFC 9562) for all aggregates.

Python 3.13 has no ``uuid.uuid7``; this implementation keeps ids monotonic inside the
process: within one millisecond a 12-bit counter in ``rand_a`` is incremented.
"""

import os
import threading
import time
import uuid
from typing import ClassVar, Self

from work_assistant.shared_kernel.domain.errors import NotFound

_lock = threading.Lock()
_last_ms = 0
_counter = 0
_COUNTER_MAX = 0xFFF


def uuid7() -> uuid.UUID:
    global _last_ms, _counter  # noqa: PLW0603
    with _lock:
        now_ms = time.time_ns() // 1_000_000
        if now_ms > _last_ms:
            _last_ms = now_ms
            _counter = int.from_bytes(os.urandom(2)) & 0x7FF  # leave room to increment
        else:
            _counter += 1
            if _counter > _COUNTER_MAX:  # counter overflow: borrow the next millisecond
                _last_ms += 1
                _counter = 0
        ms, counter = _last_ms, _counter

    rand_b = int.from_bytes(os.urandom(8)) & ((1 << 62) - 1)
    value = (ms & ((1 << 48) - 1)) << 80
    value |= 0x7 << 76  # version 7
    value |= counter << 64
    value |= 0b10 << 62  # RFC 9562 variant
    value |= rand_b
    return uuid.UUID(int=value)


class EntityId:
    """Base class for typed ids: ``class TodoId(EntityId): prefix = "todo"``.

    Typed ids stop a ``TodoId`` being passed where a ``TaskId`` is expected.
    """

    prefix: ClassVar[str] = "id"
    __slots__ = ("value",)

    def __init__(self, value: uuid.UUID) -> None:
        if value.version != 7:
            raise ValueError(f"{type(self).__name__} must be a UUIDv7, got v{value.version}")
        self.value = value

    @classmethod
    def new(cls) -> Self:
        return cls(uuid7())

    @classmethod
    def parse(cls, raw: str) -> Self:
        """An id from outside (URL, request body). One that is not a UUIDv7 cannot name
        anything, so it is reported as ``NotFound`` (HTTP 404), not as a server error."""
        try:
            return cls(uuid.UUID(raw))
        except ValueError:
            raise NotFound(f"no {cls.prefix} with id {raw!r}") from None

    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and other.value == self.value

    def __hash__(self) -> int:
        return hash((type(self), self.value))

    def __lt__(self, other: Self) -> bool:
        return self.value < other.value

    def __str__(self) -> str:
        return str(self.value)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.value})"
