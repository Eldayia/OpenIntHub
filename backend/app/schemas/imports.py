"""Bulk import payloads: preview a file, then commit it.

A preview never writes a source: the parsed rows are stored on an
``ImportJob`` (``stats['items']``) with their per-item errors, warnings and
duplicate flag, and only ``POST /import`` creates sources.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import InputModel

ImportFormat = Literal["json", "yaml", "csv", "markdown", "opml", "bookmarks", "osintframework"]
ImportMode = Literal["create_only", "skip_duplicates"]

MAX_IMPORT_BYTES = 10 * 1024 * 1024


class ImportEntry(InputModel):
    """One file to preview: ``content`` is its UTF-8 text."""

    format: ImportFormat
    content: str = Field(min_length=1, max_length=MAX_IMPORT_BYTES)
    filename: str | None = Field(default=None, max_length=512)


class ImportPreviewItem(BaseModel):
    """One parsed row. ``data`` is the source in seed-schema shape (slug
    categories and tags, ``homepage_url``); ``errors`` block the commit,
    ``warnings`` do not."""

    index: int
    data: dict[str, Any]
    errors: list[str] = []
    warnings: list[str] = []
    duplicate_of: str | None = Field(
        default=None, description="id of the catalog source already at this URL"
    )


class ImportPreview(BaseModel):
    """Outcome of ``POST /import/preview``; nothing was written."""

    job_id: UUID
    format: ImportFormat
    filename: str | None
    total: int
    valid: int
    duplicates: int
    items: list[ImportPreviewItem]


class ImportCommit(InputModel):
    """Apply a preview job. ``job_id`` omitted means the most recent preview.
    ``skip_duplicates`` leaves every flagged or repeated URL alone;
    ``create_only`` creates every error-free row, duplicates included."""

    job_id: UUID | None = None
    mode: ImportMode = "skip_duplicates"


class ImportResult(BaseModel):
    """Outcome of ``POST /import``."""

    job_id: UUID
    created: int
    skipped: int
    errors: list[str] = []
