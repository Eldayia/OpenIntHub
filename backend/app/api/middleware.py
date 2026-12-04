"""ASGI middlewares: rate limiting and reverse-proxy header trust."""

from __future__ import annotations

import ipaddress

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.errors import error_response
from app.security.ratelimit import SlidingWindowLimiter


class RateLimitMiddleware:
    """Sliding-window limit per client IP (``limit`` requests per window)."""

    def __init__(
        self,
        app: ASGIApp,
        limiter: SlidingWindowLimiter,
        *,
        enabled: bool = True,
        exempt_paths: frozenset[str] = frozenset(),
    ) -> None:
        self.app = app
        self.limiter = limiter
        self.enabled = enabled
        self.exempt_paths = exempt_paths

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self.enabled or scope["type"] != "http" or scope.get("path") in self.exempt_paths:
            await self.app(scope, receive, send)
            return
        client = scope.get("client")
        key = client[0] if client else "unknown"
        if self.limiter.hit(key):
            await self.app(scope, receive, send)
            return
        response = error_response(
            429,
            "Rate limit exceeded, slow down",
            "rate_limited",
            {"Retry-After": str(self.limiter.retry_after(key))},
        )
        await response(scope, receive, send)


class ProxyHeadersMiddleware:
    """Trust ``X-Forwarded-For`` and ``X-Forwarded-Proto`` from the reverse
    proxy in front of the API (enable with ``OPENINT_BEHIND_PROXY=1``).

    The client address is the last ``X-Forwarded-For`` entry, i.e. the one
    appended by the closest proxy hop (Nginx Proxy Manager appends the address
    it saw to whatever the client sent).
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in {"http", "websocket"}:
            headers = Headers(scope=scope)
            forwarded_for = headers.get("x-forwarded-for")
            if forwarded_for:
                candidate = forwarded_for.split(",")[-1].strip()
                try:
                    ipaddress.ip_address(candidate)
                except ValueError:
                    pass
                else:
                    scope["client"] = (candidate, 0)
            scheme = headers.get("x-forwarded-proto")
            if scheme in {"http", "https"}:
                scope["scheme"] = scheme
        await self.app(scope, receive, send)
