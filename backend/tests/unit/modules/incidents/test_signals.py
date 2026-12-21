"""S6.2: signals — the domain rules, collection with a fake reader, the facade reader against
fake Jira, GitHub and New Relic (INC-FR-02, 11; INC-NFR-02)."""

import base64
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, ClassVar, Self

import pytest

from work_assistant.modules.incidents.application.ports import SourceRead, SourceUnavailable
from work_assistant.modules.incidents.application.signals import NewSignal, SignalsHandler
from work_assistant.modules.incidents.domain.investigation import Investigation, InvestigationId
from work_assistant.modules.incidents.domain.signals import (
    MAX_TEXT,
    Draft,
    Signal,
    SignalId,
    clip,
    error_rate_nrql,
    jira_severity,
    new_relic_severity,
)
from work_assistant.modules.incidents.domain.sources import SourceRef, parse_source
from work_assistant.modules.incidents.infrastructure.source_reader import (
    FacadeSourceReader,
    _from_guid,
)
from work_assistant.platform.integrations.api import (
    GITHUB,
    JIRA,
    MCP_READER,
    JiraComment,
    JiraIssue,
    McpSourceUnavailable,
    McpToolError,
    PullRequestSummary,
)
from work_assistant.shared_kernel.application.facades import FacadeRegistry
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation, NotFound
from work_assistant.shared_kernel.testing import FixedClock

NOW = datetime(2026, 12, 21, 15, 0, tzinfo=UTC)
GUID = base64.b64encode(b"1234567|APM|APPLICATION|987654").decode().rstrip("=")


# --- domain ---------------------------------------------------------------------------


def test_severity_maps_and_nrql() -> None:
    assert [jira_severity(p) for p in ("Highest", "High", "Medium", "Low", "Lowest", None)] == [
        "SEV1", "SEV2", "SEV3", "SEV4", "SEV4", None,
    ]  # fmt: skip
    assert [new_relic_severity(p) for p in ("CRITICAL", "HIGH", "MEDIUM", None)] == [
        "SEV2", "SEV3", "SEV4", None,
    ]  # fmt: skip
    apm = error_rate_nrql("APPLICATION", "a'b")
    assert apm.startswith("SELECT percentage(count(*), WHERE error IS true)")
    assert "entityGuid = 'ab'" in apm
    assert "SINCE 24 hours ago TIMESERIES 30 minutes" in apm
    host = error_rate_nrql("HOST", "g")
    assert host.startswith("SELECT count(*) AS 'Errors' FROM TransactionError")
    assert _from_guid(GUID) == ("1234567", "APPLICATION")
    assert _from_guid("not-a-guid") == (None, None)


def test_signals_mine_and_the_apps() -> None:
    long = clip("x" * (MAX_TEXT + 10))
    assert len(long) == MAX_TEXT
    assert long.endswith("longer than 20,000 characters)")
    app = Signal.from_source(
        investigation_id="i", source="newrelic:g", draft=Draft("errors", " Timeout "), created=NOW
    )
    assert (app.title, app.added_by) == ("Timeout", "app")
    with pytest.raises(InvariantViolation):
        app.edit(at=NOW, title="x")
    mine = Signal.mine(
        investigation_id="i", kind="note", title="Rolled back", body_md="at 11:02", url=None, at=NOW
    )
    mine.edit(at=NOW, url="https://grafana/x")
    assert (mine.added_by, mine.url) == ("me", "https://grafana/x")
    for bad in ({"kind": "errors"}, {"body_md": "", "url": None}, {"url": "ftp://x"}):
        args: dict[str, Any] = {
            "investigation_id": "i", "kind": "note", "title": "t", "body_md": "b", "url": None,
            "at": NOW, **bad,
        }  # fmt: skip
        with pytest.raises(InvalidValue):
            Signal.mine(**args)


def test_source_states() -> None:
    item = Investigation.open(
        number=1, title="incident.io 221", at=NOW, source=parse_source("CET-9")
    )
    item.source_state("jira:CET-9", "collecting", at=NOW)
    assert item.sources[0].state == "collecting"
    item.source_state("jira:CET-9", "failed", at=NOW, reason="Jira is down", took_ms=40)
    s = item.sources[0]
    assert (s.state, s.reason, s.collected_at, s.took_ms) == ("failed", "Jira is down", NOW, 40)
    item.source_state("jira:OTHER-1", "collected", at=NOW)  # gone: ignored
    with pytest.raises(InvalidValue):
        item.source_state("jira:CET-9", "weird", at=NOW)


# --- collection with fakes ------------------------------------------------------------


class Repo:
    def __init__(self, store: dict[Any, Any]) -> None:
        self.store = store

    async def get(self, item_id: Any) -> Any:
        if item_id not in self.store:
            raise NotFound(str(item_id))
        return self.store[item_id]

    async def save(self, item: Any, *, expected_version: int | None = None) -> None:
        item.pull_events()

    async def add(self, item: Any) -> None:
        self.store[item.id] = item

    async def save_source_states(self, item: Any) -> None:
        item.pull_events()


class Signals:
    def __init__(self) -> None:
        self.items: dict[SignalId, Signal] = {}

    async def add(self, signal: Signal) -> None:
        self.items[signal.id] = signal

    async def get(self, signal_id: SignalId) -> Signal:
        if signal_id not in self.items:
            raise NotFound(str(signal_id))
        return self.items[signal_id]

    async def save(self, signal: Signal) -> None:
        pass

    async def remove(self, signal: Signal) -> None:
        self.items.pop(signal.id, None)

    async def for_investigation(self, investigation_id: str) -> list[Signal]:
        return [s for s in self.items.values() if s.investigation_id == investigation_id]

    async def remove_from_source(self, investigation_id: str, source: str) -> None:
        for s in list(self.items.values()):
            mine = s.investigation_id == investigation_id and s.source == source
            if mine and s.added_by == "app":
                del self.items[s.id]

    async def count(self, investigation_id: str) -> int:
        return len(await self.for_investigation(investigation_id))


class Uow:
    def __init__(self) -> None:
        self.store: dict[InvestigationId, Investigation] = {}
        self.signal_store = Signals()

    @property
    def investigations(self) -> Repo:
        return Repo(self.store)

    @property
    def signals(self) -> Signals:
        return self.signal_store

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, t: type[BaseException] | None, e: BaseException | None, tb: TracebackType | None
    ) -> None:
        return None

    async def commit(self) -> None:
        pass


class Reader:
    def __init__(self) -> None:
        self.reads: dict[str, SourceRead | SourceUnavailable] = {}

    async def read(self, source: SourceRef) -> SourceRead:
        result = self.reads[source.ref]
        if isinstance(result, SourceUnavailable):
            raise result
        return result

    async def preview(self, source: SourceRef) -> SourceRead:
        result = await self.read(source)
        return SourceRead([], result.title, result.severity)


@pytest.fixture
def world() -> tuple[Uow, Reader, SignalsHandler, Investigation]:
    uow, reader = Uow(), Reader()
    item = Investigation.open(number=1, title="CET-9", at=NOW, source=parse_source("CET-9"))
    item.add_source(parse_source("https://app.incident.io/shippo/incidents/221"), at=NOW)
    uow.store[item.id] = item
    handler = SignalsHandler(lambda: uow, reader, FixedClock(NOW))  # type: ignore[arg-type,return-value]
    return uow, reader, handler, item


async def test_inc_fr_02_collect_replaces_the_apps_signals_and_keeps_mine(
    world: tuple[Uow, Reader, SignalsHandler, Investigation],
) -> None:
    _uow, reader, handler, item = world
    iid = str(item.id)
    reader.reads = {
        "jira:CET-9": SourceRead(
            [Draft("ticket", "CET-9 · Webhooks twice"), Draft("comments", "2 comments")],
            "Webhooks twice",
            "SEV2",
        ),
        "incidentio:221": SourceUnavailable("incident.io isn't connected", not_connected=True),
    }
    mine = await handler.add(NewSignal(iid, "note", "Rolled back", "at 11:02"))
    await handler.collect(iid)
    view = await handler.list(iid)
    assert sorted(s.kind for s in view.items) == ["comments", "note", "ticket"]
    states = {s.system: (s.state, s.reason) for s in view.sources}
    assert states == {
        "jira": ("collected", None),
        "incidentio": ("not_connected", "incident.io isn't connected"),
    }
    assert item.title == "Webhooks twice"  # opened without a title: the source's

    reader.reads["jira:CET-9"] = SourceRead([Draft("ticket", "CET-9 · Webhooks twice")])
    await handler.collect(iid, "jira:CET-9")
    view = await handler.list(iid)
    assert sorted(s.kind for s in view.items) == ["note", "ticket"]
    assert any(s.id == mine.id for s in view.items)

    reader.reads["jira:CET-9"] = SourceUnavailable("Jira is down")
    await handler.collect(iid, "jira:CET-9")
    view = await handler.list(iid)
    assert sorted(s.kind for s in view.items) == ["note", "ticket"]  # a failed read keeps them
    assert view.sources[0].state == "failed"


async def test_my_signals_and_the_preview(
    world: tuple[Uow, Reader, SignalsHandler, Investigation],
) -> None:
    _uow, reader, handler, item = world
    iid = str(item.id)
    added = await handler.add(NewSignal(iid, "link", "Grafana", url="https://grafana/x"))
    edited = await handler.edit(iid, added.id, title="Grafana board", body_md=None, url=None)
    assert edited.title == "Grafana board"
    await handler.collect(iid, "nothing:here")  # no such source: nothing read
    reader.reads["jira:CET-9"] = SourceRead([Draft("ticket", "t")], "Webhooks twice", "SEV2")
    await handler.collect(iid, "jira:CET-9")
    app = next(s for s in (await handler.list(iid)).items if s.added_by == "app")
    with pytest.raises(InvariantViolation):
        await handler.remove(iid, app.id)
    await handler.remove(iid, added.id)
    with pytest.raises(NotFound):
        await handler.edit("investigation_x", app.id, title="x", body_md=None, url=None)

    preview = await handler.preview("CET-9")
    assert (preview.title, preview.severity, preview.reason) == ("Webhooks twice", "SEV2", None)
    off = SourceUnavailable("incident.io isn't connected", not_connected=True)
    reader.reads["incidentio:221"] = off
    preview = await handler.preview("https://app.incident.io/shippo/incidents/221")
    assert (preview.title, preview.kind, preview.reason) == (
        None, "incident", "incident.io isn't connected",
    )  # fmt: skip


# --- the facade reader ----------------------------------------------------------------


class FakeJira:
    async def issue(self, key: str) -> JiraIssue:
        if key != "CET-9":
            raise NotFound("Jira has no issue")
        return JiraIssue(
            key="CET-9", summary="Webhooks sent twice", status="In Progress",
            status_category="In Progress", issue_type="Bug", priority="High", assignee=None,
            project="CET", labels=(), url="https://shippo.atlassian.net/browse/CET-9",
            updated_at=NOW, description_md="Shopify stores get each webhook twice.",
        )  # fmt: skip

    async def comments(self, key: str, *, limit: int = 20) -> list[JiraComment]:
        return [JiraComment("Ana", "Seen since 10:35", NOW)]


class FakeGitHub:
    queries: ClassVar[list[str]] = []

    async def search_pull_requests(self, query: str, limit: int = 100) -> list[PullRequestSummary]:
        self.queries.append(query)
        return [
            PullRequestSummary(
                owner="goshippo", repo="webhooks", number=402, title="CET-9 dedupe retries",
                author="ana", url="https://github.com/goshippo/webhooks/pull/402", draft=False,
                updated_at=NOW, state="open",
            )
        ]  # fmt: skip


class FakeNewRelic:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.connected_ = True

    async def connected(self, system: str) -> bool:
        return self.connected_

    async def read(
        self,
        system: str,
        tool: str,
        arguments: Mapping[str, object],
        *,
        aliases: Mapping[str, Sequence[str]] | None = None,
    ) -> object:
        if not self.connected_:
            raise McpSourceUnavailable("New Relic isn't connected", not_connected=True)
        self.calls.append(tool)
        answers: dict[str, object] = {
            "get_entity": {
                "entities": [
                    {"name": "label-service", "entityType": "APPLICATION", "accountId": 1234567}
                ]
            },
            "execute_nrql_query": {
                "results": [
                    {
                        "beginTimeSeconds": 1797840000,
                        "endTimeSeconds": 1797841800,
                        "Error rate": 0.2,
                    },
                    {
                        "beginTimeSeconds": 1797841800,
                        "endTimeSeconds": 1797843600,
                        "Error rate": 3.1,
                    },
                ]
            },
            "list_entity_error_groups": {"errorGroups": [{"name": "TimeoutError", "count": 1284}]},
            "search_errors": {
                "results": [{"error.message": "rating timed out", "error.stack": "at purchase()"}]
            },
            "list_change_events": {
                "events": [
                    {
                        "timestamp": 1797842100000,
                        "description": "#402 Simplify purchase",
                        "commit": "a1c9e07",
                    }
                ]
            },
            "search_incident": {
                "incidents": [
                    {"title": "p95 above 4 s", "priority": "CRITICAL", "entityGuids": [GUID]}
                ]
            },
        }
        if tool == "list_change_events" and arguments.get("guid") == "broken":
            raise McpToolError("boom")
        return answers[tool]


def reader_with(nr: FakeNewRelic) -> FacadeSourceReader:
    facades = FacadeRegistry()
    facades.register(JIRA, FakeJira())
    facades.register(GITHUB, FakeGitHub())
    facades.register(MCP_READER, nr)
    return FacadeSourceReader(facades, "goshippo, shippo-labs")


async def test_reader_jira_ticket_comments_and_prs() -> None:
    read = await reader_with(FakeNewRelic()).read(parse_source("CET-9"))
    assert (read.title, read.severity) == ("Webhooks sent twice", "SEV2")
    assert [d.kind for d in read.signals] == ["ticket", "comments", "pull_requests"]
    assert read.signals[0].body_md.startswith("Bug · In Progress · High priority")
    assert FakeGitHub.queries[-1] == 'is:pr "CET-9" org:goshippo org:shippo-labs'
    with pytest.raises(SourceUnavailable, match="no issue"):
        await reader_with(FakeNewRelic()).read(parse_source("CET-10"))


async def test_reader_new_relic_entity_and_issue() -> None:
    nr = FakeNewRelic()
    read = await reader_with(nr).read(
        parse_source(f"https://one.newrelic.com/redirect/entity/{GUID}")
    )
    kinds = {d.kind: d for d in read.signals}
    assert set(kinds) == {"entity", "error_rate", "errors", "deployments"}
    assert kinds["error_rate"].data is not None
    assert kinds["error_rate"].data["points"] == [[1797840000, 0.2], [1797841800, 3.1]]
    assert kinds["error_rate"].body_md == "0.20% → 3.10% (min → max)"
    assert kinds["errors"].title == "TimeoutError · 1284"
    assert "at purchase()" in kinds["errors"].body_md
    assert kinds["deployments"].title == "1 deployment, last 24 h"
    assert read.title == "label-service"
    assert "create" not in " ".join(nr.calls)

    issue = await reader_with(FakeNewRelic()).read(
        parse_source(
            "https://one.newrelic.com/alerts-ai/issues/7f3c2a10-1b2c-4d5e-8f90-1234567890ab"
        )
    )
    assert (issue.title, issue.severity) == ("p95 above 4 s", "SEV2")
    assert issue.signals[0].kind == "issue"
    preview = await reader_with(FakeNewRelic()).preview(
        parse_source(
            "https://one.newrelic.com/alerts-ai/issues/7f3c2a10-1b2c-4d5e-8f90-1234567890ab"
        )
    )
    assert (preview.title, preview.signals) == ("p95 above 4 s", [])

    off = FakeNewRelic()
    off.connected_ = False
    with pytest.raises(SourceUnavailable) as error:
        await reader_with(off).read(
            parse_source(f"https://one.newrelic.com/redirect/entity/{GUID}")
        )
    assert error.value.not_connected


async def test_reader_incident_io_and_slack_wait_for_s6_2b() -> None:
    nr = FakeNewRelic()
    with pytest.raises(SourceUnavailable, match=r"arrives in S6\.2b"):
        await reader_with(nr).read(parse_source("https://app.incident.io/shippo/incidents/221"))
    nr.connected_ = False
    with pytest.raises(SourceUnavailable, match="connect it in Settings"):
        await reader_with(nr).read(
            parse_source("https://shippo.slack.com/archives/C04ABCDEF/p1734789012345678")
        )
