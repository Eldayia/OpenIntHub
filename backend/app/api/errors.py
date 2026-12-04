"""Consistent JSON error shape for the whole API: ``{"detail": str, "code": str}``."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

DEFAULT_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    406: "not_acceptable",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    503: "service_unavailable",
}


class ApiError(HTTPException):
    """``HTTPException`` carrying a stable machine-readable ``code``."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        *,
        code: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.code = code or DEFAULT_CODES.get(status_code, "error")


def error_response(
    status_code: int, detail: str, code: str, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    return JSONResponse({"detail": detail, "code": code}, status_code=status_code, headers=headers)


async def http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, HTTPException):  # pragma: no cover - registered for HTTPException
        return await unhandled_error_handler(request, exc)
    code = exc.code if isinstance(exc, ApiError) else DEFAULT_CODES.get(exc.status_code, "error")
    return error_response(exc.status_code, str(exc.detail), code, exc.headers)


async def validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):  # pragma: no cover
        return await unhandled_error_handler(request, exc)
    errors: list[dict[str, str]] = []
    for error in exc.errors():
        field = ".".join(str(part) for part in error["loc"] if part not in {"body", "query"})
        errors.append({"field": field, "message": str(error["msg"])})
    detail = "Invalid request"
    if errors:
        detail += f": {errors[0]['message']} ({errors[0]['field']})"
    payload: dict[str, Any] = {"detail": detail, "code": "validation_error", "errors": errors}
    return JSONResponse(payload, status_code=422)


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    # Starlette re-raises the exception after this response so the server logs it.
    return error_response(500, "Internal server error", "internal_error")
