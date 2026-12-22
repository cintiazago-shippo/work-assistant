"""S6.2b: incident.io and Slack signals — parsing their answers and the reader over a fake
MCP reader (INC-FR-02, 11; INC-NFR-02: only the read tools are called)."""

import json
from collections.abc import Mapping, Sequence
from typing import get_args

import pytest

from work_assistant.modules.incidents.application.ports import SourceUnavailable
from work_assistant.modules.incidents.domain.signals import (
    APP_KINDS,
    MY_KINDS,
    incident_io_severity,
)
from work_assistant.modules.incidents.domain.sources import parse_source
from work_assistant.modules.incidents.infrastructure.chat_sources import (
    AI_TITLE,
    incident_drafts,
    plain,
    slack_plain,
    slack_thread,
    timeline_draft,
    updates_draft,
)
from work_assistant.modules.incidents.infrastructure.source_reader import FacadeSourceReader
from work_assistant.modules.incidents.interface.router import SignalKind
from work_assistant.platform.integrations.api import MCP_READER, McpSourceUnavailable, McpToolError
from work_assistant.shared_kernel.application.facades import FacadeRegistry

INCIDENT_URL = "https://app.incident.io/shippo/incidents/221"
SLACK_URL = "https://shippo.slack.com/archives/C0CQ96HUQ76/p1797626665616719"

INCIDENT = {
    "incident": {
        "reference": "INC-221",
        "name": "Label purchase slow for UPS",
        "status": {"name": "Investigating", "category": "active"},
        "severity": {"name": "SEV 2", "rank": 2},
        "roles": [
            {"role": {"name": "Incident Lead"}, "assignee": {"name": "Ana Souza"}},
            {"role": {"name": "Comms"}},
        ],
        "summary": 'p95 above 4 s since 10:35, <user name="Ana Souza" user_id="01A" /> on it.',
        "slack_channel_url": "https://shippo.slack.com/archives/C09INC221",
        "reported_at": "2026-12-21T13:40:00Z",
        "permalink": INCIDENT_URL,
        "investigation": {
            "summary": "Likely the 10:30 deploy of label-service.",
            "findings": [{"title": "Errors start 4 minutes after #402"}, "Retries doubled"],
        },
    }
}
UPDATES = {
    "updates": [
        {
            "created_at": "2026-12-21T14:10:00Z",
            "updater": {"name": "Ana Souza"},
            "new_status": {"name": "Monitoring"},
            "message": {"text_markdown": "Rolled back #402."},
        },
        {"created_at": "2026-12-21T13:45:00Z", "message": "Looking into it."},
    ],
    "has_more": False,
}
TIMELINE = {
    "timeline_items": [
        {"occurred_at": "2026-12-21T13:40:00Z", "title": "Incident reported"},
        {"occurred_at": "2026-12-21T14:10:00Z", "title": "Rolled back", "description": "by Ana"},
    ]
}
SLACK = {
    "reader_note": 'Slack starts each line that someone typed with "> ".',
    "messages": (
        "Channel: #inc-labels (C0CQ96HUQ76)\n\n=== THREAD PARENT MESSAGE ===\n"
        "From: Cayk <cayk@example.com> (U08JB4ZNN1G)\nTime: 2026-12-18 17:44:25 -03\n"
        "Message TS: 1797626665.616719\n"
        "> <!channel> Labels are slow for <@U08MZSJP28K|Cintia>'s store\n"
        "> see <https://grafana/x|the board>\n\n=== REPLIES ===\n"
        "From: Ana (U02T6SXBQJ1)\nTime: 2026-12-18 17:50:02 -03\nMessage TS: 1797627002.1\n"
        "> rolling back #402\n"
    ),
    "pagination_info": "There are no more messages in this thread.\n",
}


def test_incident_io_severity_default_rule() -> None:
    assert [
        incident_io_severity(n)
        for n in ("SEV 0", "SEV1", "P2", "Sev 3", "SEV5", "Critical", "Major", "Minor", "Low")
    ] == ["SEV1", "SEV1", "SEV2", "SEV3", "SEV4", "SEV1", "SEV2", "SEV3", "SEV4"]
    assert incident_io_severity("Spicy") is None
    assert incident_io_severity(None) is None


def test_incident_and_ai_investigation() -> None:
    drafts = incident_drafts(INCIDENT, INCIDENT_URL)
    incident, ai = drafts
    assert incident.title == "INC-221 · Label purchase slow for UPS"
    assert incident.body_md.splitlines()[:5] == [
        "Status: Investigating",
        "Severity: SEV 2",
        "Reported: Dec 21 13:40 UTC",
        "Incident Lead: Ana Souza",
        "Channel: https://shippo.slack.com/archives/C09INC221",
    ]
    assert "Ana Souza on it." in incident.body_md  # mentions as plain names
    assert (ai.kind, ai.title) == ("ai_investigation", AI_TITLE)
    assert ai.body_md.splitlines() == [
        "Likely the 10:30 deploy of label-service.",
        "- Errors start 4 minutes after #402",
        "- Retries doubled",
    ]
    merged = incident_drafts({"name": "Dup", "merged_into": {"name": "INC-220"}}, INCIDENT_URL)
    assert merged[0].body_md == "Merged into INC-220"
    text = incident_drafts({"text": "INC-221 is about labels"}, INCIDENT_URL)
    assert text[0].body_md == "INC-221 is about labels"
    assert incident_drafts({"text": json.dumps(INCIDENT)}, INCIDENT_URL)[0].title.startswith("INC")


def test_updates_and_timeline() -> None:
    updates = updates_draft(UPDATES, INCIDENT_URL)
    assert updates is not None
    assert updates.title == "2 status updates"
    assert updates.body_md.split("\n\n")[0] == (
        "Dec 21 14:10 UTC · Ana Souza · status → Monitoring\nRolled back #402."
    )
    timeline = timeline_draft(TIMELINE, INCIDENT_URL)
    assert timeline is not None
    assert timeline.title == "Timeline · 2 items"
    assert timeline.body_md == (
        "Dec 21 13:40 UTC · Incident reported\nDec 21 14:10 UTC · Rolled back\nby Ana"
    )
    assert updates_draft({"updates": []}, INCIDENT_URL) is None


def test_slack_thread_text_answer() -> None:
    draft, first = slack_thread(SLACK, SLACK_URL)
    assert draft is not None
    assert draft.title == "Slack thread in #inc-labels · 1 reply"
    assert first == "@channel Labels are slow for @Cintia's store"
    assert draft.body_md == (
        "Cayk · 2026-12-18 17:44:25 -03\n@channel Labels are slow for @Cintia's store\n"
        "see the board (https://grafana/x)\n\n"
        "Ana · 2026-12-18 17:50:02 -03\nrolling back #402"
    )
    assert "cayk@example.com" not in draft.body_md
    alone, _ = slack_thread({"messages": "Channel: #x (C1)\nFrom: Cayk (U1)\n> hi\n"}, SLACK_URL)
    assert alone is not None
    assert alone.title == "Slack thread in #x · 0 replies"
    listed, first = slack_thread(
        {"messages": [{"user_name": "Ana", "ts": "1797627002.1", "text": "hi"}]}, SLACK_URL
    )
    assert listed is not None
    assert (listed.title, first) == ("Slack thread in Slack · 0 replies", "hi")
    raw, _ = slack_thread({"text": "something unexpected"}, SLACK_URL)
    assert raw is not None
    assert raw.body_md == "something unexpected"
    assert slack_thread({}, SLACK_URL) == (None, None)


def test_markup() -> None:
    assert plain('<alert name="High error rate" alert_id="1" /> fired') == "High error rate fired"
    assert slack_plain("<#C1|general> <https://x>") == "#general https://x"


class FakeReader:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, object]]] = []
        self.answers: dict[str, object] = {
            "incident_show": INCIDENT,
            "incident_update_list": UPDATES,
            "incident_timeline_list": TIMELINE,
            "slack_read_thread": SLACK,
        }
        self.unavailable: McpSourceUnavailable | None = None

    async def connected(self, system: str) -> bool:
        return self.unavailable is None

    async def read(
        self,
        system: str,
        tool: str,
        arguments: Mapping[str, object],
        *,
        aliases: Mapping[str, Sequence[str]] | None = None,
    ) -> object:
        if self.unavailable:
            raise self.unavailable
        self.calls.append((system, tool, dict(arguments)))
        answer = self.answers[tool]
        if isinstance(answer, Exception):
            raise answer
        return answer


def reader(fake: FakeReader) -> FacadeSourceReader:
    facades = FacadeRegistry()
    facades.register(MCP_READER, fake)
    return FacadeSourceReader(facades, "goshippo")


async def test_reader_incident_io() -> None:
    fake = FakeReader()
    read = await reader(fake).read(parse_source(INCIDENT_URL))
    assert (read.title, read.severity) == ("Label purchase slow for UPS", "SEV2")
    assert [d.kind for d in read.signals] == ["incident", "ai_investigation", "updates", "timeline"]
    assert fake.calls == [
        ("incidentio", "incident_show", {"id": "221", "include": ["investigation"]}),
        ("incidentio", "incident_update_list", {"incident_id": "221", "page_size": 50}),
        ("incidentio", "incident_timeline_list", {"incident_id": "221", "page_size": 50}),
    ]
    preview = await reader(FakeReader()).preview(parse_source(INCIDENT_URL))
    assert (preview.title, preview.severity, preview.signals) == (
        "Label purchase slow for UPS", "SEV2", [],
    )  # fmt: skip

    fake.answers["incident_timeline_list"] = McpToolError("boom")
    partial = await reader(fake).read(parse_source(INCIDENT_URL))
    assert [d.kind for d in partial.signals] == ["incident", "ai_investigation", "updates"]

    fake.answers["incident_show"] = McpToolError("not found")
    with pytest.raises(SourceUnavailable, match="couldn't find incident 221"):
        await reader(fake).read(parse_source(INCIDENT_URL))
    fake.unavailable = McpSourceUnavailable("incident.io isn't connected", not_connected=True)
    with pytest.raises(SourceUnavailable) as error:
        await reader(fake).read(parse_source(INCIDENT_URL))
    assert error.value.not_connected


async def test_reader_slack() -> None:
    fake = FakeReader()
    read = await reader(fake).read(parse_source(SLACK_URL))
    assert read.title == "@channel Labels are slow for @Cintia's store"
    assert [d.kind for d in read.signals] == ["slack_thread"]
    assert fake.calls == [
        (
            "slack",
            "slack_read_thread",
            {"channel_id": "C0CQ96HUQ76", "message_ts": "1797626665.616719", "limit": 200},
        )
    ]
    fake.answers["slack_read_thread"] = McpToolError("channel_not_found")
    with pytest.raises(SourceUnavailable, match="couldn't read the thread"):
        await reader(fake).read(parse_source(SLACK_URL))


def test_the_api_knows_every_kind() -> None:
    assert set(get_args(SignalKind)) == set(APP_KINDS) | set(MY_KINDS)
