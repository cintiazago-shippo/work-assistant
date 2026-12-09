"""Events of the agents platform that are not raised by the run aggregate."""

from dataclasses import dataclass
from typing import ClassVar

from work_assistant.shared_kernel.domain.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class RunLogged(DomainEvent):
    """A line was added to a run's log: the UI fetches lines after ``seq``."""

    event_type: ClassVar[str] = "Agents.RunLogged"
    seq: int
    kind: str
