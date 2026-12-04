"""FastAPI application entrypoint (``uvicorn app.main:app``).

``create_app()`` assembles the application: middlewares (rate limiting,
reverse-proxy header trust, optional CORS), the JSON error shape, the
``/api/v1`` routers and a lifespan that refuses to start without
``OPENINT_SECRET_KEY`` and bootstraps the first administrator.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException
from starlette.routing import Route

from app import __version__
from app.api.errors import (
    http_exception_handler,
    unhandled_error_handler,
    validation_error_handler,
)
from app.api.middleware import ProxyHeadersMiddleware, RateLimitMiddleware
from app.api.v1.router import api_router
from app.config import get_settings
from app.db import dispose_async_engine, get_async_session
from app.mcp.server import McpEntry, create_http_app, create_mcp_server
from app.security.config import get_security_settings, get_signing_key
from app.security.ratelimit import LOGIN_MAX_FAILURES, LOGIN_WINDOW_SECONDS, SlidingWindowLimiter
from app.services.users import ensure_first_admin

logger = logging.getLogger("openint.api")

RATE_LIMIT_WINDOW_SECONDS = 60.0


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Startup checks, first-admin bootstrap, MCP session manager, cleanup."""
    mcp_app = app.state.mcp_app
    # Before anything is entered: inside the MCP lifespan's task group the
    # RuntimeError would surface wrapped in an ExceptionGroup.
    get_signing_key()
    async with AsyncExitStack() as stack:
        await stack.enter_async_context(mcp_app.lifespan(mcp_app))
        async with get_async_session() as session:
            created = await session.run_sync(ensure_first_admin)
            if created is not None:
                logger.info("first admin account created (%s)", created.email)
        try:
            yield
        finally:
            await dispose_async_engine()


def _add_middleware(app: FastAPI) -> None:
    """Starlette runs the last added middleware first (outermost)."""
    security = get_security_settings()
    limiter = SlidingWindowLimiter(security.rate_limit_rpm, RATE_LIMIT_WINDOW_SECONDS)
    app.add_middleware(
        RateLimitMiddleware,
        limiter=limiter,
        enabled=security.rate_limit_enabled,
        # Probes must never be throttled.
        exempt_paths=frozenset({f"{get_settings().api_prefix}/health"}),
    )
    if security.behind_proxy:
        app.add_middleware(ProxyHeadersMiddleware)
    origins = security.cors_origin_list
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )


def _register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)


def create_app() -> FastAPI:
    """Application factory; settings are read when it is called."""
    settings = get_settings()
    app = FastAPI(
        title="OpenINT Hub",
        version=__version__,
        description="Self-hosted OSINT resource catalog API.",
        lifespan=lifespan,
    )
    app.state.login_limiter = SlidingWindowLimiter(LOGIN_MAX_FAILURES, LOGIN_WINDOW_SECONDS)
    _add_middleware(app)
    _register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_prefix)
    mcp = create_mcp_server()
    mcp_app = create_http_app(mcp)
    app.state.mcp = mcp
    app.state.mcp_app = mcp_app
    # The exact "/mcp" must be matched before the mount, which only covers
    # "/mcp/..." and would otherwise 307-redirect bare POSTs.
    app.routes.append(Route("/mcp", endpoint=McpEntry(mcp_app), methods=["GET", "POST", "DELETE"]))
    app.mount("/mcp", mcp_app)
    return app


# ``uvicorn app.main:app`` imports this instance.
app = create_app()
