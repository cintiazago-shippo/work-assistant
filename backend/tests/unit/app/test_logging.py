"""Log redaction (SEC-NFR-06)."""

from work_assistant.app.logging import REDACTED, redact_secrets


def test_secret_like_keys_are_redacted() -> None:
    event = {"event": "x", "session_token": "abc", "api_key": "k", "user": "cintia"}

    result = redact_secrets(None, "info", event)

    assert result["session_token"] == REDACTED
    assert result["api_key"] == REDACTED
    assert result["user"] == "cintia"


def test_bearer_tokens_inside_values_are_redacted() -> None:
    event = {"event": "request", "header": "Bearer abc.def-123"}

    result = redact_secrets(None, "info", event)

    assert result["header"] == f"Bearer {REDACTED}"
