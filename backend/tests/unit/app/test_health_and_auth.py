"""Health endpoint and session token protection (SEC-NFR-01)."""

import httpx
import pytest
from pydantic import ValidationError

from work_assistant.app.settings import Settings


async def test_health_returns_ok_and_version(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"]
    assert body["database"] == "not_configured"


async def test_request_without_token_is_rejected(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health", headers={"Authorization": ""})

    assert response.status_code == 401
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "UNAUTHORIZED"


async def test_request_with_wrong_token_is_rejected(client: httpx.AsyncClient) -> None:
    response = await client.get(
        "/api/v1/health", headers={"Authorization": "Bearer wrong-token-xxxxxxxx"}
    )

    assert response.status_code == 401


async def test_query_token_is_only_accepted_on_stream_endpoints(
    client: httpx.AsyncClient,
) -> None:
    response = await client.get(
        "/api/v1/health", params={"token": "anything"}, headers={"Authorization": ""}
    )

    assert response.status_code == 401


def test_settings_reject_short_tokens() -> None:
    with pytest.raises(ValidationError):
        Settings(session_token="short")


def test_settings_only_bind_to_localhost() -> None:
    with pytest.raises(ValidationError):
        Settings(session_token="x" * 20, host="0.0.0.0")  # noqa: S104
