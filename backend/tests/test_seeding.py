"""Tests for the idempotent YAML seed loader (``app.services.seeding``)."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import Engine, create_engine, func, select, text
from sqlalchemy.orm import Session

from app.models import Category, DiscoveryOrigin, Source, Tag
from app.services.seeding import load_categories, main, seed_all, seed_categories, slugify
from tests.conftest import DATA_DIR, alembic_config

WAYBACK_YAML = """\
- name: Wayback Machine
  slug: wayback-machine
  description: Machine temporelle du web.
  homepage_url: https://archive.org/web/
  source_type: web_tool
  pricing_model: free
  categories: [archives-web, historique-modifications]
  tags: [archives, gratuit]
"""
CRT_YAML = """\
- name: crt.sh
  homepage_url: https://crt.sh/
  source_type: web_tool
  categories: [certificats-tls]
  tags: [tls]
"""

EXPECTED_ROOTS = [
    "recherche-generale",
    "identite-numerique",
    "reseaux-sociaux",
    "domaines-infrastructure",
    "images-videos",
    "geoint",
    "transport",
    "entreprises-organisations",
    "archives-preservation",
    "cybersecurite-threat-intel",
    "documents-fichiers",
    "open-data",
    "medias-fact-checking",
    "outils-osint",
    "apprentissage",
    "opsec-vie-privee",
]


def write_sources(data_dir: Path, content: str, name: str = "demo.yaml") -> None:
    (data_dir / "sources" / name).write_text(content, encoding="utf-8")


def count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def test_repository_categories_yaml_matches_the_taxonomy(db: Session) -> None:
    roots = load_categories(DATA_DIR)
    assert [root["slug"] for root in roots] == EXPECTED_ROOTS

    report = seed_categories(db, roots)

    assert report.created == 139  # 16 roots + 123 sub-categories
    assert report.errors == 0
    assert count(db, Category) == 139
    roots_in_db = db.scalars(
        select(Category).where(Category.parent_id.is_(None)).order_by(Category.position)
    ).all()
    assert [category.slug for category in roots_in_db] == EXPECTED_ROOTS
    children = db.scalars(select(Category).where(Category.parent_id.is_not(None))).all()
    assert len(children) == 123
    assert all(child.parent is not None and child.name for child in children)
    assert {"metadonnees-images", "metadonnees-documents"} <= {c.slug for c in children}


def test_seeding_twice_creates_nothing_the_second_time(db: Session, seed_data_dir: Path) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)

    first = seed_all(db, seed_data_dir)
    assert first.errors == []
    assert (first.categories.created, first.sources.created, first.tags.created) == (139, 2, 3)

    second = seed_all(db, seed_data_dir)
    assert second.errors == []
    assert (second.categories.created, second.sources.created, second.tags.created) == (0, 0, 0)
    assert second.sources.skipped == 2
    assert (count(db, Category), count(db, Source), count(db, Tag)) == (139, 2, 3)

    # "crt.sh" has no slug: it is derived from the name.
    crt = db.scalar(select(Source).where(Source.slug == "crt-sh"))
    assert crt is not None
    assert crt.name == "crt.sh"
    assert crt.discovery_origin is DiscoveryOrigin.SEED
    assert crt.pricing_model == "unknown"  # model default
    assert [category.slug for category in crt.categories] == ["certificats-tls"]
    assert [tag.slug for tag in crt.tags] == ["tls"]

    wayback = db.scalar(select(Source).where(Source.slug == "wayback-machine"))
    assert wayback is not None
    assert wayback.discovery_origin is DiscoveryOrigin.SEED
    assert [tag.slug for tag in wayback.tags] == ["archives", "gratuit"]


def test_seeding_updates_changed_data(db: Session, seed_data_dir: Path) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML, "wayback.yaml")
    write_sources(seed_data_dir, CRT_YAML, "crt.yaml")
    seed_all(db, seed_data_dir)

    write_sources(seed_data_dir, WAYBACK_YAML.replace("gratuit", "free-tier"), "wayback.yaml")
    # Keep the slug stable while the name changes (the slug is derived otherwise).
    write_sources(
        seed_data_dir,
        CRT_YAML.replace(
            "- name: crt.sh\n", "- name: crt.sh (certificate search)\n  slug: crt-sh\n"
        ),
        "crt.yaml",
    )
    report = seed_all(db, seed_data_dir)

    assert report.errors == []
    assert (report.sources.created, report.sources.updated, report.sources.skipped) == (0, 2, 0)
    assert report.tags.created == 1  # "free-tier" did not exist
    assert (count(db, Source), count(db, Tag)) == (2, 4)
    crt = db.scalar(select(Source).where(Source.slug == "crt-sh"))
    assert crt is not None
    assert crt.name == "crt.sh (certificate search)"
    assert crt.discovery_origin is DiscoveryOrigin.SEED  # never reset on update
    wayback = db.scalar(select(Source).where(Source.slug == "wayback-machine"))
    assert wayback is not None
    assert [tag.slug for tag in wayback.tags] == ["archives", "free-tier"]


def test_user_modified_sources_are_skipped(db: Session, seed_data_dir: Path) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)
    seed_all(db, seed_data_dir)
    wayback = db.scalar(select(Source).where(Source.slug == "wayback-machine"))
    assert wayback is not None
    wayback.user_modified = True
    wayback.name = "Edited by the admin"
    db.flush()

    write_sources(
        seed_data_dir,
        WAYBACK_YAML.replace("Machine temporelle", "Time machine")
        + CRT_YAML.replace("crt.sh/", "crt.sh/?q="),
    )
    report = seed_all(db, seed_data_dir)

    assert report.errors == []
    assert (report.sources.skipped, report.sources.updated) == (1, 1)  # only crt.sh refreshed
    db.flush()
    assert wayback.name == "Edited by the admin"
    assert wayback.description == "Machine temporelle du web."
    crt = db.scalar(select(Source).where(Source.slug == "crt-sh"))
    assert crt is not None
    assert crt.homepage_url == "https://crt.sh/?q="


def test_archived_categories_are_never_unarchived(db: Session, seed_data_dir: Path) -> None:
    seed_all(db, seed_data_dir)
    category = db.scalar(select(Category).where(Category.slug == "reddit"))
    assert category is not None
    category.is_archived = True
    db.flush()

    report = seed_all(db, seed_data_dir)
    assert report.errors == []
    db.flush()
    assert category.is_archived is True


def test_dry_run_writes_nothing(db: Session, seed_data_dir: Path) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)

    report = seed_all(db, seed_data_dir, dry_run=True)

    assert report.errors == []
    assert (report.categories.created, report.sources.created, report.tags.created) == (139, 2, 3)
    db.expire_all()
    assert (count(db, Category), count(db, Source), count(db, Tag)) == (0, 0, 0)


def test_invalid_sources_fail_validation_with_non_zero_exit(
    db: Session, seed_data_dir: Path, database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    write_sources(seed_data_dir, "- name: Missing url\n  categories: [dns]\n")
    write_sources(
        seed_data_dir,
        "- name: Bad type\n  homepage_url: https://example.com\n"
        "  source_type: portal\n  categories: [dns]\n",
        "other.yaml",
    )
    caplog.set_level(logging.INFO)

    exit_code = main(
        ["--dry-run", "--data-dir", str(seed_data_dir), "--database-url", database_url]
    )

    assert exit_code == 1
    assert "demo.yaml" in caplog.text and "homepage_url" in caplog.text
    assert "other.yaml" in caplog.text and "'portal' is not one of" in caplog.text
    assert (count(db, Category), count(db, Source)) == (0, 0)


def test_unknown_category_reference_rolls_everything_back(
    db: Session, seed_data_dir: Path, database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML)
    write_sources(
        seed_data_dir,
        "- name: Ghost\n  homepage_url: https://x.example\n  categories: [nope]\n",
        "ghost.yaml",
    )
    caplog.set_level(logging.INFO)

    exit_code = main(
        ["--dry-run", "--data-dir", str(seed_data_dir), "--database-url", database_url]
    )

    assert exit_code == 1
    assert "ghost.yaml" in caplog.text and "unknown category slug(s) ['nope']" in caplog.text
    assert (count(db, Category), count(db, Source)) == (0, 0)


def test_cli_commits_on_a_fresh_database(
    seed_data_dir: Path, database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    """The real CLI path (own engine, real commits), on a second database."""
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)
    caplog.set_level(logging.INFO)
    cli_url = database_url.rsplit("/", 1)[0] + "/cli_test"

    admin = create_engine(database_url)
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text("drop database if exists cli_test"))
        connection.execute(text("create database cli_test"))
    try:
        # Before the migration the tables are missing: exit code 2, with a hint.
        args = ["--data-dir", str(seed_data_dir), "--database-url", cli_url]
        assert main([*args, "--dry-run"]) == 2
        assert "alembic upgrade head" in caplog.text

        scratch = create_engine(cli_url)
        command.upgrade(alembic_config(scratch), "head")
        try:
            caplog.clear()
            assert main(args) == 0
            assert "categories created=139" in caplog.text
            assert "sources    created=2 updated=0" in caplog.text
            with scratch.connect() as connection:
                counts = (
                    connection.scalar(text("select count(*) from categories")),
                    connection.scalar(text("select count(*) from sources")),
                    connection.scalar(text("select count(*) from tags")),
                )
            assert counts == (139, 2, 3)

            caplog.clear()
            assert main(args) == 0
            assert "categories created=0 updated=0 skipped=139" in caplog.text
            assert "sources    created=0 updated=0 skipped=2" in caplog.text
        finally:
            scratch.dispose()
    finally:
        with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.execute(text("drop database if exists cli_test"))
        admin.dispose()


def test_slugify() -> None:
    assert slugify("Wayback Machine") == "wayback-machine"
    assert slugify("crt.sh") == "crt-sh"
    assert slugify("Recherche g\u00e9n\u00e9rale (OSINT)") == "recherche-generale-osint"
    assert slugify("  Multiple   --  dashes  ") == "multiple-dashes"


def test_engine_fixture_is_migrated(engine: Engine) -> None:
    with engine.connect() as connection:
        assert connection.scalar(text("select version_num from alembic_version")) == "0001"
