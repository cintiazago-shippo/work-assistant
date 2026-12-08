"""HTTP adapter of the activity log: ``GET /api/v1/activity``."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from work_assistant.platform.activity.application.use_cases import (
    ActivityView,
    ListActivity,
    ListActivityHandler,
)
from work_assistant.shared_kernel.application.pagination import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    PageRequest,
)


class WorkItemRefResponse(BaseModel):
    module: str
    type: str
    id: str


class ActivityEntryResponse(BaseModel):
    id: str
    kind: str
    item: WorkItemRefResponse
    summary: str
    metadata: dict[str, str | int | float | bool | None]
    occurred_at: datetime
    recorded_at: datetime

    @staticmethod
    def of(view: ActivityView) -> "ActivityEntryResponse":
        item = view.item
        return ActivityEntryResponse(
            id=view.id,
            kind=view.kind,
            item=WorkItemRefResponse(module=item.module, type=item.type, id=item.id),
            summary=view.summary,
            metadata=dict(view.metadata),
            occurred_at=view.occurred_at,
            recorded_at=view.recorded_at,
        )


class ActivityPage(BaseModel):
    items: list[ActivityEntryResponse]
    next_cursor: str | None


def _utc(value: datetime | None) -> datetime | None:
    """Times without an offset are read as UTC (specs/05: timestamps are UTC)."""
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=UTC)


def build_router(list_activity: ListActivityHandler) -> APIRouter:
    router = APIRouter()

    @router.get("", response_model=ActivityPage, operation_id="listActivity")
    async def list_entries(
        from_: Annotated[datetime | None, Query(alias="from", description="Inclusive")] = None,
        to: Annotated[datetime | None, Query(description="Exclusive")] = None,
        kind: Annotated[list[str] | None, Query(description="e.g. todos.todo_completed")] = None,
        limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
        cursor: str | None = None,
    ) -> ActivityPage:
        page = await list_activity(
            ListActivity(
                start=_utc(from_),
                end=_utc(to),
                kinds=kind or (),
                page=PageRequest(limit=limit, cursor=cursor),
            )
        )
        return ActivityPage(
            items=[ActivityEntryResponse.of(v) for v in page.items], next_cursor=page.next_cursor
        )

    return router
