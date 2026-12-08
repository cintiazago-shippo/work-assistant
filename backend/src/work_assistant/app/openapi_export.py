"""``work-assistant-openapi``: print the API's OpenAPI schema (input of the generated client).

    make gen-api   # writes desktop/src/shared/api/openapi.json and schema.d.ts

Uses the real modules (``work_assistant.modules``) and no database. Output is stable
(sorted keys) so the CI drift check only fails on real API changes.
"""

import json
import sys
from typing import Any

from pydantic import SecretStr

from work_assistant.app.main import create_app
from work_assistant.app.settings import Settings


def openapi_schema() -> dict[str, Any]:
    settings = Settings(
        session_token=SecretStr("openapi-export-placeholder"),
        database_url=None,
        log_level="WARNING",
        timezone="UTC",
        _env_file=None,
    )
    schema: dict[str, Any] = create_app(settings).openapi()
    return schema


def main() -> None:
    json.dump(openapi_schema(), sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
