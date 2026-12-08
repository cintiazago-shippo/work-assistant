"""``GET /api/v1/events/stream``: server-sent events for the UI (specs/05 §SSE envelope).

- Domain events are unnamed SSE messages (``EventSource.onmessage``) with ``id:`` = outbox
  position and ``data:`` = JSON envelope ``{id, type, occurred_at, module, aggregate_id, data}``.
- ``event: reset`` means "you missed events that no longer exist: reload your data".
- ``: ping`` comments keep idle connections alive.

The browser sends ``Last-Event-ID`` automatically when it reconnects. On a fresh connection
a client can pass ``?last_event_id=`` instead. ``?token=`` is accepted here because
``EventSource`` cannot set headers.
"""

import json
from collections.abc import AsyncIterator, Callable
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from work_assistant.shared_kernel.application.event_feed import (
    EventFeed,
    Heartbeat,
    Reset,
    StreamEvent,
    StreamItem,
)
from work_assistant.shared_kernel.interface.problems import problem

RECONNECT_MS = 3000


def format_sse(item: StreamItem) -> str:
    match item:
        case StreamEvent():
            data = json.dumps(item.envelope(), separators=(",", ":"))
            return f"id: {item.position}\ndata: {data}\n\n"
        case Reset():
            return f"id: {item.position}\nevent: reset\ndata: {{}}\n\n"
        case Heartbeat():
            return ": ping\n\n"


def build_events_router(stream: Callable[[], EventFeed | None]) -> APIRouter:
    router = APIRouter(tags=["system"])

    @router.get(
        "/events/stream",
        operation_id="streamEvents",
        response_class=StreamingResponse,
        response_model=None,
        responses={200: {"content": {"text/event-stream": {}}}},
    )
    async def stream_events(
        request: Request,
        last_event_id_header: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
        last_event_id: Annotated[int | None, Query(ge=0)] = None,
    ) -> StreamingResponse | JSONResponse:
        event_stream = stream()
        if event_stream is None:
            return problem(503, "EVENTS_UNAVAILABLE", "The event stream needs a database")

        start = last_event_id
        if last_event_id_header and last_event_id_header.isdigit():
            start = int(last_event_id_header)  # a reconnect wins over the initial query
        if start is None:
            # Fix the starting point now, before the client sees the response: an event
            # committed after the client is connected must be delivered, not skipped.
            start = await event_stream.latest_position()

        async def body() -> AsyncIterator[str]:
            yield f"retry: {RECONNECT_MS}\n\n"
            async for item in event_stream.subscribe(start):
                if await request.is_disconnected():
                    break
                yield format_sse(item)

        return StreamingResponse(
            body(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return router
