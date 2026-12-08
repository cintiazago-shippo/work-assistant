from collections.abc import AsyncIterator

import httpx
import pytest
from pydantic import SecretStr

from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings

TEST_TOKEN = "test-token-0123456789abcdef"


@pytest.fixture
def settings() -> Settings:
    # Explicit values + no .env file: unit tests must not depend on the environment.
    return Settings(
        session_token=SecretStr(TEST_TOKEN),
        database_url=None,
        log_json=False,
        _env_file=None,
    )


@pytest.fixture
async def client(settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
        headers={"Authorization": f"Bearer {TEST_TOKEN}"},
    ) as c:
        yield c
