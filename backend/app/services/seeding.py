"""Idempotent YAML seed loader.

Loads the reference data into the catalog:

- ``categories.yaml``: a nested tree (roots with ``children``). Categories are
  upserted by slug; ``is_archived`` is never reset to false.
- ``sources/*.yaml``: each file is a list of sources validated against
  ``schema/sources.schema.json`` before anything is written. Sources are
  upserted by slug; a row flagged ``user_modified`` is left untouched;
  ``discovery_origin`` is set to ``seed`` on insert only. ``categories`` are
  leaf category slugs, ``tags`` are tag slugs (missing tags are created).

CLI (run from ``backend/`` after ``alembic upgrade head``)::

    python -m app.services.seeding [--dry-run] [--data-dir DIR] [--database-url URL]

The command prints created/updated/skipped counts (``skipped`` counts rows
left untouched: unchanged rows and sources modified by a user) and exits with
1 when the data does not validate.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import jsonschema
import sqlalchemy as sa
import yaml
from sqlalchemy import DateTime, create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Category, DiscoveryOrigin, Source, Tag

logger = logging.getLogger("openint.seeding")

CATEGORIES_FILE = Path("categories.yaml")
SOURCES_DIR = Path("sources")
SCHEMA_DIR = Path("schema")

# Keys of a source entry that describe links, not columns.
LINK_KEYS = frozenset({"categories", "tags"})

CategoryNode = dict[str, Any]
SourceEntry = tuple[Path, int, dict[str, Any]]


class SeedValidationError(Exception):
    """The YAML data (or its references) is invalid; nothing was written."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


@dataclass
class SeedStats:
    """Counters for one kind of row."""

    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: int = 0

    def line(self, label: str) -> str:
        return (
            f"{label:<10} created={self.created} updated={self.updated} "
            f"skipped={self.skipped} errors={self.errors}"
        )


@dataclass
class SeedReport:
    """Outcome of one run."""

    dry_run: bool
    categories: SeedStats = field(default_factory=SeedStats)
    tags: SeedStats = field(default_factory=SeedStats)
    sources: SeedStats = field(default_factory=SeedStats)
    errors: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        lines = [
            self.categories.line("categories"),
            self.tags.line("tags"),
            self.sources.line("sources"),
        ]
        if self.dry_run:
            lines.append("dry-run: no change was written")
        lines.extend(f"error: {error}" for error in self.errors)
        return "\n".join(lines)


def slugify(text: str) -> str:
    """ASCII lowercase slug: accents stripped, non-alphanumerics -> ``-``."""
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")
    if not slug:
        msg = f"cannot derive a slug from {text!r}"
        raise ValueError(msg)
    return slug


# --------------------------------------------------------------------------
# Loading and validation (no database access)
# --------------------------------------------------------------------------


def _load_yaml(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _load_validator(schema_path: Path) -> jsonschema.Draft202012Validator:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema)


def load_categories(data_dir: Path) -> list[CategoryNode]:
    """Return the (validated) root category nodes."""
    path = data_dir / CATEGORIES_FILE
    validator = _load_validator(data_dir / SCHEMA_DIR / "categories.schema.json")
    roots = _load_yaml(path)
    errors = [f"{path}: {error.message}" for error in validator.iter_errors(roots)]
    if errors:
        raise SeedValidationError(errors)
    if not isinstance(roots, list):  # pragma: no cover - guaranteed by the schema
        msg = f"{path}: expected a list of categories"
        raise SeedValidationError([msg])
    return roots


def load_sources(data_dir: Path) -> list[SourceEntry]:
    """Return ``(path, index, entry)`` for every validated source entry."""
    sources_dir = data_dir / SOURCES_DIR
    validator = _load_validator(data_dir / SCHEMA_DIR / "sources.schema.json")
    entries: list[SourceEntry] = []
    errors: list[str] = []
    for path in sorted(sources_dir.glob("*.y*ml")):
        items = _load_yaml(path)
        file_errors = list(validator.iter_errors(items))
        errors.extend(f"{path.name}: {error.json_path}: {error.message}" for error in file_errors)
        if not file_errors:
            entries.extend((path, index, item) for index, item in enumerate(items))
    if errors:
        raise SeedValidationError(errors)
    return entries


def _walk_categories(
    nodes: Sequence[CategoryNode], parent_slug: str | None = None
) -> Iterator[tuple[CategoryNode, str | None, int]]:
    """Depth-first traversal yielding ``(node, parent_slug, position)``."""
    for index, node in enumerate(nodes):
        yield node, parent_slug, int(node.get("position", index))
        yield from _walk_categories(nodes=node.get("children", []), parent_slug=node["slug"])


# --------------------------------------------------------------------------
# Upserts
# --------------------------------------------------------------------------

_CATEGORY_FIELDS = ("name", "name_en", "description", "icon")


def seed_categories(session: Session, roots: Sequence[CategoryNode]) -> SeedStats:
    """Upsert the category tree by slug."""
    stats = SeedStats()
    by_slug: dict[str, Category] = {
        category.slug: category for category in session.scalars(select(Category))
    }
    for node, parent_slug, position in _walk_categories(roots):
        slug = node["slug"]
        category = by_slug.get(slug)
        values: dict[str, Any] = {key: node.get(key) for key in _CATEGORY_FIELDS}
        values["parent_id"] = by_slug[parent_slug].id if parent_slug else None
        values["position"] = position
        if category is None:
            category = Category(slug=slug, is_archived=bool(node.get("is_archived")), **values)
            session.add(category)
            # Children reference the new id: flush so it is assigned.
            session.flush()
            by_slug[slug] = category
            stats.created += 1
            continue
        if node.get("is_archived"):
            # Archiving is allowed; un-archiving is an admin decision only.
            values["is_archived"] = True
        changed = [key for key, value in values.items() if getattr(category, key) != value]
        if not changed:
            stats.skipped += 1
            continue
        for key in changed:
            setattr(category, key, values[key])
        stats.updated += 1
    return stats


def _enum_columns() -> dict[str, sa.Enum]:
    return {
        column.name: column.type
        for column in Source.__table__.columns
        if isinstance(column.type, sa.Enum)
    }


_ENUM_COLUMNS = _enum_columns()
_DATETIME_COLUMNS = {
    column.name for column in Source.__table__.columns if isinstance(column.type, DateTime)
}


def _coerce(key: str, value: Any, label: str) -> Any:
    """Convert YAML scalars to the Python types of the ``Source`` columns."""
    try:
        if key in _ENUM_COLUMNS and isinstance(value, str):
            enum_cls = _ENUM_COLUMNS[key].enum_class
            if enum_cls is not None:
                return enum_cls(value)
        if key in _DATETIME_COLUMNS and isinstance(value, str):
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        msg = f"{label}: {key}: {exc}"
        raise SeedValidationError([msg]) from exc
    return value


def _source_slug(entry: dict[str, Any]) -> str:
    slug = entry.get("slug")
    return slugify(slug if isinstance(slug, str) and slug else entry["name"])


def seed_sources(session: Session, entries: Sequence[SourceEntry]) -> tuple[SeedStats, SeedStats]:
    """Upsert sources by slug; returns ``(sources stats, tags stats)``."""
    stats, tag_stats = SeedStats(), SeedStats()
    categories = {c.slug: c for c in session.scalars(select(Category))}
    tags = {tag.slug: tag for tag in session.scalars(select(Tag))}
    sources = {source.slug: source for source in session.scalars(select(Source))}

    errors: list[str] = []
    for path, index, entry in entries:
        unknown = [slug for slug in entry.get("categories", []) if slug not in categories]
        if unknown:
            errors.append(f"{path.name}[{index}]: unknown category slug(s) {unknown}")
    if errors:
        raise SeedValidationError(errors)

    for path, index, entry in entries:
        label = f"{path.name}[{index}]"
        slug = _source_slug(entry)
        source = sources.get(slug)
        if source is not None and source.user_modified:
            logger.info("skipping %s: modified by a user", slug)
            stats.skipped += 1
            continue
        values = {
            key: _coerce(key, value, label) for key, value in entry.items() if key not in LINK_KEYS
        }
        if "slug" not in values:
            values["slug"] = slug
        new_categories = [categories[c] for c in entry.get("categories", [])]
        new_tags = []
        for tag_slug in entry.get("tags", []):
            tag = tags.get(tag_slug)
            if tag is None:
                tag = Tag(slug=tag_slug, name=tag_slug)
                session.add(tag)
                tags[tag_slug] = tag
                tag_stats.created += 1
            new_tags.append(tag)

        if source is None:
            source = Source(discovery_origin=DiscoveryOrigin.SEED, **values)
            session.add(source)
            sources[slug] = source
            stats.created += 1
        else:
            unchanged = all(getattr(source, key) == value for key, value in values.items())
            old_categories = {category.slug for category in source.categories}
            old_tags = {tag.slug for tag in source.tags}
            if (
                unchanged
                and old_categories == {category.slug for category in new_categories}
                and old_tags == {tag.slug for tag in new_tags}
            ):
                stats.skipped += 1
                continue
            for key, value in values.items():
                setattr(source, key, value)
            stats.updated += 1
        source.categories = new_categories
        source.tags = new_tags
    return stats, tag_stats


def seed_all(session: Session, data_dir: Path, *, dry_run: bool = False) -> SeedReport:
    """Load every YAML file under ``data_dir`` and upsert it in one transaction.

    With ``dry_run`` the transaction is rolled back once the counters are
    computed. Validation errors are collected before any write and reported
    in ``report.errors``.
    """
    report = SeedReport(dry_run=dry_run)
    try:
        roots = load_categories(data_dir)
        entries = load_sources(data_dir)
    except (SeedValidationError, OSError, yaml.YAMLError, json.JSONDecodeError) as exc:
        report.errors.extend(getattr(exc, "errors", None) or [str(exc)])
        report.categories.errors = report.sources.errors = len(report.errors)
        return report

    # The session is used as-is: a fresh session (CLI) commits for real, a
    # session joined to an outer transaction (tests) only releases its savepoint.
    try:
        report.categories = seed_categories(session, roots)
        report.sources, report.tags = seed_sources(session, entries)
    except SeedValidationError as exc:
        session.rollback()
        report.errors.extend(exc.errors)
        report.sources.errors = len(exc.errors)
        return report
    except Exception:
        session.rollback()
        raise
    if dry_run:
        session.rollback()
    else:
        session.commit()
    return report


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; returns the process exit code."""
    parser = argparse.ArgumentParser(
        prog="python -m app.services.seeding", description="Seed the OpenINT Hub catalog."
    )
    parser.add_argument("--dry-run", action="store_true", help="report changes, write nothing")
    parser.add_argument(
        "--data-dir", type=Path, default=None, help="defaults to OPENINT_DATA_DIR or data/"
    )
    parser.add_argument(
        "--database-url", default=None, help="defaults to DATABASE_URL from the environment"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    settings = get_settings()
    data_dir = args.data_dir or settings.data_dir
    url = args.database_url or settings.database_url

    engine = create_engine(url)
    try:
        with Session(engine) as session:
            report = seed_all(session, data_dir, dry_run=args.dry_run)
    except SQLAlchemyError as exc:
        logger.error("database error (did you run `alembic upgrade head`?): %s", exc)
        return 2
    finally:
        engine.dispose()
    logger.info("%s", report)
    return 1 if report.errors else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
