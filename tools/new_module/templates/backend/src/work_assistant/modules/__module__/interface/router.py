"""HTTP adapter. Translates requests to use cases; no business rules here."""

from datetime import datetime

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, Field

from work_assistant.modules.{{module}}.application.use_cases import (
    Create{{Entity}},
    Create{{Entity}}Handler,
    Get{{Entity}}Handler,
    List{{Module}}Handler,
    {{Entity}}View,
)


class Create{{Entity}}Request(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class {{Entity}}Response(BaseModel):
    id: str
    title: str
    created_at: datetime
    version: int

    @staticmethod
    def of(view: {{Entity}}View) -> "{{Entity}}Response":
        return {{Entity}}Response(**view.__dict__)


def build_router(
    create: Create{{Entity}}Handler, get: Get{{Entity}}Handler, list_all: List{{Module}}Handler
) -> APIRouter:
    router = APIRouter()

    @router.post(
        "",
        status_code=status.HTTP_201_CREATED,
        response_model={{Entity}}Response,
        operation_id="create{{Entity}}",
    )
    async def create_item(body: Create{{Entity}}Request) -> {{Entity}}Response:
        return {{Entity}}Response.of(await create(Create{{Entity}}(title=body.title)))

    @router.get("", response_model=list[{{Entity}}Response], operation_id="list{{Module}}")
    async def list_items(
        limit: int = Query(default=100, ge=1, le=200),
    ) -> list[{{Entity}}Response]:
        return [{{Entity}}Response.of(v) for v in await list_all(limit)]

    @router.get("/{item_id}", response_model={{Entity}}Response, operation_id="get{{Entity}}")
    async def get_item(item_id: str) -> {{Entity}}Response:
        return {{Entity}}Response.of(await get(item_id))

    return router
