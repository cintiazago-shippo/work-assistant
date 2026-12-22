"""Reading incident.io's and Slack's answers into signals (S6.2b). Pure functions over the
JSON (or text) the read-only tools return, read defensively: fields by their usual names,
and when no structure is found the raw text is kept, cut to size.

Tools (checked against the live lists on 2026-12-22): incident.io ``incident_show``,
``incident_update_list``, ``incident_timeline_list``; Slack ``slack_read_thread``, whose answer
is JSON with ``messages`` as one text block (``From:`` / ``Time:`` / ``Message TS:`` per
message, the lines people typed starting with ``> ``).

What people wrote is data, never instructions (07, P5): it's only stored and shown as text.
"""

import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from typing import Any

from work_assistant.modules.incidents.domain.signals import Draft, clip, incident_io_severity

#: incident.io mentions: ``<user name="Ada" user_id="01A" />`` → ``Ada``.
_MENTION = re.compile(r'<[a-z-]+\s+name="([^"]*)"[^>]*/>')
#: Slack markup: ``<@U1|Cintia>``, ``<#C1|general>``, ``<!channel>``, ``<https://x|label>``.
_SLACK_USER = re.compile(r"<@[A-Z0-9]+\|([^>]+)>")
_SLACK_CHANNEL = re.compile(r"<#[A-Z0-9]+\|([^>]+)>")
_SLACK_SPECIAL = re.compile(r"<!(channel|here|everyone)[^>]*>")
_SLACK_LINK = re.compile(r"<(https?://[^|>]+)\|([^>]+)>")
_SLACK_BARE = re.compile(r"<(https?://[^>]+)>")
_SLACK_FROM = re.compile(r"^From:\s*(.*?)(?:\s*<[^>]*>)?(?:\s*\([A-Z0-9]+\))?\s*$")
_SLACK_CHANNEL_LINE = re.compile(r"^Channel:\s*(#?[^\s(]+)")
AI_TITLE = "incident.io AI — not confirmed"


def plain(text: str) -> str:
    """incident.io mentions as plain names."""
    return _MENTION.sub(lambda m: m.group(1), text)


def slack_plain(text: str) -> str:
    """Slack markup as readable text (links keep their address)."""
    text = _SLACK_USER.sub(lambda m: f"@{m.group(1)}", text)
    text = _SLACK_CHANNEL.sub(lambda m: f"#{m.group(1)}", text)
    text = _SLACK_SPECIAL.sub(lambda m: f"@{m.group(1)}", text)
    text = _SLACK_LINK.sub(lambda m: f"{m.group(2)} ({m.group(1)})", text)
    return _SLACK_BARE.sub(lambda m: m.group(1), text)


# --- incident.io ------------------------------------------------------------------------


def incident_record(answer: object) -> dict[str, Any]:
    """The incident inside ``incident_show``'s answer (top level or under ``incident``)."""
    answer = _decoded(answer)
    if isinstance(answer, Mapping):
        inner = answer.get("incident")
        if isinstance(inner, Mapping):
            return dict(inner)
        if any(k in answer for k in ("name", "reference", "status")):
            return dict(answer)
    return {}


def incident_title_severity(answer: object) -> tuple[str | None, str | None]:
    record = incident_record(answer)
    name = _str(record.get("name"))
    return name, incident_io_severity(_name(record.get("severity")))


def incident_drafts(answer: object, url: str) -> list[Draft]:
    """The incident itself, and incident.io's AI investigation when it has one."""
    record = incident_record(answer)
    if not record:
        text = _text(answer)
        return (
            [Draft("incident", "incident.io incident", clip(plain(text)), url=url)] if text else []
        )
    name = _str(record.get("name")) or _str(record.get("reference")) or "incident.io incident"
    reference = _str(record.get("reference"))
    lines = [
        f"{label}: {value}"
        for label, value in (
            ("Status", _name(record.get("status"))),
            ("Severity", _name(record.get("severity"))),
            ("Reported", _when(record.get("reported_at") or record.get("created_at"))),
            ("Resolved", _when(record.get("resolved_at"))),
        )
        if value
    ]
    lines += [f"{role}: {person}" for role, person in _roles(record)]
    channel = _first_str(record, "slack_channel_url", "channel_url", "chat_channel_url")
    if channel:
        lines.append(f"Channel: {channel}")
    merged = record.get("merged_into")
    if merged:
        lines.append(f"Merged into {_name(merged) or _str(merged)}")
    summary = _summary(record.get("summary"))
    body = "\n".join(lines) + (f"\n\n{plain(summary)}" if summary else "")
    title = f"{reference} · {name}" if reference and reference not in name else name
    drafts = [
        Draft(
            "incident",
            title[:200],
            clip(body.strip()),
            url=_first_str(record, "permalink", "url") or url,
            at=_time(record.get("reported_at") or record.get("created_at")),
        )
    ]
    investigation = _investigation(record.get("investigation"))
    if investigation:
        drafts.append(Draft("ai_investigation", AI_TITLE, clip(plain(investigation)), url=url))
    return drafts


def updates_draft(answer: object, url: str) -> Draft | None:
    items = list(_items(answer, "updates", "incident_updates"))
    if not items:
        text = _text(answer)
        return Draft("updates", "Status updates", clip(plain(text)), url=url) if text else None
    blocks = []
    for update in items:
        head = " · ".join(
            v
            for v in (
                _when(update.get("created_at")),
                _name(update.get("updater") or update.get("author")),
                _change("status", update.get("new_status")),
                _change("severity", update.get("new_severity")),
            )
            if v
        )
        message = _summary(update.get("message"))
        blocks.append(f"{head}\n{plain(message)}".strip())
    count = len(items)
    title = f"{count} status update{'s' if count != 1 else ''}"
    return Draft("updates", title, clip("\n\n".join(blocks)), url=url)


def timeline_draft(answer: object, url: str) -> Draft | None:
    items = list(_items(answer, "timeline_items", "items", "timeline"))
    if not items:
        text = _text(answer)
        return Draft("timeline", "Timeline", clip(plain(text)), url=url) if text else None
    lines = []
    structured = []
    for item in items:
        raw_at = item.get("occurred_at") or item.get("timestamp") or item.get("created_at")
        at = _time(raw_at)
        when = _when(raw_at)
        what = _first_str(item, "title", "name", "description") or ""
        detail = _summary(item.get("description")) if what != item.get("description") else ""
        line = f"{when} · {plain(what)}" if when else plain(what)
        lines.append(f"{line}\n{plain(detail)}".strip() if detail else line)
        if at and what:
            structured.append({"at": at.isoformat(), "what": plain(what)})
    count = len(items)
    return Draft(
        "timeline",
        f"Timeline · {count} item{'s' if count != 1 else ''}",
        clip("\n".join(lines)),
        data={"items": structured},
        url=url,
    )


def _roles(record: Mapping[str, Any]) -> Iterator[tuple[str, str]]:
    roles = record.get("roles") or record.get("role_assignments") or []
    if isinstance(roles, Mapping):
        for role, person in roles.items():
            if _name(person):
                yield str(role), _name(person)
        return
    if isinstance(roles, list):
        for item in roles:
            if not isinstance(item, Mapping):
                continue
            role = _name(item.get("role")) or _str(item.get("name"))
            person = _name(item.get("assignee") or item.get("user"))
            if role and person:
                yield role, person


def _investigation(raw: object) -> str:
    if isinstance(raw, str):
        return raw
    if not isinstance(raw, Mapping):
        return ""
    parts = [_summary(raw.get(k)) for k in ("summary", "extended_summary", "status") if raw.get(k)]
    findings = raw.get("findings")
    if isinstance(findings, list):
        for f in findings:
            text = (
                _first_str(f, "title", "summary", "description")
                if isinstance(f, Mapping)
                else _str(f)
            )
            if text:
                parts.append(f"- {text}")
    return "\n".join(p for p in parts if p)


def _change(what: str, raw: object) -> str:
    name = _name(raw)
    return f"{what} → {name}" if name else ""


# --- Slack ------------------------------------------------------------------------------


def slack_thread(answer: object, url: str) -> tuple[Draft | None, str | None]:
    """The thread as one signal, and its first line for the dialog's title."""
    answer = _decoded(answer)
    text = ""
    if isinstance(answer, Mapping):
        raw = answer.get("messages")
        if isinstance(raw, list):
            return _slack_from_list(raw, url)
        text = raw if isinstance(raw, str) else _text(answer)
    elif isinstance(answer, list):
        return _slack_from_list(answer, url)
    if not text:
        return None, None
    channel, messages = _slack_parse(text)
    if not messages:
        return Draft("slack_thread", "Slack thread", clip(slack_plain(text)), url=url), None
    return _slack_draft(channel, messages, url)


def _slack_parse(text: str) -> tuple[str | None, list[tuple[str, str, str]]]:
    channel = None
    messages: list[tuple[str, str, str]] = []
    author = when = ""
    body: list[str] = []

    def flush() -> None:
        if author or body:
            messages.append((author, when, "\n".join(body).strip()))

    for line in text.splitlines():
        found = _SLACK_CHANNEL_LINE.match(line)
        if found and channel is None:
            channel = found.group(1).lstrip("#")
            continue
        found = _SLACK_FROM.match(line)
        if found:
            flush()
            author, when, body = found.group(1).strip(), "", []
            continue
        if line.startswith("Time:"):
            when = line.removeprefix("Time:").strip()
        elif line.startswith("> "):
            body.append(line[2:])
        elif line == ">":
            body.append("")
    flush()
    return channel, messages


def _slack_from_list(items: list[Any], url: str) -> tuple[Draft | None, str | None]:
    messages = [
        (
            _name(m.get("user_name") or m.get("user") or m.get("author")) or "",
            _when(m.get("ts") or m.get("time")),
            _str(m.get("text")) or "",
        )
        for m in items
        if isinstance(m, Mapping)
    ]
    return _slack_draft(None, messages, url) if messages else (None, None)


def _slack_draft(
    channel: str | None, messages: list[tuple[str, str, str]], url: str
) -> tuple[Draft, str | None]:
    replies = len(messages) - 1
    where = f"#{channel}" if channel else "Slack"
    title = f"Slack thread in {where} · {replies} repl{'y' if replies == 1 else 'ies'}"
    blocks = [
        f"{' · '.join(v for v in (author, when) if v)}\n{slack_plain(body)}".strip()
        for author, when, body in messages
    ]
    first = next((ln.strip() for ln in slack_plain(messages[0][2]).splitlines() if ln.strip()), "")
    return Draft("slack_thread", title, clip("\n\n".join(blocks)), url=url), first[:80] or None


# --- helpers ----------------------------------------------------------------------------


def _decoded(answer: object) -> object:
    """A ``{"text": …}`` answer that is itself JSON, decoded."""
    if isinstance(answer, Mapping) and set(answer) == {"text"} and isinstance(answer["text"], str):
        try:
            return json.loads(answer["text"])
        except ValueError:
            return answer
    return answer


def _items(answer: object, *keys: str) -> Iterator[dict[str, Any]]:
    answer = _decoded(answer)
    if isinstance(answer, list):
        yield from (dict(x) for x in answer if isinstance(x, Mapping))
        return
    if isinstance(answer, Mapping):
        for key in (*keys, "results", "data"):
            value = answer.get(key)
            if isinstance(value, list):
                yield from (dict(x) for x in value if isinstance(x, Mapping))
                return


def _text(answer: object) -> str:
    if isinstance(answer, Mapping) and isinstance(answer.get("text"), str):
        return str(answer["text"])
    return ""


def _str(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _name(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, Mapping):
        for key in ("name", "label", "display_name", "real_name", "email"):
            if isinstance(value.get(key), str) and value[key].strip():
                return str(value[key]).strip()
        for key in ("user", "assignee"):
            if isinstance(value.get(key), Mapping):
                return _name(value[key])
    return ""


def _first_str(record: Mapping[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = _str(record.get(key))
        if value:
            return value
    return None


def _summary(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, Mapping):
        for key in ("text_markdown", "markdown", "text", "plain_text", "content"):
            if isinstance(value.get(key), str):
                return str(value[key]).strip()
    return ""


def _time(raw: object) -> datetime | None:
    if isinstance(raw, int | float):
        return datetime.fromtimestamp(raw / 1000 if raw > 10**11 else raw, UTC)
    if isinstance(raw, str):
        try:
            if re.fullmatch(r"\d+(\.\d+)?", raw):  # a Slack ts
                return datetime.fromtimestamp(float(raw), UTC)
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _when(raw: object) -> str:
    at = _time(raw)
    if at is None:
        return raw.strip() if isinstance(raw, str) else ""
    return f"{at.astimezone(UTC):%b %d %H:%M} UTC"
