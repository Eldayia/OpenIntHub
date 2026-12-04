"""Bulk import endpoints (``/import``), administrator only."""

from __future__ import annotations

from json import JSONDecodeError
from typing import cast

from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.orm import Session

# Starlette's multipart parser produces its own UploadFile, which fastapi's
# subclasses: checking against the starlette class accepts both.
from starlette.datastructures import UploadFile

from app.api.deps import DbSession
from app.api.errors import ApiError
from app.schemas.imports import (
    MAX_IMPORT_BYTES,
    ImportCommit,
    ImportEntry,
    ImportFormat,
    ImportPreview,
    ImportResult,
)
from app.security.deps import AdminUser, require_admin
from app.security.tokens import AuthContext
from app.services import imports as service

router = APIRouter(prefix="/import", tags=["imports"], dependencies=[Depends(require_admin)])

# The uploaded file is read in chunks of this size.
_READ_CHUNK = 1024 * 1024
# The multipart envelope (boundary lines, the optional ``format`` field) is not
# part of the file; this margin keeps an exactly-max-sized file uploadable by
# the early Content-Length check, which only rejects clearly oversized bodies.
# The chunked read enforces the exact cap afterwards.
_LENGTH_MARGIN = 64 * 1024


def _invalid(exc: Exception) -> ApiError:
    return ApiError(422, f"Invalid import payload: {exc}", code="validation_error")


def _too_large() -> ApiError:
    return ApiError(
        413,
        f"The uploaded file is larger than {MAX_IMPORT_BYTES} bytes",
        code="payload_too_large",
    )


def _declared_length(request: Request) -> int | None:
    """The ``Content-Length`` header as an int, ``None`` when absent or not a
    number (the transport already rejects those)."""
    raw = request.headers.get("content-length")
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


async def _read_upload(upload: UploadFile) -> bytes:
    """The ``file`` part's bytes, read in bounded chunks: a body larger than
    ``MAX_IMPORT_BYTES`` is rejected before the whole file is buffered."""
    chunks: list[bytes] = []
    buffered = 0
    while chunk := await upload.read(_READ_CHUNK):
        buffered += len(chunk)
        if buffered > MAX_IMPORT_BYTES:
            raise _too_large()
        chunks.append(chunk)
    return b"".join(chunks)


async def _entry_from_multipart(request: Request) -> ImportEntry:
    """One ``ImportEntry`` from a multipart ``file`` part; the format comes
    from the optional ``format`` field or is guessed from the filename."""
    declared_length = _declared_length(request)
    if declared_length is not None and declared_length > MAX_IMPORT_BYTES + _LENGTH_MARGIN:
        # Oversized bodies are rejected before the multipart parser
        # buffers anything.
        raise _too_large()
    form = await request.form()
    upload = form.get("file")
    if not isinstance(upload, UploadFile):
        raise ApiError(422, "multipart requests must carry a 'file' part", code="validation_error")
    raw = await _read_upload(upload)
    if not raw:
        raise ApiError(422, "The uploaded file is empty", code="validation_error")
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ApiError(
            422, "The uploaded file is not valid UTF-8", code="validation_error"
        ) from exc
    declared = form.get("format")
    if isinstance(declared, str) and declared.strip():
        format_name = declared.strip()
    else:
        guessed = service.format_for_filename(upload.filename or "")
        if guessed is None:
            raise ApiError(
                422,
                "Cannot guess the import format from the filename; send a 'format' form field",
                code="validation_error",
            )
        format_name = guessed
    try:
        return ImportEntry(
            format=cast(ImportFormat, format_name), content=content, filename=upload.filename
        )
    except PydanticValidationError as exc:
        raise _invalid(exc) from exc


async def _entry_from_request(request: Request) -> ImportEntry:
    """``ImportEntry`` from a JSON body (``{"format": ..., "content": ...}``)
    or from a multipart file upload."""
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type == "multipart/form-data":
        return await _entry_from_multipart(request)
    try:
        return ImportEntry.model_validate(await request.json())
    except JSONDecodeError as exc:
        raise _invalid(exc) from exc
    except PydanticValidationError as exc:
        raise _invalid(exc) from exc


def _preview(session: Session, entry: ImportEntry, actor: AuthContext) -> ImportPreview:
    return service.preview_payload(service.preview_import(session, entry, actor=actor))


@router.post(
    "/preview", response_model=ImportPreview, summary="Preview an import (nothing is written)"
)
async def preview_import(request: Request, admin: AdminUser, session: DbSession) -> ImportPreview:
    """Parses a file (seven formats) and reports every row: errors, warnings
    and the id of the catalog source already sitting at the same normalized
    URL. No source is created."""
    entry = await _entry_from_request(request)
    return await session.run_sync(_preview, entry, actor=admin)


@router.post("", response_model=ImportResult, summary="Apply a preview")
async def commit_import(
    payload: ImportCommit, admin: AdminUser, session: DbSession
) -> ImportResult:
    """Creates a source for every error-free row of a preview job (the most
    recent one when ``job_id`` is omitted)."""
    return await session.run_sync(service.commit_import, payload, actor=admin)
