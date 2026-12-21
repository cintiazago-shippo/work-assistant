"""OAuth sign-in for remote MCP servers (M2-D11, M2-D14) on the MCP SDK's
``OAuthClientProvider``: discovery, dynamic client registration (or a pre-registered client
id), PKCE, a loopback redirect to 127.0.0.1, refresh.

Everything a sign-in leaves behind is one Keychain item per connection
(``mcp-oauth:<id>``): tokens, their expiry, the client registration, the redirect port and
the authorization server's metadata. The SDK keeps the last three only in memory, so after a
restart it would not know the token endpoint and would ask to sign in again instead of
refreshing; restoring them is what this module adds.
"""

import asyncio
import contextlib
import json
import socket
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2
import keyring
import keyring.errors
import structlog
from mcp import Client
from mcp.client.auth import OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import (
    AuthorizationCodeResult,
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthMetadata,
    OAuthToken,
    ProtectedResourceMetadata,
)
from pydantic import ConfigDict, ValidationError, field_validator

from work_assistant.platform.integrations.application.ports import OAuthTarget
from work_assistant.platform.integrations.domain.connection import ConnectionId
from work_assistant.platform.integrations.domain.scopes import read_only_scopes
from work_assistant.shared_kernel.domain.errors import InvalidValue

log = structlog.get_logger(__name__)

KEYCHAIN_SERVICE = "Work Assistant"
SIGN_IN_TIMEOUT_S = 300.0
#: How long the server may take to tell us where to sign in.
START_TIMEOUT_S = 30.0
CLIENT_NAME = "Work Assistant"
#: A desktop app can't keep a client secret: a public client, protected by PKCE.
PUBLIC_CLIENT = "none"


def keychain_account(connection_id: ConnectionId) -> str:
    return f"mcp-oauth:{connection_id}"


class NeedsSignIn(Exception):
    """A check or proxied call needs a browser sign-in; only the Sign in button does that."""


# ----------------------------------------------------------------------------- storage


class KeychainOAuthStore:
    """The SDK's ``TokenStorage`` for one connection, plus what the SDK forgets."""

    def __init__(self, connection_id: ConnectionId) -> None:
        self._account = keychain_account(connection_id)
        self._context: Any = None

    def attach(self, context: Any) -> None:
        """The provider's context: its metadata is saved along with new tokens."""
        self._context = context

    async def _load(self) -> dict[str, Any]:
        try:
            raw = await asyncio.to_thread(keyring.get_password, KEYCHAIN_SERVICE, self._account)
        except keyring.errors.KeyringError as error:
            log.warning("integrations.keychain_unavailable", error=str(error))
            return {}
        try:
            data = json.loads(raw) if raw else {}
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    async def _save(self, data: dict[str, Any]) -> None:
        try:
            await asyncio.to_thread(
                keyring.set_password, KEYCHAIN_SERVICE, self._account, json.dumps(data)
            )
        except keyring.errors.KeyringError as error:
            raise InvalidValue(f"couldn't save the sign-in in the Keychain: {error}") from None

    async def _update(self, **changes: Any) -> None:
        data = await self._load()
        data.update(changes)
        await self._save({k: v for k, v in data.items() if v is not None})

    # TokenStorage -----------------------------------------------------------------------

    async def get_tokens(self) -> OAuthToken | None:
        raw = (await self._load()).get("tokens")
        return _model(OAuthToken, raw)

    async def set_tokens(self, tokens: OAuthToken) -> None:
        expires_at = time.time() + tokens.expires_in if tokens.expires_in else None
        changes: dict[str, Any] = {
            "tokens": tokens.model_dump(mode="json"),
            "expires_at": expires_at,
        }
        context = self._context
        if context is not None:
            if context.oauth_metadata is not None:
                changes["as_metadata"] = context.oauth_metadata.model_dump(mode="json")
            if context.protected_resource_metadata is not None:
                changes["prm"] = context.protected_resource_metadata.model_dump(mode="json")
            if context.auth_server_url:
                changes["auth_server_url"] = context.auth_server_url
        await self._update(**changes)

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        return _model(OAuthClientInformationFull, (await self._load()).get("client"))

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        await self._update(client=client_info.model_dump(mode="json", exclude_none=True))

    # What the SDK doesn't keep ---------------------------------------------------------------

    async def has_tokens(self) -> bool:
        return bool((await self._load()).get("tokens"))

    async def redirect_port(self) -> int | None:
        port = (await self._load()).get("redirect_port")
        return port if isinstance(port, int) else None

    async def set_redirect_port(self, port: int) -> None:
        await self._update(redirect_port=port)

    async def forget_client(self) -> None:
        """A new redirect port needs a new registration (a stored client secret stays)."""
        data = await self._load()
        data.pop("client", None)
        await self._save(data)

    async def client_secret(self) -> str | None:
        secret = (await self._load()).get("client_secret")
        return secret if isinstance(secret, str) and secret else None

    async def set_client_secret(self, secret: str) -> None:
        await self._update(client_secret=secret)

    async def restore(self, context: Any) -> None:
        """Put back the token expiry and the server metadata the SDK only keeps in memory."""
        data = await self._load()
        if isinstance(data.get("expires_at"), (int, float)):
            context.token_expiry_time = float(data["expires_at"])
        if context.oauth_metadata is None and (
            meta := _model(OAuthMetadata, data.get("as_metadata"))
        ):
            context.oauth_metadata = meta
        if context.protected_resource_metadata is None and (
            prm := _model(ProtectedResourceMetadata, data.get("prm"))
        ):
            context.protected_resource_metadata = prm
        if not context.auth_server_url and isinstance(data.get("auth_server_url"), str):
            context.auth_server_url = data["auth_server_url"]

    async def forget_tokens(self) -> None:
        data = await self._load()
        for key in ("tokens", "expires_at"):
            data.pop(key, None)
        await self._save(data)

    async def delete(self) -> None:
        try:
            await asyncio.to_thread(keyring.delete_password, KEYCHAIN_SERVICE, self._account)
        except keyring.errors.PasswordDeleteError:
            pass  # nothing stored
        except keyring.errors.KeyringError as error:
            log.warning("integrations.keychain_delete_failed", error=str(error))


def _model[M: Any](model: type[M], raw: object) -> M | None:
    if not isinstance(raw, dict):
        return None
    try:
        return model.model_validate(raw)  # type: ignore[no-any-return]
    except ValidationError:
        return None


class KeychainOAuthTokens:
    """Implements ``OAuthTokens``."""

    async def forget(self, connection_id: ConnectionId) -> None:
        await KeychainOAuthStore(connection_id).forget_tokens()

    async def delete(self, connection_id: ConnectionId) -> None:
        await KeychainOAuthStore(connection_id).delete()

    async def set_client_secret(self, connection_id: ConnectionId, secret: str) -> None:
        store = KeychainOAuthStore(connection_id)
        await store.forget_client()
        await store.set_client_secret(secret)

    async def redirect_uri(self, connection_id: ConnectionId) -> str:
        store = KeychainOAuthStore(connection_id)
        port = await store.redirect_port()
        if port is None:
            port = _free_loopback_port()
            await store.set_redirect_port(port)
        return f"http://127.0.0.1:{port}/callback"


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


# ----------------------------------------------------------------------------- provider


class ReadOnlyClientMetadata(OAuthClientMetadata):
    """Client metadata whose scope is always filtered to read-only scopes (M2-D14) — also
    when the SDK picks scopes from the server's metadata after a 401."""

    model_config = ConfigDict(url_preserve_empty_path=True, validate_assignment=True)

    @field_validator("scope")
    @classmethod
    def _read_only(cls, scope: str | None) -> str | None:
        return read_only_scopes(scope)


async def _no_browser(_: str) -> None:
    raise NeedsSignIn


async def _no_callback() -> AuthorizationCodeResult:
    raise NeedsSignIn


class AppOAuthProvider(OAuthClientProvider):
    """``OAuthClientProvider`` that restores what ``KeychainOAuthStore`` adds. Without
    handlers it never opens a browser: a needed sign-in raises ``NeedsSignIn``."""

    def __init__(
        self,
        *,
        store: KeychainOAuthStore,
        server_url: str,
        redirect_uri: str,
        redirect_handler: Callable[[str], Awaitable[None]] | None = None,
        callback_handler: Callable[[], Awaitable[AuthorizationCodeResult]] | None = None,
    ) -> None:
        metadata = ReadOnlyClientMetadata(
            client_name=CLIENT_NAME,
            redirect_uris=[redirect_uri],
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            token_endpoint_auth_method=PUBLIC_CLIENT,
        )
        super().__init__(
            server_url,
            metadata,
            store,
            redirect_handler or _no_browser,
            callback_handler or _no_callback,
        )
        self._store = store
        store.attach(self.context)

    async def _initialize(self) -> None:
        await super()._initialize()
        await self._store.restore(self.context)

    @property
    def granted_scopes(self) -> str | None:
        tokens = self.context.current_tokens
        return tokens.scope if tokens else None


async def stored_provider(target: OAuthTarget) -> AppOAuthProvider | None:
    """A provider for checks and proxied calls, or ``None`` when never signed in (then the
    server answers 401 and the app shows "Sign in needed" — without registering a client)."""
    store = KeychainOAuthStore(target.connection_id)
    if not await store.has_tokens():
        return None
    port = await store.redirect_port() or 1
    return AppOAuthProvider(
        store=store, server_url=target.url, redirect_uri=f"http://127.0.0.1:{port}/callback"
    )


# ----------------------------------------------------------------------------- callback


_PAGE = (
    "<!doctype html><meta charset=utf-8><title>Work Assistant</title>"
    "<body style='font:15px system-ui;margin:3em'><h1 style='font-size:18px'>{title}</h1>"
    "<p>{text}</p></body>"
)


class LoopbackCallback:
    """``http://127.0.0.1:<port>/callback`` for the authorization redirect, open only while
    a sign-in is in progress (RFC 8252 §7.3)."""

    def __init__(self) -> None:
        self._server: asyncio.Server | None = None
        self._result: asyncio.Future[AuthorizationCodeResult] = (
            asyncio.get_running_loop().create_future()
        )

    async def listen(self, port: int | None) -> int:
        """Listen on ``port`` if free, else on any port; returns the port used."""
        for candidate in (port, 0) if port else (0,):
            try:
                self._server = await asyncio.start_server(self._handle, "127.0.0.1", candidate)
                break
            except OSError:
                continue
        assert self._server is not None  # noqa: S101  (port 0 always binds)
        bound: int = self._server.sockets[0].getsockname()[1]
        return bound

    async def wait(self) -> AuthorizationCodeResult:
        return await self._result

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            with contextlib.suppress(Exception):
                await self._server.wait_closed()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=10)
            method, target, *_ = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ")
            parts = urlsplit(target)
            if method != "GET" or parts.path != "/callback":
                await _respond(writer, 404, "Not found", "This address is only for signing in.")
                return
            query = {k: v[0] for k, v in parse_qs(parts.query).items()}
            if "error" in query:
                reason = query.get("error_description") or query["error"]
                if not self._result.done():
                    self._result.set_exception(InvalidValue(f"the server refused: {reason}"))
                await _respond(writer, 400, "Sign-in didn't work", reason)
                return
            if not query.get("code"):
                await _respond(writer, 400, "Sign-in didn't work", "No code in the redirect.")
                return
            if not self._result.done():
                self._result.set_result(
                    AuthorizationCodeResult(
                        code=query["code"], state=query.get("state"), iss=query.get("iss")
                    )
                )
            await _respond(writer, 200, "Signed in to Work Assistant", "You can close this tab.")
        except (TimeoutError, asyncio.IncompleteReadError, ValueError, ConnectionError):
            pass
        finally:
            writer.close()


async def _respond(writer: asyncio.StreamWriter, status: int, title: str, text: str) -> None:
    from html import escape  # noqa: PLC0415

    body = _PAGE.format(title=escape(title), text=escape(text)).encode()
    reason = {200: "OK", 400: "Bad Request", 404: "Not Found"}[status]
    writer.write(
        f"HTTP/1.1 {status} {reason}\r\ncontent-type: text/html; charset=utf-8\r\n"
        f"content-length: {len(body)}\r\nconnection: close\r\n\r\n".encode()
        + body
    )
    with contextlib.suppress(ConnectionError):
        await writer.drain()


# ----------------------------------------------------------------------------- sign-in


class SdkOAuthSignIn:
    """Implements ``OAuthSignIn``: one sign-in per connection at a time."""

    def __init__(
        self, timeout_s: float = SIGN_IN_TIMEOUT_S, start_timeout_s: float = START_TIMEOUT_S
    ) -> None:
        self._timeout_s = timeout_s
        self._start_timeout_s = start_timeout_s
        #: Each flow ends with ``None`` (signed in) or the reason it failed.
        self._flows: dict[ConnectionId, asyncio.Task[str | None]] = {}

    async def start(
        self,
        target: OAuthTarget,
        *,
        on_success: Callable[[str | None], Awaitable[None]],
        on_failure: Callable[[str], Awaitable[None]],
    ) -> str | None:
        await self.cancel(target.connection_id)
        url: asyncio.Future[str] = asyncio.get_running_loop().create_future()

        async def redirect(authorization_url: str) -> None:
            if not url.done():
                url.set_result(authorization_url)

        task = asyncio.create_task(self._run(target, redirect, on_success, on_failure))
        self._flows[target.connection_id] = task
        waiting: set[asyncio.Future[Any]] = {url, task}
        done, _ = await asyncio.wait(
            waiting, timeout=self._start_timeout_s, return_when=asyncio.FIRST_COMPLETED
        )
        if url in done:
            return url.result()
        if task in done:
            failure = task.result()
            if failure is not None:
                raise InvalidValue(failure)
            return None  # connected without signing in
        task.cancel()
        raise InvalidValue(f"{target.url} didn't say where to sign in within 30 s")

    async def cancel(self, connection_id: ConnectionId) -> bool:
        task = self._flows.pop(connection_id, None)
        if task is None or task.done():
            return False
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
        return True

    async def _run(
        self,
        target: OAuthTarget,
        redirect: Callable[[str], Awaitable[None]],
        on_success: Callable[[str | None], Awaitable[None]],
        on_failure: Callable[[str], Awaitable[None]],
    ) -> str | None:
        callback = LoopbackCallback()
        store = KeychainOAuthStore(target.connection_id)
        try:
            async with asyncio.timeout(self._timeout_s):
                provider = await self._provider(target, store, callback, redirect)
                async with (
                    httpx2.AsyncClient(auth=provider, timeout=httpx2.Timeout(30.0)) as http,
                    Client(streamable_http_client(target.url, http_client=http)) as client,
                ):
                    await client.list_tools()
            await on_success(provider.granted_scopes)
            return None
        except asyncio.CancelledError:
            with contextlib.suppress(Exception):
                await on_failure("sign-in cancelled")
            raise
        except Exception as error:
            reason = describe_sign_in_error(error, self._timeout_s)
            await on_failure(reason)
            return reason
        finally:
            await callback.close()
            if self._flows.get(target.connection_id) is asyncio.current_task():
                self._flows.pop(target.connection_id, None)

    async def _provider(
        self,
        target: OAuthTarget,
        store: KeychainOAuthStore,
        callback: LoopbackCallback,
        redirect: Callable[[str], Awaitable[None]],
    ) -> AppOAuthProvider:
        saved_port = await store.redirect_port()
        port = await callback.listen(saved_port)
        redirect_uri = f"http://127.0.0.1:{port}/callback"
        client = await store.get_client_info()
        if port != saved_port or (
            client and target.client_id and client.client_id != target.client_id
        ):
            await store.forget_client()  # registered for another redirect (or client id)
            client = None
        await store.set_redirect_port(port)
        if client is None and target.client_id:
            secret = await store.client_secret()
            await store.set_client_info(
                OAuthClientInformationFull(
                    client_id=target.client_id,
                    client_secret=secret,
                    redirect_uris=[redirect_uri],
                    token_endpoint_auth_method="client_secret_post" if secret else PUBLIC_CLIENT,
                    grant_types=["authorization_code", "refresh_token"],
                )
            )
        await store.forget_tokens()  # a sign-in always asks the browser
        return AppOAuthProvider(
            store=store,
            server_url=target.url,
            redirect_uri=redirect_uri,
            redirect_handler=redirect,
            callback_handler=callback.wait,
        )


def describe_sign_in_error(error: BaseException, timeout_s: float) -> str:
    leaf: BaseException = error
    while isinstance(leaf, BaseExceptionGroup) and leaf.exceptions:
        leaf = leaf.exceptions[0]
    if isinstance(leaf, TimeoutError):
        return f"sign-in didn't finish within {timeout_s / 60:.0f} minutes"
    if isinstance(leaf, InvalidValue):
        return str(leaf)
    if isinstance(leaf, httpx2.ConnectError):
        return "couldn't reach the server"
    text = str(leaf) or type(leaf).__name__
    return f"sign-in failed: {text}"


@contextlib.asynccontextmanager
async def oauth_http_client(
    target: OAuthTarget, **kwargs: Any
) -> AsyncIterator[tuple[httpx2.AsyncClient, AppOAuthProvider | None]]:
    """An HTTP client that adds (and refreshes) the stored token; no browser."""
    provider = await stored_provider(target)
    async with httpx2.AsyncClient(auth=provider, **kwargs) as http:
        yield http, provider
