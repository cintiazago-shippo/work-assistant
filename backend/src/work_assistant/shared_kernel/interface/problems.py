"""Map domain errors to RFC 9457 problem+json responses (specs/05-api-conventions.md)."""

import re
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from work_assistant.shared_kernel.domain.errors import (
    ConcurrencyConflict,
    DomainError,
    InvalidValue,
    InvariantViolation,
    NotFound,
)

PROBLEM_JSON = "application/problem+json"


class Problem(BaseModel):
    """RFC 9457 error body returned by every endpoint (specs/05-api-conventions.md)."""

    type: str
    title: str
    status: int
    code: str
    detail: str | None = None


#: Documents ``Problem`` as the error response of every route (for the generated client).
PROBLEM_RESPONSES: dict[int | str, dict[str, Any]] = {
    "default": {
        "model": Problem,
        "description": "Error (RFC 9457 problem details)",
        "content": {PROBLEM_JSON: {"schema": {"$ref": "#/components/schemas/Problem"}}},
    }
}
_STATUS: dict[type[DomainError], int] = {
    NotFound: 404,
    InvariantViolation: 409,
    ConcurrencyConflict: 412,
    InvalidValue: 422,
}


def problem(status: int, code: str, title: str, detail: str | None = None) -> JSONResponse:
    slug = re.sub(r"_", "-", code.lower())
    body: dict[str, object] = {
        "type": f"https://work-assistant/errors/{slug}",
        "title": title,
        "status": status,
        "code": code,
    }
    if detail:
        body["detail"] = detail
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON)


def status_for(error: DomainError) -> int:
    for cls in type(error).__mro__:
        if cls in _STATUS:
            return _STATUS[cls]
    return 409


def install_problem_handlers(app: FastAPI) -> None:
    log = structlog.get_logger()

    @app.exception_handler(DomainError)
    async def _domain_error(_request: Request, exc: DomainError) -> JSONResponse:
        title = exc.code.replace("_", " ").capitalize()
        return problem(status_for(exc), exc.code, title, exc.message)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        details = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        return problem(422, "VALIDATION_ERROR", "Request is invalid", details)

    @app.exception_handler(Exception)
    async def _unexpected(_request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", error_type=type(exc).__name__)
        return problem(500, "INTERNAL_ERROR", "Unexpected error")
