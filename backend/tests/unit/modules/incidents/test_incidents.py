"""S6.1: opening investigations from a link or blank, edits, status rules (INC-FR-01)."""

from datetime import UTC, datetime, timedelta
from types import TracebackType
from typing import Any, Self, cast

import pytest

from work_assistant.modules.incidents.application.use_cases import (
    EditInvestigation,
    Filters,
    InvestigationsHandler,
    OpenInvestigation,
    parse,
)
from work_assistant.modules.incidents.domain.investigation import (
    Investigation,
    InvestigationChanged,
    InvestigationId,
    InvestigationOpened,
    InvestigationResolved,
)
from work_assistant.modules.incidents.domain.sources import NOT_A_SOURCE, parse_source
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import (
    ConcurrencyConflict,
    InvalidValue,
    InvariantViolation,
    NotFound,
)
from work_assistant.shared_kernel.testing import FixedClock

NOW = datetime(2026, 12, 21, 15, 0, tzinfo=UTC)
INCIDENT_IO = "https://app.incident.io/shippo/incidents/221"


# --- sources --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "system", "key", "detail", "alerting"),
    [
        ("CET-123", "jira", "CET-123", "", False),
        ("https://goshippo.atlassian.net/browse/CET-1840", "jira", "CET-1840", "", False),
        (
            "goshippo.atlassian.net/jira/software/c/projects/CET/boards/1?selectedIssue=CET-77",
            "jira", "CET-77", "", False,
        ),
        (INCIDENT_IO, "incidentio", "221", "", True),
        ("https://app.incident.io/shippo/incidents/01HX9ABC?tab=timeline", "incidentio",
         "01HX9ABC", "", True),
        ("https://shippo.slack.com/archives/C04ABCDEF/p1734789012345678", "slack",
         "C04ABCDEF/1734789012.345678", "", False),
        ("https://one.newrelic.com/redirect/entity/MTIzNDU2fEFQTXxBUFBMSUNBVElPTnwxMjM0NQ",
         "newrelic", "MTIzNDU2fEFQTXxBUFBMSUNBVElPTnwxMjM0NQ", "entity", False),
        ("https://one.newrelic.com/errors-inbox?entityGuid=MTIzNDU2fEFQTXxBUFBMSUNBVElPTnw5",
         "newrelic", "MTIzNDU2fEFQTXxBUFBMSUNBVElPTnw5", "error", False),
        ("https://one.newrelic.com/alerts-ai/issues/7f3c2a10-1b2c-4d5e-8f90-1234567890ab",
         "newrelic", "7f3c2a10-1b2c-4d5e-8f90-1234567890ab", "issue", True),
    ],
)  # fmt: skip
def test_sources_are_recognised(
    text: str, system: str, key: str, detail: str, alerting: bool
) -> None:
    source = parse_source(text)
    assert (source.system, source.key, source.detail, source.alerting) == (
        system, key, detail, alerting,
    )  # fmt: skip


@pytest.mark.parametrize(
    "text",
    ["", "hello world", "cet-123", "https://github.com/goshippo/x/pull/1",
     "https://app.incident.io/shippo/settings", "https://shippo.slack.com/archives/C04ABCDEF"],
)  # fmt: skip
def test_anything_else_is_refused(text: str) -> None:
    with pytest.raises(InvalidValue, match=NOT_A_SOURCE):
        parse_source(text)


def test_parse_says_which_kind_it_opens_as() -> None:
    assert parse(INCIDENT_IO).kind == "incident"
    assert parse("CET-1").kind == "bug"


# --- the aggregate --------------------------------------------------------------------


def opened(**kw: Any) -> Investigation:
    item = Investigation.open(number=12, title="  Label  purchase slow ", at=NOW, **kw)
    item.pull_events()
    return item


def test_opening_from_a_source_or_blank() -> None:
    item = Investigation.open(number=12, title="Slow", at=NOW, source=parse_source(INCIDENT_IO))
    [event] = item.pull_events()
    assert isinstance(event, InvestigationOpened)
    assert event.activity().summary == "Opened investigation #12 · Slow"
    assert (item.kind, item.severity, item.status) == ("incident", "SEV3", "open")
    blank = opened(kind=None, severity="SEV2")
    assert (blank.title, blank.kind, blank.severity, blank.sources) == (
        "Label purchase slow", "bug", "SEV2", (),
    )  # fmt: skip
    for bad in ({"kind": "outage"}, {"severity": "P1"}):
        with pytest.raises(InvalidValue):
            opened(**bad)


def test_edits_and_sources() -> None:
    item = opened()
    item.edit(at=NOW, title="Label purchase slow")  # same: nothing to save
    assert item.pull_events() == []
    item.edit(at=NOW, kind="incident", severity="SEV1", notes_md="Started at 10:35")
    item.add_source(parse_source("CET-1840"), at=NOW)
    item.add_source(parse_source("https://goshippo.atlassian.net/browse/CET-1840"), at=NOW)
    assert [s.key for s in item.sources] == ["CET-1840"]  # once
    assert all(isinstance(e, InvestigationChanged) for e in item.pull_events())
    item.remove_source(0, at=NOW)
    assert item.sources == ()
    with pytest.raises(InvalidValue):
        item.remove_source(3, at=NOW)


def test_status_rules() -> None:
    item = opened()
    later = NOW + timedelta(hours=1)
    item.move("mitigated", at=later)
    item.move("investigating", at=later)  # back and forth is fine
    for illegal in ("resolved", "closed"):
        with pytest.raises(InvariantViolation):
            item.move(illegal, at=later)
    with pytest.raises(InvariantViolation, match="root cause"):
        item.resolve(at=later, root_cause_md="  ")
    item.pull_events()
    item.resolve(at=later, root_cause_md="Deploy #402 removed the cache\nDetails…")
    resolved = [e for e in item.pull_events() if isinstance(e, InvestigationResolved)]
    assert resolved[0].activity().summary == "Resolved investigation #12 · Label purchase slow"
    assert (item.status, item.resolved_at, item.root_cause_line) == (
        "resolved", later, "Deploy #402 removed the cache",
    )  # fmt: skip
    with pytest.raises(InvariantViolation):
        item.move("mitigated", at=later)  # a resolved one reopens as investigating
    item.move("closed", at=later)
    item.move("investigating", at=later)
    assert (item.resolved_at, item.closed_at) == (None, None)
    item.resolve(at=later, root_cause_md=None, unknown=True)
    assert item.root_cause_line == "Unknown"


# --- use cases with fakes -------------------------------------------------------------


class Repo:
    def __init__(self, uow: "Uow") -> None:
        self._uow = uow

    async def add(self, item: Investigation) -> None:
        item.version = 1
        self._uow.store[item.id] = item

    async def get(self, item_id: InvestigationId) -> Investigation:
        if item_id not in self._uow.store:
            raise NotFound(str(item_id))
        return self._uow.store[item_id]

    async def save(self, item: Investigation, *, expected_version: int | None = None) -> None:
        if expected_version is not None and expected_version != item.version:
            raise ConcurrencyConflict("stale")
        if item.pending_events:
            item.version += 1

    async def save_source_states(self, item: Investigation) -> None:
        pass

    async def next_number(self) -> int:
        return 1 + max((x.number for x in self._uow.store.values()), default=0)

    async def search(self, *, kinds: Any, severities: Any, statuses: Any) -> list[Investigation]:
        found = [
            x for x in self._uow.store.values()
            if (not kinds or x.kind in kinds) and (not severities or x.severity in severities)
            and (not statuses or x.status in statuses)
        ]  # fmt: skip
        return sorted(found, key=lambda x: x.updated_at, reverse=True)


class Uow:
    def __init__(self) -> None:
        self.store: dict[InvestigationId, Investigation] = {}

    @property
    def investigations(self) -> Repo:
        return Repo(self)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, t: type[BaseException] | None, e: BaseException | None, tb: TracebackType | None
    ) -> None:
        return None

    async def commit(self) -> None:
        for item in self.store.values():
            cast("AggregateRoot[Any]", item).pull_events()


@pytest.fixture
def handler() -> InvestigationsHandler:
    uow = Uow()
    return InvestigationsHandler(lambda: uow, FixedClock(NOW))  # type: ignore[arg-type,return-value]


async def test_inc_fr_01_open_list_edit(handler: InvestigationsHandler) -> None:
    first = await handler.open(OpenInvestigation(INCIDENT_IO, "Label purchase slow"))
    second = await handler.open(OpenInvestigation(None, "Batch export", "bug", "SEV4"))
    from_link = await handler.open(OpenInvestigation("CET-9", None))
    assert (first.number, second.number, from_link.number) == (1, 2, 3)
    assert (first.kind, from_link.title) == ("incident", "CET-9")
    with pytest.raises(InvalidValue):
        await handler.open(OpenInvestigation(None, "  "))

    edited = await handler.edit(EditInvestigation(first.id, 1, severity="SEV2", status="mitigated"))
    assert (edited.severity, edited.status, edited.version) == ("SEV2", "mitigated", 2)
    with pytest.raises(ConcurrencyConflict):
        await handler.edit(EditInvestigation(first.id, 1, title="x"))
    incidents = await handler.list(Filters(kinds=("incident",)))
    assert [x.number for x in incidents] == [1]
    with_source = await handler.add_source(
        second.id, "https://shippo.slack.com/archives/C04ABCDEF/p1734789012345678"
    )
    assert [s.system for s in with_source.sources] == ["slack"]
    assert (await handler.remove_source(second.id, 0)).sources == ()
