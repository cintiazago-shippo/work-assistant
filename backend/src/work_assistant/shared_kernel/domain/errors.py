"""Domain errors. The interface layer maps them to RFC 9457 problem+json responses."""

from typing import ClassVar


class DomainError(Exception):
    """Base for expected business errors. ``code`` is stable and shown to API clients."""

    code: ClassVar[str] = "DOMAIN_ERROR"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code  # type: ignore[misc]  # per-instance override of the class default


class InvariantViolation(DomainError):
    """An operation would break a business rule (HTTP 409)."""

    code = "INVARIANT_VIOLATION"


class NotFound(DomainError):
    """The requested aggregate does not exist (HTTP 404)."""

    code = "NOT_FOUND"


class InvalidValue(DomainError):
    """A value object was given an invalid value (HTTP 422)."""

    code = "INVALID_VALUE"


class ConcurrencyConflict(DomainError):
    """The aggregate changed since it was read (HTTP 412)."""

    code = "CONCURRENCY_CONFLICT"
