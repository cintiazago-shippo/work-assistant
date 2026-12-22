"""In-memory repositories for the incidents use cases (S6.3)."""

from types import TracebackType
from typing import Any, Self

from work_assistant.modules.incidents.domain.hypotheses import Hypothesis, HypothesisId
from work_assistant.modules.incidents.domain.investigation import Investigation, InvestigationId
from work_assistant.modules.incidents.domain.runs import InvestigationRun
from work_assistant.modules.incidents.domain.signals import Signal, SignalId
from work_assistant.modules.incidents.domain.timeline import TimelineEntry, TimelineEntryId
from work_assistant.shared_kernel.domain.errors import NotFound


class _Store:
    def __init__(self) -> None:
        self.items: dict[Any, Any] = {}

    async def add(self, item: Any) -> None:
        item.version = 1
        item.pull_events()
        self.items[item.id] = item

    async def get(self, item_id: Any) -> Any:
        if item_id not in self.items:
            raise NotFound(str(item_id))
        return self.items[item_id]

    async def save(self, item: Any, *, expected_version: int | None = None) -> None:
        if item.pull_events():
            item.version += 1

    async def remove(self, item: Any) -> None:
        self.items.pop(item.id, None)

    def of(self, investigation_id: str) -> list[Any]:
        return [x for x in self.items.values() if x.investigation_id == investigation_id]

    async def for_investigation(self, investigation_id: str) -> list[Any]:
        return self.of(investigation_id)

    async def count(self, investigation_id: str) -> int:
        return len(self.of(investigation_id))


class Investigations(_Store):
    async def get(self, item_id: InvestigationId) -> Investigation:
        return await super().get(item_id)  # type: ignore[no-any-return]

    async def save_source_states(self, item: Investigation) -> None:
        item.pull_events()

    async def next_number(self) -> int:
        return len(self.items) + 1

    async def by_fix_task(self, task_id: str) -> Investigation | None:
        return next((x for x in self.items.values() if x.fix_task_id == task_id), None)

    async def search(
        self, *, kinds: Any = (), severities: Any = (), statuses: Any = ()
    ) -> list[Investigation]:
        found = [
            x
            for x in self.items.values()
            if (not kinds or x.kind in kinds)
            and (not severities or x.severity in severities)
            and (not statuses or x.status in statuses)
        ]
        return sorted(found, key=lambda x: x.updated_at, reverse=True)


class Signals(_Store):
    async def get(self, item_id: SignalId) -> Signal:
        return await super().get(item_id)  # type: ignore[no-any-return]

    async def remove_from_source(self, investigation_id: str, source: str) -> None:
        for s in list(self.of(investigation_id)):
            if s.source == source and s.added_by == "app":
                del self.items[s.id]


class Hypotheses(_Store):
    async def get(self, item_id: HypothesisId) -> Hypothesis:
        return await super().get(item_id)  # type: ignore[no-any-return]


class Timeline(_Store):
    async def get(self, item_id: TimelineEntryId) -> TimelineEntry:
        return await super().get(item_id)  # type: ignore[no-any-return]

    async def for_investigation(self, investigation_id: str) -> list[TimelineEntry]:
        return sorted(self.of(investigation_id), key=lambda e: (e.at, e.created_at))

    async def remove_from_source(self, investigation_id: str, source: str) -> None:
        for e in list(self.of(investigation_id)):
            if e.kind == "source" and e.source == source:
                del self.items[e.id]


class Runs(_Store):
    async def by_agent_run(self, agent_run_id: str) -> InvestigationRun | None:
        return next((r for r in self.items.values() if r.agent_run_id == agent_run_id), None)

    async def for_investigation(self, investigation_id: str) -> list[InvestigationRun]:
        return sorted(self.of(investigation_id), key=lambda r: -r.number)


class Uow:
    def __init__(self) -> None:
        self.investigations = Investigations()
        self.signals = Signals()
        self.hypotheses = Hypotheses()
        self.timeline = Timeline()
        self.runs = Runs()
        self.commits = 0

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, t: type[BaseException] | None, e: BaseException | None, tb: TracebackType | None
    ) -> None:
        return None

    async def commit(self) -> None:
        self.commits += 1
