"""Per-launch bearer token check for every request (SEC-NFR-01)."""

import secrets

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

PUBLIC_PATHS: frozenset[str] = frozenset()


class SessionTokenMiddleware(BaseHTTPMiddleware):
    def __init__(
        self, app: ASGIApp, *, token: str, self_authenticated: tuple[str, ...] = ()
    ) -> None:
        super().__init__(app)
        self._token = token
        #: Path prefixes whose routes check their own credentials.
        self._self_authenticated = self_authenticated

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if request.method == "OPTIONS" or path in PUBLIC_PATHS:
            return await call_next(request)
        if self._self_authenticated and path.startswith(self._self_authenticated):
            return await call_next(request)
        if not self._is_authorized(request):
            return JSONResponse(
                {
                    "type": "https://work-assistant/errors/unauthorized",
                    "title": "Missing or invalid session token",
                    "status": 401,
                    "code": "UNAUTHORIZED",
                },
                status_code=401,
                media_type="application/problem+json",
            )
        return await call_next(request)

    def _is_authorized(self, request: Request) -> bool:
        header = request.headers.get("authorization", "")
        scheme, _, provided = header.partition(" ")
        if scheme.lower() != "bearer":
            # EventSource cannot set headers: allow ?token= for SSE endpoints only.
            provided = request.query_params.get("token", "") if _is_stream(request) else ""
        return bool(provided) and secrets.compare_digest(provided, self._token)


def _is_stream(request: Request) -> bool:
    return request.url.path.endswith("/stream")
