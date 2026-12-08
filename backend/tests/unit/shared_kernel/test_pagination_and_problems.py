import httpx
import pytest
from fastapi import FastAPI
from hypothesis import given
from hypothesis import strategies as st

from work_assistant.shared_kernel.application.pagination import (
    PageRequest,
    decode_cursor,
    encode_cursor,
)
from work_assistant.shared_kernel.domain.errors import (
    ConcurrencyConflict,
    DomainError,
    InvalidValue,
    InvariantViolation,
    NotFound,
)
from work_assistant.shared_kernel.interface.problems import install_problem_handlers


@given(position=st.dictionaries(st.text(max_size=10), st.text(max_size=30) | st.integers()))
def test_cursor_round_trip(position: dict[str, object]) -> None:
    assert decode_cursor(encode_cursor(position)) == position


def test_invalid_cursor_is_rejected() -> None:
    with pytest.raises(InvalidValue):
        decode_cursor("not-a-cursor!!")


def test_page_request_limits() -> None:
    with pytest.raises(InvalidValue):
        PageRequest(limit=0)
    with pytest.raises(InvalidValue):
        PageRequest(limit=201)


class TaskHasRunningRuns(InvariantViolation):
    code = "TASK_HAS_RUNNING_RUNS"


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (NotFound("todo not found"), 404, "NOT_FOUND"),
        (TaskHasRunningRuns("cancel runs first"), 409, "TASK_HAS_RUNNING_RUNS"),
        (ConcurrencyConflict("changed"), 412, "CONCURRENCY_CONFLICT"),
        (InvalidValue("bad"), 422, "INVALID_VALUE"),
        (DomainError("generic"), 409, "DOMAIN_ERROR"),
    ],
)
async def test_domain_errors_become_problem_json(
    error: DomainError, status: int, code: str
) -> None:
    app = FastAPI()
    install_problem_handlers(app)

    @app.get("/boom")
    async def boom() -> None:
        raise error

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as client:
        response = await client.get("/boom")

    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["code"] == code
    assert body["detail"] == error.message
    assert body["type"].endswith(code.lower().replace("_", "-"))


async def test_unexpected_errors_hide_details() -> None:
    app = FastAPI()
    install_problem_handlers(app)

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret internals")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as client:
        response = await client.get("/boom")

    assert response.status_code == 500
    assert "secret internals" not in response.text
