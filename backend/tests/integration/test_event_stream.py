"""Event stream for the UI, read from the outbox (real Postgres)."""

import asyncio
import contextlib
import json
import socket
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import uvicorn
from pydantic import SecretStr
from sqlalchemy import text

from tests.conftest import TEST_TOKEN
from tests.support.events import Note, NoteArchived, NoteId, NoteWritten
from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings
from work_assistant.shared_kernel.application.event_feed import Reset, StreamEvent, StreamItem
from work_assistant.shared_kernel.infrastructure.commit_signal import CommitSignal
from work_assistant.shared_kernel.infrastructure.db import Database
from work_assistant.shared_kernel.infrastructure.event_registry import EventRegistry
from work_assistant.shared_kernel.infrastructure.event_stream import EventStream, prune_outbox
from work_assistant.shared_kernel.infrastructure.outbox import append_to_outbox
from work_assistant.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork

NOW = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)


@pytest.fixture
def registry() -> EventRegistry:
    r = EventRegistry()
    r.register(NoteWritten, NoteArchived)
    return r


async def write_note(
    db: Database, registry: EventRegistry, signal: CommitSignal, text_: str
) -> None:
    note = Note(NoteId.new())
    note.write(text_, NOW)
    async with SqlAlchemyUnitOfWork(db, registry, on_committed=signal.fire) as uow:
        uow.track(note)
        await uow.commit()


async def take(items: AsyncIterator[StreamItem], n: int, wait: float = 5) -> list[StreamItem]:
    got: list[StreamItem] = []

    async def collect() -> None:
        async for item in items:
            got.append(item)
            if len(got) == n:
                return

    await asyncio.wait_for(collect(), wait)
    return got


def texts(items: list[StreamItem]) -> list[str]:
    return [i.payload["text"] for i in items if isinstance(i, StreamEvent)]


async def test_reconnect_replays_everything_after_the_last_id(
    db: Database, registry: EventRegistry
) -> None:
    signal = CommitSignal()
    for t in ["a", "b", "c"]:
        await write_note(db, registry, signal, t)
    stream = EventStream(db, signal)
    first = (await stream.events_after(0))[0]

    replayed = await take(stream.subscribe(first.position), 2)

    assert texts(replayed) == ["b", "c"]


async def test_new_connection_only_gets_new_events_and_wakes_on_commit(
    db: Database, registry: EventRegistry
) -> None:
    signal = CommitSignal()
    await write_note(db, registry, signal, "old")
    stream = EventStream(db, signal, poll_interval=30)  # only the commit signal can wake it
    subscription = stream.subscribe(None)
    pending = asyncio.ensure_future(take(subscription, 1, wait=3))
    await asyncio.sleep(0.2)

    await write_note(db, registry, signal, "new")

    assert texts(await pending) == ["new"]


async def test_a_lower_position_committed_later_is_not_skipped(
    db: Database, registry: EventRegistry
) -> None:
    """Transaction A inserts first (lower position) but commits after B."""
    signal = CommitSignal()
    stream = EventStream(db, signal)
    slow = Note(NoteId.new())
    slow.write("A (slow)", NOW)

    async with SqlAlchemyUnitOfWork(db, registry) as uow_a:
        uow_a.track(slow)
        # Insert A's outbox row without committing: it gets the lower position.
        await append_to_outbox(uow_a.session, registry, list(slow.pending_events))
        await write_note(db, registry, signal, "B (fast)")  # commits first

        assert await stream.events_after(0) == []  # B is held back while A is in flight

        await uow_a.session.commit()

    assert texts(list(await stream.events_after(0))) == ["A (slow)", "B (fast)"]


async def test_pruning_deletes_old_delivered_events_and_resets_late_clients(
    db: Database, registry: EventRegistry
) -> None:
    signal = CommitSignal()
    for t in ["a", "b", "c"]:
        await write_note(db, registry, signal, t)
    async with db.engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE core.outbox SET dispatched_at = now(), "
                "created_at = now() - interval '8 days' WHERE position < 3"
            )
        )
    stream = EventStream(db, signal)

    deleted = await prune_outbox(db, older_than=timedelta(days=7))

    assert deleted == 2
    assert await stream.pruned_through() == 2
    late = await take(stream.subscribe(0), 2)
    assert isinstance(late[0], Reset)
    assert texts(late) == ["c"]


async def test_pruning_never_skips_over_a_pending_event(
    db: Database, registry: EventRegistry
) -> None:
    signal = CommitSignal()
    for t in ["a", "b", "c"]:
        await write_note(db, registry, signal, t)
    async with db.engine.begin() as conn:  # b is still waiting for dispatch
        await conn.execute(
            text(
                "UPDATE core.outbox SET created_at = now() - interval '8 days', "
                "dispatched_at = CASE WHEN position = 2 THEN NULL ELSE now() END"
            )
        )

    assert await prune_outbox(db, older_than=timedelta(days=7)) == 1  # only a


# ------------------------------------------------------------------ HTTP (real server)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
async def server(db: Database, migrated: str) -> AsyncIterator[str]:
    port = free_port()
    app = create_app(
        Settings(
            session_token=SecretStr(TEST_TOKEN),
            database_url=migrated,
            port=port,
            log_json=False,
            timezone="America/Sao_Paulo",
            _env_file=None,
        ),
        modules_package="tests.support.modules",
    )
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None))
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110  # uvicorn exposes no "started" event
        await asyncio.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    with contextlib.suppress(asyncio.CancelledError):
        await asyncio.wait_for(task, 10)


async def test_http_stream_delivers_events_as_sse(server: str) -> None:
    headers = {"Authorization": f"Bearer {TEST_TOKEN}"}
    async with (
        httpx.AsyncClient(base_url=server, timeout=10) as client,
        client.stream("GET", "/api/v1/events/stream", params={"token": TEST_TOKEN}) as response,
    ):
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        await client.post(
            "/api/v1/bookmarks",
            json={"title": "SSE", "url": "https://sse.dev"},
            headers=headers,
        )
        message: dict[str, object] = {}
        async for line in response.aiter_lines():
            if line.startswith("data: ") and line != "data: {}":
                message = json.loads(line.removeprefix("data: "))
                break

    assert message["type"] == "Bookmarks.BookmarkSaved"
    assert message["module"] == "bookmarks"
    assert message["data"]["title"] == "SSE"  # type: ignore[index]


async def test_stream_requires_the_token(server: str) -> None:
    async with httpx.AsyncClient(base_url=server, timeout=5) as client:
        response = await client.get("/api/v1/events/stream")

    assert response.status_code == 401


async def test_close_ends_open_subscriptions(db: Database) -> None:
    stream = EventStream(db, CommitSignal(), poll_interval=30)
    received: list[StreamItem] = []

    async def consume() -> None:
        async for item in stream.subscribe(None):
            received.append(item)

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.2)

    stream.close()

    await asyncio.wait_for(task, 2)  # ends promptly instead of waiting for the 30 s poll
    assert received == []


async def test_event_committed_right_after_connecting_is_delivered(
    db: Database, registry: EventRegistry
) -> None:
    """Regression: the start position is fixed before the response starts, not lazily."""
    from work_assistant.shared_kernel.interface.events import build_events_router  # noqa: PLC0415

    signal = CommitSignal()
    stream = EventStream(db, signal, poll_interval=0.05)
    router = build_events_router(lambda: stream)
    endpoint = next(r for r in router.routes if getattr(r, "path", "") == "/events/stream")

    class FakeRequest:
        async def is_disconnected(self) -> bool:
            return False

    response = await endpoint.endpoint(FakeRequest(), None, None)  # type: ignore[attr-defined]
    # The client is "connected" now; an event commits before the body is read.
    await write_note(db, registry, signal, "right after connect")

    chunks: list[str] = []

    async def read_until_delivered() -> None:
        async for chunk in response.body_iterator:
            chunks.append(str(chunk))
            if "right after connect" in chunks[-1]:
                return

    try:
        await asyncio.wait_for(read_until_delivered(), timeout=5)
    except TimeoutError:
        pytest.fail("the event committed right after connecting was never delivered")
    finally:
        stream.close()
