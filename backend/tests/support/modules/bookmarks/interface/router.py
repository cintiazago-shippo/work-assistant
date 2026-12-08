"""HTTP adapter. Translates requests to use cases; no business rules here."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Header, status
from pydantic import BaseModel, Field

from tests.support.modules.bookmarks.application.use_cases import (
    BookmarkView,
    GetBookmarkHandler,
    RenameBookmark,
    RenameBookmarkHandler,
    SaveBookmark,
    SaveBookmarkHandler,
)


class SaveBookmarkRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    url: str


class RenameBookmarkRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class BookmarkResponse(BaseModel):
    id: str
    title: str
    url: str
    created_at: datetime
    version: int

    @staticmethod
    def of(view: BookmarkView) -> "BookmarkResponse":
        return BookmarkResponse(**view.__dict__)


def build_router(
    save: SaveBookmarkHandler, rename: RenameBookmarkHandler, get: GetBookmarkHandler
) -> APIRouter:
    router = APIRouter()

    @router.post(
        "",
        status_code=status.HTTP_201_CREATED,
        response_model=BookmarkResponse,
        operation_id="saveBookmark",
    )
    async def save_bookmark(body: SaveBookmarkRequest) -> BookmarkResponse:
        return BookmarkResponse.of(await save(SaveBookmark(title=body.title, url=body.url)))

    @router.get("/{bookmark_id}", response_model=BookmarkResponse, operation_id="getBookmark")
    async def get_bookmark(bookmark_id: str) -> BookmarkResponse:
        return BookmarkResponse.of(await get(bookmark_id))

    @router.patch("/{bookmark_id}", response_model=BookmarkResponse, operation_id="renameBookmark")
    async def rename_bookmark(
        bookmark_id: str,
        body: RenameBookmarkRequest,
        if_match: Annotated[int | None, Header()] = None,
    ) -> BookmarkResponse:
        view = await rename(
            RenameBookmark(bookmark_id=bookmark_id, title=body.title, expected_version=if_match)
        )
        return BookmarkResponse.of(view)

    return router
