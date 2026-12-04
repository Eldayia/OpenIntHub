"""Authentication and scope enforcement for the MCP endpoint (``/mcp``).

``McpAuthMiddleware`` is pure ASGI and runs before the MCP application on
every HTTP request. It accepts ``Authorization: Bearer`` tokens only (an
agent never has a browser session), answers 401 when the token is missing
or invalid, 413 when the JSON-RPC body exceeds ``MAX_MCP_BODY_BYTES``
(the body is buffered for the scope check, so the buffering itself must
be bounded), and 403 ``insufficient_scope`` when a ``tools/call`` or
``resources/read`` (or any message of a JSON-RPC batch) names something
the token's scopes do not cover.

The resolved ``AuthContext`` is stashed in ``scope["state"]`` for the rest
of the request and ``current_auth()`` reads it back inside tools and
resources. Without an HTTP request (in-memory clients in tests) it falls
back to the ``ContextVar`` filled by ``bind_auth``.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_request
from starlette.types import ASGIApp, Message, Receive, Send
from starlette.types import Scope as AsgiScope

from app.api.errors import ApiError, error_response
from app.db import get_async_session
from app.security.deps import authenticate_token
from app.security.tokens import AuthContext, Scope

# Key under ``scope["state"]`` holding the authenticated ``AuthContext``.
AUTH_STATE_KEY = "api_token"
# Largest JSON-RPC body accepted on /mcp: the middleware buffers POST bodies
# to check scopes, so the buffering itself must be bounded (256M container).
MAX_MCP_BODY_BYTES = 1024 * 1024
_WWW_AUTHENTICATE = {"WWW-Authenticate": "Bearer"}

_current_auth: ContextVar[AuthContext | None] = ContextVar("openint_mcp_auth", default=None)


@contextmanager
def bind_auth(auth: AuthContext | None) -> Iterator[None]:
    """Test seam: make ``auth`` the caller of in-memory tool calls."""
    token = _current_auth.set(auth)
    try:
        yield
    finally:
        _current_auth.reset(token)


def current_auth() -> AuthContext:
    """Who is calling: the HTTP request's context first, else the seam."""
    try:
        request = get_http_request()
    except RuntimeError:
        request = None
    if request is not None:
        state = request.scope.get("state")
        auth = state.get(AUTH_STATE_KEY) if isinstance(state, dict) else None
        if isinstance(auth, AuthContext):
            return auth
        raise ToolError("unauthorized")
    auth = _current_auth.get()
    if auth is None:
        raise ToolError("unauthorized")
    return auth


def _bearer_token(scope: AsgiScope) -> str | None:
    headers: list[tuple[bytes, bytes]] = scope.get("headers", ())
    for name, value in headers:
        if name == b"authorization":
            scheme, _, credential = value.decode("latin-1").partition(" ")
            if scheme.lower() == "bearer" and credential.strip():
                return credential.strip()
            return None
    return None


def required_scopes(
    body: bytes,
    tool_scopes: Mapping[str, Scope],
    resource_scopes: Mapping[str, Scope],
) -> set[Scope]:
    """Scopes the JSON-RPC message in ``body`` needs, empty when any token
    may send it (other methods, unknown names, unparsable bodies). A batch
    (array) body contributes the union: one scope per message, all of them
    required. Defense in depth: the MCP SDK rejects batches and the
    in-process ``AuthorizationMiddleware`` re-checks every call anyway."""
    try:
        message: Any = json.loads(body)
    except ValueError:
        return set()
    messages = message if isinstance(message, list) else [message]
    needed: set[Scope] = set()
    for item in messages:
        if not isinstance(item, dict):
            continue
        params: Any = item.get("params")
        if not isinstance(params, dict):
            continue
        if item.get("method") == "tools/call":
            scope = tool_scopes.get(str(params.get("name")))
        elif item.get("method") == "resources/read":
            scope = resource_scopes.get(str(params.get("uri")))
        else:
            scope = None
        if scope is not None:
            needed.add(scope)
    return needed


def _content_length(scope: AsgiScope) -> int | None:
    """The ``Content-Length`` header as an int, ``None`` when absent or not
    a number (the transport validates it, this is only an early guard)."""
    headers: list[tuple[bytes, bytes]] = scope.get("headers", ())
    for name, value in headers:
        if name == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None


async def _buffer_body(scope: AsgiScope, receive: Receive) -> tuple[bytes, Receive]:
    """Read the whole request body once; returns it with a ``receive`` that
    replays it for the application downstream. Raises ``ApiError`` 413 when
    the announced ``Content-Length`` or the accumulated bytes exceed
    ``MAX_MCP_BODY_BYTES`` (a missing or lying header is caught by the
    accumulation cap)."""
    declared = _content_length(scope)
    if declared is not None and declared > MAX_MCP_BODY_BYTES:
        raise ApiError(
            413,
            f"JSON-RPC request body larger than {MAX_MCP_BODY_BYTES} bytes",
            code="payload_too_large",
        )
    chunks: list[bytes] = []
    queued: list[Message] = []
    buffered = 0
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            queued.append(message)
            break
        chunk = message.get("body", b"")
        buffered += len(chunk)
        if buffered > MAX_MCP_BODY_BYTES:
            raise ApiError(
                413,
                f"JSON-RPC request body larger than {MAX_MCP_BODY_BYTES} bytes",
                code="payload_too_large",
            )
        chunks.append(chunk)
        if not message.get("more_body", False):
            break
    body = b"".join(chunks)
    if not queued:
        queued.append({"type": "http.request", "body": body, "more_body": False})

    async def replay() -> Message:
        if queued:
            return queued.pop(0)
        return await receive()

    return body, replay


class McpAuthMiddleware:
    """Bearer authentication plus per-method scope checks for the MCP app."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        tool_scopes: Mapping[str, Scope],
        resource_scopes: Mapping[str, Scope],
    ) -> None:
        self.app = app
        self.tool_scopes = dict(tool_scopes)
        self.resource_scopes = dict(resource_scopes)

    async def __call__(self, scope: AsgiScope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        raw_token = _bearer_token(scope)
        if raw_token is None:
            await self._reject(
                scope,
                receive,
                send,
                401,
                "Not authenticated: send an API token as 'Authorization: Bearer <token>'",
                "not_authenticated",
            )
            return
        try:
            async with get_async_session() as session:
                auth = await session.run_sync(authenticate_token, raw_token, datetime.now(UTC))
        except ApiError as exc:
            await self._reject(scope, receive, send, exc.status_code, str(exc.detail), exc.code)
            return
        # Same audit ip as the REST path (deps.client_ip): the peer address,
        # already rewritten by ProxyHeadersMiddleware when it is enabled.
        client = scope.get("client")
        auth = replace(auth, ip=client[0] if client else None)
        scope.setdefault("state", {})[AUTH_STATE_KEY] = auth

        replay = receive
        if scope.get("method") == "POST":
            try:
                body, replay = await _buffer_body(scope, receive)
            except ApiError as exc:
                await self._reject(scope, receive, send, exc.status_code, str(exc.detail), exc.code)
                return
            needed = required_scopes(body, self.tool_scopes, self.resource_scopes)
            missing = sorted(required.value for required in needed if not auth.has_scope(required))
            if missing:
                word = "scope" if len(missing) == 1 else "scopes"
                listed = ", ".join(f"'{value}'" for value in missing)
                await self._reject(
                    scope,
                    receive,
                    send,
                    403,
                    f"Token lacks the required {word} {listed}",
                    "insufficient_scope",
                )
                return
        await self.app(scope, replay, send)

    async def _reject(
        self, scope: AsgiScope, receive: Receive, send: Send, status: int, detail: str, code: str
    ) -> None:
        headers = _WWW_AUTHENTICATE if status == 401 else None
        await error_response(status, detail, code, headers)(scope, receive, send)
