"""Declaration of background jobs offered by modules."""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

_JOB_NAME = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class JobDefinition:
    """A background job a module offers (run by the job worker, see ``JobQueue``).

    ``name`` is ``"<module>.<job>"``. ``handler`` receives the keyword arguments given to
    ``JobQueue.enqueue``. A job with ``cron`` (5 fields, user's timezone) also runs on
    that schedule; its handler then receives ``timestamp: int`` (Unix seconds).
    Handlers must be idempotent: a job can run again after a crash or retry.
    """

    name: str
    handler: Callable[..., Awaitable[None]]
    retries: int = 3
    cron: str | None = None
    queue: str = "default"

    def __post_init__(self) -> None:
        if not _JOB_NAME.match(self.name):
            raise ValueError(f"job name {self.name!r} must look like '<module>.<job>'")
        if self.retries < 0:
            raise ValueError("retries must be >= 0")
