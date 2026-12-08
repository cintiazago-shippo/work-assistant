"""Health endpoint used by the Electron main process to know the backend is ready."""

from importlib.metadata import version
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from work_assistant.shared_kernel.infrastructure.db import Database

router = APIRouter(tags=["system"])

DatabaseStatus = Literal["ok", "unavailable", "not_configured"]


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    database: DatabaseStatus


@router.get("/health", response_model=HealthResponse, operation_id="getHealth")
async def get_health(request: Request) -> HealthResponse:
    db: Database | None = getattr(request.app.state, "db", None)
    database: DatabaseStatus = "not_configured"
    if db is not None:
        database = "ok" if await db.ping() else "unavailable"
    return HealthResponse(
        status="degraded" if database == "unavailable" else "ok",
        version=version("work-assistant"),
        database=database,
    )
