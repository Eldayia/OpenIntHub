"""Catalog export endpoint (``/export``): a file download."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import DbSession
from app.models import User
from app.schemas.exports import ExportFormat
from app.security.deps import require_scope
from app.security.tokens import AuthContext, Scope
from app.services import exports as service

router = APIRouter(
    prefix="/export",
    tags=["exports"],
    dependencies=[Depends(require_scope(Scope.SOURCES_READ))],
)
ExportUser = Annotated[AuthContext, Depends(require_scope(Scope.SOURCES_READ))]

# (media type, download filename) of every export format.
_EXPORT_MEDIA: dict[str, tuple[str, str]] = {
    "json": ("application/json", "openint-export.json"),
    "yaml": ("application/yaml", "openint-export.yaml"),
    "markdown": ("application/zip", "openint-export.zip"),
}


def _render(
    session: Session,
    user: User,
    fmt: ExportFormat,
    *,
    category_slug: str | None,
    collection_id: UUID | None,
) -> bytes:
    if fmt == "json":
        return service.export_json(
            session, user, category_slug=category_slug, collection_id=collection_id
        ).encode("utf-8")
    if fmt == "yaml":
        return service.export_yaml(
            session, user, category_slug=category_slug, collection_id=collection_id
        ).encode("utf-8")
    return service.export_markdown_zip(
        session, user, category_slug=category_slug, collection_id=collection_id
    )


@router.get("", summary="Download a catalog export")
async def export_catalog(
    session: DbSession,
    context: ExportUser,
    format: ExportFormat = "json",
    collection_id: UUID | None = None,
    category_slug: Annotated[str | None, Query(max_length=160)] = None,
) -> Response:
    """The whole catalog as JSON or YAML (seed-schema shape, import
    round-trip safe) or as a zip of Markdown pages. The optional
    ``category_slug`` / ``collection_id`` filters are mutually exclusive and
    narrow the exported sources; unknown ones answer 404."""
    body = await session.run_sync(
        _render,
        context.user,
        format,
        category_slug=category_slug,
        collection_id=collection_id,
    )
    media_type, filename = _EXPORT_MEDIA[format]
    return Response(
        content=body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
