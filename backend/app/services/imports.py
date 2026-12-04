"""Bulk imports: URL normalization, duplicate detection, seven stdlib parsers
and the preview / commit flow, plus ``materialize_source`` shared with the
submission review.

A preview never writes a source: parsed rows land in ``ImportJob.stats``
with their per-item errors, warnings and duplicate flag, and only the commit
creates sources (``discovery_origin=import``, ``verification_status=unverified``).

Functions are synchronous (``Session``); the API runs them through
``AsyncSession.run_sync``.
"""

from __future__ import annotations

import csv
import enum
import io
import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import UUID

import yaml
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring as parse_xml
from sqlalchemy import Boolean as SaBoolean
from sqlalchemy import Enum as SaEnum
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.models import (
    Category,
    DiscoveryOrigin,
    ImportJob,
    ImportStatus,
    Source,
    SourceType,
    Tag,
    VerificationStatus,
)
from app.schemas.imports import (
    ImportCommit,
    ImportEntry,
    ImportFormat,
    ImportPreview,
    ImportResult,
)
from app.schemas.imports import ImportPreviewItem as PreviewItem
from app.security.audit import record_audit
from app.security.tokens import AuthContext
from app.services.seeding import slugify
from app.services.sources import unique_slug, write_revision

__all__ = [
    "WRITABLE_FIELDS",
    "commit_import",
    "find_duplicate",
    "format_for_filename",
    "materialize_source",
    "normalize_url",
    "parse_content",
    "preview_import",
    "preview_payload",
]

# --------------------------------------------------------------------------
# URL canonicalization
# --------------------------------------------------------------------------

TRACKING_PARAMS = frozenset({"fbclid", "gclid", "ref"})
DEFAULT_PORTS = {"http": 80, "https": 443}


def normalize_url(url: str) -> str:
    """Canonical form used for duplicate detection: lowercase scheme and
    host, default ports dropped, tracking parameters (``utm_*``, ``fbclid``,
    ``gclid``, ``ref``) removed, remaining query parameters sorted, trailing
    slashes and the fragment dropped. ``www.`` is KEPT (``www.example.com``
    and ``example.com`` may be different sites)."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port
        host = parts.hostname or ""
    except ValueError:  # malformed port, broken IPv6 brackets
        return url.strip()
    scheme = parts.scheme.lower()
    if not scheme or not host:
        return url.strip()
    if port is not None and port == DEFAULT_PORTS.get(scheme):
        port = None
    host_part = f"[{host}]" if ":" in host else host
    userinfo = ""
    if parts.username is not None:
        if parts.password is None:
            userinfo = parts.username
        else:
            userinfo = f"{parts.username}:{parts.password}"
        userinfo += "@"
    netloc = f"{userinfo}{host_part}" + (f":{port}" if port is not None else "")
    pairs = sorted(
        (name, value)
        for name, value in parse_qsl(parts.query, keep_blank_values=True)
        if not _is_tracking_param(name)
    )
    return urlunsplit((scheme, netloc, parts.path.rstrip("/"), urlencode(pairs), ""))


def _is_tracking_param(name: str) -> bool:
    lowered = name.lower()
    return lowered.startswith("utm_") or lowered in TRACKING_PARAMS


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def find_duplicate(session: Session, url: str) -> Source | None:
    """The catalog source whose normalized homepage URL equals the
    normalized ``url``, or ``None``. Candidates are prefiltered on the host
    (the trigram index on ``homepage_url`` keeps that cheap); normalization
    never changes the host, so the filter cannot miss a duplicate."""
    normalized = normalize_url(url)
    host = urlsplit(normalized).hostname or ""
    if not host:
        return None
    candidates = session.scalars(
        select(Source).where(Source.homepage_url.ilike(f"%{_escape_like(host)}%"))
    )
    for source in candidates:
        if normalize_url(source.homepage_url) == normalized:
            return source
    return None


# --------------------------------------------------------------------------
# Field maps (from the Source columns)
# --------------------------------------------------------------------------

# Worker- and API-managed columns never come from an import; ``name`` and
# ``homepage_url`` are handled explicitly by the validation.
_MANAGED_FIELDS = frozenset(
    {
        "id",
        "slug",
        "created_at",
        "updated_at",
        "search_vector",
        "added_by",
        "discovery_origin",
        "verification_status",
        "availability_status",
        "maintenance_status",
        "pricing_status",
        "last_http_check_at",
        "last_functional_check_at",
        "last_pricing_check_at",
        "last_verified_at",
        "last_repository_activity_at",
        "verification_evidence",
        "popularity_score",
        "user_modified",
        "is_archived",
    }
)
WRITABLE_FIELDS = (
    frozenset(column.name for column in Source.__table__.columns)
    - _MANAGED_FIELDS
    - {"name", "homepage_url"}
)
# Informational keys emitted by the exporter: kept in exports, ignored here.
_SILENT_KEYS = frozenset({"slug", "last_verified_at", "date_added", "created_at", "updated_at"})

_ENUM_COLUMNS: dict[str, type[enum.Enum] | None] = {
    column.name: column.type.enum_class
    for column in Source.__table__.columns
    if isinstance(column.type, SaEnum)
}
_BOOL_COLUMNS = frozenset(
    column.name for column in Source.__table__.columns if isinstance(column.type, SaBoolean)
)
_LIST_COLUMNS = frozenset(
    column.name
    for column in Source.__table__.columns
    if isinstance(column.type, JSONB) and column.name in WRITABLE_FIELDS
)
_TRUE = {"true", "1", "yes"}
_FALSE = {"false", "0", "no"}


def _enum_values(enum_cls: type[enum.Enum]) -> set[str]:
    return {member.value for member in enum_cls}


def _coerce_field(key: str, value: Any) -> tuple[Any, str | None]:
    """Validate one import field; returns ``(value, error)``."""
    enum_cls = _ENUM_COLUMNS.get(key)
    if enum_cls is not None:
        if not isinstance(value, str) or value not in _enum_values(enum_cls):
            return None, f"invalid {key}: {value!r}"
        return value, None
    if key in _BOOL_COLUMNS:
        if isinstance(value, bool):
            return value, None
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in _TRUE:
                return True, None
            if lowered in _FALSE:
                return False, None
        return None, f"invalid boolean for {key}: {value!r}"
    if key in _LIST_COLUMNS:
        if not isinstance(value, (list, str)):
            return None, f"invalid list for {key}: {value!r}"
        return _string_list(value), None
    if isinstance(value, str):
        return value, None
    return None, f"invalid value for {key}: {value!r}"


def _string_list(value: Any) -> list[str]:
    """A list of trimmed non-empty strings; a plain string is split on ``;``
    or ``|`` (CSV columns)."""
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [part.strip() for part in re.split(r"[;|]", value) if part.strip()]
    return []


def _is_http_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            return False
        _ = parts.port  # a malformed port raises ValueError
    except ValueError:
        return False
    return True


# --------------------------------------------------------------------------
# Parsers (stdlib only)
# --------------------------------------------------------------------------

Parser = Callable[[str], list[dict[str, Any]]]

_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$")
_LINK_RE = re.compile(r"^\s*[-*+]\s+\[([^\]]+)\]\((https?://[^)\s]+)\)\s*(?:-\s+(.*))?$")
_BOOKMARK_RE = re.compile(r'<a\s[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
_DESCRIPTION_RE = re.compile(r"<dd>\s*(.*)", re.IGNORECASE)

_EXTENSION_FORMATS: dict[str, ImportFormat] = {
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".csv": "csv",
    ".md": "markdown",
    ".markdown": "markdown",
    ".opml": "opml",
    ".xml": "opml",
    ".html": "bookmarks",
    ".htm": "bookmarks",
}


def format_for_filename(filename: str) -> ImportFormat | None:
    """Import format guessed from a filename extension, or ``None``."""
    suffix = Path(filename).suffix.lower()
    return _EXTENSION_FORMATS.get(suffix)


def _entries_from_structured(data: Any, label: str) -> list[Any]:
    if isinstance(data, dict) and isinstance(data.get("sources"), list):
        return list(data["sources"])
    if isinstance(data, list):
        return list(data)
    raise ApiError(
        422,
        f"{label}: expected an array of source objects or an object with a 'sources' array",
        code="import_invalid",
    )


def parse_json(content: str) -> list[dict[str, Any]]:
    """An array of seed-schema source objects (or ``{"sources": [...]}``)."""
    try:
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ApiError(422, f"invalid JSON: {exc}", code="import_invalid") from exc
    return [entry for entry in _entries_from_structured(data, "json") if entry is not None]


def parse_yaml(content: str) -> list[dict[str, Any]]:
    """Same layout as ``json``, written as YAML."""
    try:
        data = yaml.safe_load(content)
    except yaml.YAMLError as exc:
        raise ApiError(422, f"invalid YAML: {exc}", code="import_invalid") from exc
    return [entry for entry in _entries_from_structured(data, "yaml") if entry is not None]


def parse_csv(content: str) -> list[dict[str, Any]]:
    """Columns: name, url, description, categories, tags, pricing_model, ...
    ``categories`` and ``tags`` are ``;`` or ``|`` separated slugs; blank
    rows are skipped; unknown columns are reported by the validation."""
    entries: list[dict[str, Any]] = []
    # Leading blank lines must not become the header row.
    reader = csv.DictReader(io.StringIO(content.strip()))
    for row in reader:
        entry: dict[str, Any] = {}
        for key, value in row.items():
            if not isinstance(key, str) or not isinstance(value, str):
                continue
            key, value = key.strip().lower(), value.strip()
            if key and value:
                entry[key] = value
        if entry:
            entries.append(entry)
    return entries


def parse_markdown(content: str) -> list[dict[str, Any]]:
    """``- [Name](url) - description`` lines; the closest preceding
    ``## Heading`` becomes the entry's category."""
    entries: list[dict[str, Any]] = []
    category: str | None = None
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        heading = _HEADING_RE.match(stripped)
        if heading is not None:
            try:
                category = slugify(heading.group(1))
            except ValueError:
                category = None
            continue
        match = _LINK_RE.match(stripped)
        if match is None:
            continue
        entry: dict[str, Any] = {"name": match.group(1).strip(), "url": match.group(2)}
        if match.group(3) is not None:
            entry["description"] = match.group(3).strip()
        if category is not None:
            entry["categories"] = [category]
        entries.append(entry)
    return entries


def parse_opml(content: str) -> list[dict[str, Any]]:
    """OPML outlines: ``htmlUrl``/``xmlUrl`` leaves, folders as categories.
    Parsed with ``defusedxml`` (imports are untrusted; stdlib ``ElementTree``
    would expand entities, a.k.a. billion laughs)."""
    try:
        root = parse_xml(content)
    except (ET.ParseError, DefusedXmlException) as exc:
        raise ApiError(422, f"invalid OPML/XML: {exc}", code="import_invalid") from exc
    return list(_walk_opml(root, None))


def _walk_opml(element: ET.Element, category: str | None) -> Iterator[dict[str, Any]]:
    for child in element:
        if child.tag != "outline":
            # Container nodes (``<body>``, ``<head>``...) are transparent.
            yield from _walk_opml(child, category)
            continue
        name = (child.get("text") or child.get("title") or "").strip()
        url = (child.get("htmlUrl") or child.get("xmlUrl") or child.get("url") or "").strip()
        if url:
            entry: dict[str, Any] = {"name": name or url, "url": url}
            description = (child.get("description") or "").strip()
            if description:
                entry["description"] = description
            if category is not None:
                entry["categories"] = [category]
            yield entry
        child_category = category
        if name:
            try:
                child_category = slugify(name)
            except ValueError:
                child_category = category
        yield from _walk_opml(child, child_category)


def parse_bookmarks(content: str) -> list[dict[str, Any]]:
    """Netscape bookmark files: ``<DT><A HREF="url">Name</A>`` lines with an
    optional ``<DD>`` description."""
    entries: list[dict[str, Any]] = []
    for line in content.splitlines():
        description = _DESCRIPTION_RE.search(line)
        if description is not None and entries:
            entries[-1].setdefault("description", description.group(1).strip())
            continue
        match = _BOOKMARK_RE.search(line)
        if match is None:
            continue
        url, name = match.group(1).strip(), match.group(2).strip()
        entry: dict[str, Any] = {"name": name or url, "url": url}
        entries.append(entry)
    return entries


def parse_osintframework(content: str) -> list[dict[str, Any]]:
    """Recursive name/children arrays: every node carrying a ``url`` (or
    ``href``) becomes an entry; named branch nodes become its category."""
    try:
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ApiError(422, f"invalid JSON: {exc}", code="import_invalid") from exc
    entries: list[dict[str, Any]] = []
    _walk_tree(data, None, entries)
    return entries


def _walk_tree(node: Any, category: str | None, out: list[dict[str, Any]]) -> None:
    if isinstance(node, list):
        for child in node:
            _walk_tree(child, category, out)
        return
    if not isinstance(node, dict):
        return
    url = node.get("url") or node.get("href") or node.get("link")
    name = node.get("name") or node.get("text") or node.get("title")
    if isinstance(url, str) and url.strip():
        clean_name = name if isinstance(name, str) and name.strip() else url
        entry: dict[str, Any] = {"name": clean_name, "url": url.strip()}
        if category is not None:
            entry["categories"] = [category]
        out.append(entry)
        return
    branch = category
    if isinstance(name, str) and name.strip():
        try:
            branch = slugify(name)
        except ValueError:
            branch = category
    for value in node.values():
        if isinstance(value, (list, dict)):
            _walk_tree(value, branch, out)


_PARSERS: dict[str, Parser] = {
    "json": parse_json,
    "yaml": parse_yaml,
    "csv": parse_csv,
    "markdown": parse_markdown,
    "opml": parse_opml,
    "bookmarks": parse_bookmarks,
    "osintframework": parse_osintframework,
}


def parse_content(format_name: str, content: str) -> list[dict[str, Any]]:
    """Parse ``content`` with the parser of ``format_name``."""
    parser = _PARSERS.get(format_name)
    if parser is None:  # pragma: no cover - the schema validates the format
        raise ApiError(422, f"Unknown import format: {format_name}", code="import_invalid")
    return parser(content)


# --------------------------------------------------------------------------
# Validation and preview
# --------------------------------------------------------------------------


def validate_item(
    session: Session, raw: Any, *, index: int, known_categories: set[str]
) -> dict[str, Any]:
    """One preview item: cleaned ``data`` plus ``errors`` (block the commit),
    ``warnings`` (do not) and ``duplicate_of`` (id of an existing source at
    the same normalized URL)."""
    if not isinstance(raw, Mapping):
        return {
            "index": index,
            "data": {},
            "errors": ["entry is not an object"],
            "warnings": [],
            "duplicate_of": None,
        }
    errors: list[str] = []
    warnings: list[str] = []
    data: dict[str, Any] = {}

    url = str(raw.get("url") or raw.get("homepage_url") or "").strip()
    if not url:
        errors.append("missing url")
    elif len(url) > 2048:
        errors.append("url longer than 2048 characters")
    elif not _is_http_url(url):
        errors.append(f"invalid url: {url[:120]}")
    else:
        data["homepage_url"] = url

    name = str(raw.get("name") or "").strip()
    if not name:
        errors.append("missing name")
    elif len(name) > 255:
        errors.append("name longer than 255 characters")
    else:
        data["name"] = name

    categories: list[str] = []
    for slug in _string_list(raw.get("categories")):
        candidate = slug.lower()
        if candidate in known_categories:
            categories.append(candidate)
        else:
            warnings.append(f"unknown category slug '{slug}' (skipped)")
    data["categories"] = categories

    tags: list[str] = []
    for tag in _string_list(raw.get("tags")):
        try:
            tags.append(slugify(tag))
        except ValueError:
            warnings.append(f"invalid tag '{tag}' (skipped)")
    data["tags"] = tags

    for key, value in raw.items():
        if key in {"url", "homepage_url", "name", "categories", "tags"} or key in _SILENT_KEYS:
            continue
        if key not in WRITABLE_FIELDS:
            warnings.append(f"unknown field '{key}' ignored")
            continue
        coerced, error = _coerce_field(key, value)
        if error is not None:
            errors.append(error)
        else:
            data[key] = coerced

    duplicate_of: str | None = None
    if "homepage_url" in data:
        duplicate = find_duplicate(session, data["homepage_url"])
        if duplicate is not None:
            duplicate_of = str(duplicate.id)
            warnings.append(f"duplicate of source '{duplicate.slug}'")
    return {
        "index": index,
        "data": data,
        "errors": errors,
        "warnings": warnings,
        "duplicate_of": duplicate_of,
    }


def preview_import(session: Session, entry: ImportEntry, *, actor: AuthContext) -> ImportJob:
    """Parse the file and store the items on a preview job; no source is
    written."""
    raw_items = parse_content(entry.format, entry.content)
    known_categories = {str(slug).lower() for slug in session.scalars(select(Category.slug))}
    items: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for index, raw in enumerate(raw_items):
        item = validate_item(session, raw, index=index, known_categories=known_categories)
        url = str(item["data"].get("homepage_url", ""))
        if url and not item["errors"]:
            normalized = normalize_url(url)
            if normalized in seen:
                item["warnings"].append(f"duplicate of item {seen[normalized]} in this import")
            else:
                seen[normalized] = index
        items.append(item)
    counts = {
        "total": len(items),
        "valid": sum(1 for item in items if not item["errors"]),
        "invalid": sum(1 for item in items if item["errors"]),
        "duplicates": sum(1 for item in items if item.get("duplicate_of") is not None),
        "warnings": sum(1 for item in items if item["warnings"]),
    }
    job = ImportJob(
        user_id=actor.user.id,
        format=entry.format,
        filename=entry.filename,
        status=ImportStatus.PREVIEW,
        stats={"items": items, "counts": counts},
    )
    session.add(job)
    session.flush()
    record_audit(
        session,
        "import.preview",
        actor=actor,
        entity_type="import_job",
        entity_id=str(job.id),
        details={"format": entry.format, "total": counts["total"], "valid": counts["valid"]},
    )
    return job


def preview_payload(job: ImportJob) -> ImportPreview:
    """``ImportPreview`` built from a preview job."""
    counts = job.stats.get("counts", {})
    items = [PreviewItem.model_validate(item) for item in job.stats.get("items", [])]
    return ImportPreview(
        job_id=job.id,
        format=cast(ImportFormat, job.format),
        filename=job.filename,
        total=int(counts.get("total", len(items))),
        valid=int(counts.get("valid", 0)),
        duplicates=int(counts.get("duplicates", 0)),
        items=items,
    )


# --------------------------------------------------------------------------
# Commit and source creation
# --------------------------------------------------------------------------


def _job_to_commit(session: Session, job_id: UUID | None) -> ImportJob:
    if job_id is not None:
        job = session.get(ImportJob, job_id)
        if job is None:
            raise ApiError(404, "Import job not found", code="import_job_not_found")
    else:
        job = session.scalars(
            select(ImportJob)
            .where(ImportJob.status == ImportStatus.PREVIEW)
            .order_by(ImportJob.created_at.desc())
        ).first()
        if job is None:
            raise ApiError(404, "No preview to commit", code="import_job_not_found")
    if job.status is not ImportStatus.PREVIEW:
        raise ApiError(409, "Import job is not a pending preview", code="import_job_not_preview")
    return job


def commit_import(
    session: Session, payload: ImportCommit, *, actor: AuthContext, now: datetime | None = None
) -> ImportResult:
    """Apply a preview: create a source for every error-free item. With
    ``skip_duplicates`` the flagged, repeated and newly-duplicate URLs are
    skipped; with ``create_only`` every error-free row is created."""
    now = now or datetime.now(UTC)
    job = _job_to_commit(session, payload.job_id)
    items = list(job.stats.get("items", []))
    created = 0
    skipped = 0
    errors: list[str] = []
    created_urls: set[str] = set()
    for item in items:
        index = int(item.get("index", 0))
        item_errors = [str(error) for error in item.get("errors", [])]
        if item_errors:
            skipped += 1
            errors.extend(f"item {index}: {error}" for error in item_errors)
            continue
        data = dict(item.get("data", {}))
        url = str(data.get("homepage_url", ""))
        duplicate = (
            item.get("duplicate_of") is not None
            or (bool(url) and find_duplicate(session, url) is not None)
            or normalize_url(url) in created_urls
        )
        if duplicate and payload.mode == "skip_duplicates":
            skipped += 1
            continue
        materialize_source(session, data, actor=actor, origin=DiscoveryOrigin.IMPORT)
        created += 1
        if url:
            created_urls.add(normalize_url(url))
    job.status = ImportStatus.COMPLETED
    job.finished_at = now
    stats = dict(job.stats)
    stats["commit"] = {"mode": payload.mode, "created": created, "skipped": skipped}
    job.stats = stats
    session.flush()
    record_audit(
        session,
        "import.commit",
        actor=actor,
        entity_type="import_job",
        entity_id=str(job.id),
        details={"mode": payload.mode, "created": created, "skipped": skipped},
    )
    return ImportResult(job_id=job.id, created=created, skipped=skipped, errors=errors)


def materialize_source(
    session: Session,
    data: Mapping[str, Any],
    *,
    actor: AuthContext | None = None,
    origin: DiscoveryOrigin = DiscoveryOrigin.IMPORT,
) -> Source:
    """Create a source from an import row or an approved submission: unique
    slug derived from the name, categories by slug (unknown slugs were
    warned at preview time and are skipped), missing tags created, an initial
    revision written. Worker-managed statuses stay untouched except
    ``verification_status``, forced to ``unverified``."""
    fields: dict[str, Any] = {}
    for key, value in data.items():
        if key in {"categories", "tags"} or key in _SILENT_KEYS:
            continue
        if key in {"url", "homepage_url"}:
            fields["homepage_url"] = str(value)
            continue
        if key == "name":
            fields["name"] = str(value)
            continue
        if key not in WRITABLE_FIELDS:
            continue
        fields[key] = _materialize_value(key, value)
    if "name" not in fields:
        raise ApiError(422, "missing name", code="validation_error")
    if "homepage_url" not in fields:
        raise ApiError(422, "missing url", code="validation_error")
    # NOT NULL column without a Python-side default: a row that does not carry
    # a type gets the same fallback as ``SourceCreate``.
    fields.setdefault("source_type", SourceType.OTHER)
    source = Source(
        slug=unique_slug(session, str(fields["name"])),
        added_by=actor.user.id if actor is not None else None,
        discovery_origin=origin,
        verification_status=VerificationStatus.UNVERIFIED,
        **fields,
    )
    # In the session before the links are set: a backref event on a pending
    # object leaves the flush half-done (SAWarning, then lost links).
    session.add(source)
    source.categories = _categories_by_slug(session, _string_list(data.get("categories")))
    source.tags = _tags_by_slug(session, _string_list(data.get("tags")))
    session.flush()
    session.refresh(source)
    write_revision(session, source, actor=actor, reason="created")
    return source


def _materialize_value(key: str, value: Any) -> Any:
    enum_cls = _ENUM_COLUMNS.get(key)
    if enum_cls is not None and isinstance(value, str):
        try:
            return enum_cls(value)
        except ValueError:  # pragma: no cover - the preview already validated it
            return value
    return value


def _categories_by_slug(session: Session, slugs: Sequence[str]) -> list[Category]:
    wanted = list(dict.fromkeys(slugs))
    if not wanted:
        return []
    found = session.scalars(select(Category).where(Category.slug.in_(wanted)))
    by_slug = {category.slug: category for category in found}
    return [by_slug[slug] for slug in wanted if slug in by_slug]


def _tags_by_slug(session: Session, slugs: Sequence[str]) -> list[Tag]:
    tags: list[Tag] = []
    seen: set[str] = set()
    for label in slugs:
        text = str(label).strip()
        if not text:
            continue
        try:
            slug = slugify(text)
        except ValueError:
            continue
        if slug in seen:
            continue
        seen.add(slug)
        tag = session.scalars(select(Tag).where(Tag.slug == slug)).first()
        if tag is None:
            tag = Tag(slug=slug, name=text)
            session.add(tag)
        tags.append(tag)
    return tags


def count_sources(session: Session) -> int:
    """Total sources (helper for tests and UI copy)."""
    return int(session.scalar(select(func.count()).select_from(Source)) or 0)
