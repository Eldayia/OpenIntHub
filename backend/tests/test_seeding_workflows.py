"""Tests for the workflow part of the YAML seed loader (``app.services.seeding``)."""

from __future__ import annotations

import logging
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import Category, DifficultyLevel, Source, Workflow, WorkflowStep
from app.services.seeding import SeedValidationError, load_workflows, main, seed_all, seed_workflows
from tests.conftest import DATA_DIR

WAYBACK_YAML = """\
- name: Wayback Machine
  slug: wayback-machine
  homepage_url: https://archive.org/web/
  source_type: web_tool
  categories: [dns]
"""
CRT_YAML = """\
- name: crt.sh
  slug: crt-sh
  homepage_url: https://crt.sh/
  source_type: web_tool
  categories: [dns]
"""
IMAGE_YAML = """\
slug: verify-an-image
title: Verify an image
title_en: V\u00e9rifier une image
objective: Find the origin, date and place of an image.
prerequisites: Knowing how to save an image from a web page.
difficulty_level: beginner
position: 1
steps:
  - position: 1
    title: Gather the context
    description: Note where and by whom the image was published.
    recommended_sources: [wayback-machine, crt-sh]
    tips: Archive the page right away.
    precautions: The publication date is not the capture date.
  - position: 2
    title: Run a reverse search
    description: Search the image and crops of it in several engines.
    recommended_sources: [crt-sh]
"""
# IMAGE_YAML with its first step rewritten and its second step dropped.
IMAGE_EDITED_YAML = """\
slug: verify-an-image
title: Verify an image
title_en: V\u00e9rifier une image
objective: Find the origin, date and place of an image.
prerequisites: Knowing how to save an image from a web page.
difficulty_level: beginner
position: 1
steps:
  - position: 1
    title: Gather every bit of context
    description: Note where, by whom and when the image was published.
    recommended_sources: [crt-sh]
    tips: Archive the page right away.
    precautions: The publication date is not the capture date.
"""
# The optional keys are omitted: the database defaults apply.
COMPANY_YAML = """\
slug: verify-a-company
title: Verify a company
objective: Collect the public record of a company.
difficulty_level: intermediate
position: 4
steps:
  - position: 1
    title: Get the identifiers
    description: Look up the company registry.
    recommended_sources: [wayback-machine]
  - position: 2
    title: Follow the legal life
    description: Read the official announcements.
"""
UNPUBLISHED_COMPANY_YAML = COMPANY_YAML.replace(
    "position: 4\n", "position: 4\nis_published: false\n"
)
DRAFT_YAML = UNPUBLISHED_COMPANY_YAML.replace("slug: verify-a-company", "slug: verify-a-draft")

EXPECTED_WORKFLOWS = [
    "apprendre-geoint",
    "decouvrir-infrastructure-autorisee",
    "parcours-debutant-osint",
    "veille-cybersecurite",
    "verifier-entreprise-francaise",
    "verifier-une-image",
    "verifier-une-information",
]


def write_sources(data_dir: Path, content: str, name: str = "demo.yaml") -> None:
    (data_dir / "sources" / name).write_text(content, encoding="utf-8")


def write_workflows(data_dir: Path, content: str, name: str = "demo.yaml") -> None:
    (data_dir / "workflows").mkdir(exist_ok=True)
    (data_dir / "workflows" / name).write_text(content, encoding="utf-8")


def count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def step_ids(db: Session, slug: str) -> list[UUID]:
    """Primary keys of the steps of a workflow, by position."""
    return list(
        db.scalars(
            select(WorkflowStep.id)
            .join(Workflow, Workflow.id == WorkflowStep.workflow_id)
            .where(Workflow.slug == slug)
            .order_by(WorkflowStep.position)
        )
    )


def get_workflow(db: Session, slug: str) -> Workflow:
    db.expire_all()  # read the stored rows, not the session's memory of them
    workflow = db.scalar(select(Workflow).where(Workflow.slug == slug))
    assert workflow is not None, f"workflow {slug!r} was not seeded"
    return workflow


# --------------------------------------------------------------------------
# Create, skip, update
# --------------------------------------------------------------------------


def test_seeding_creates_workflows_and_their_steps(db: Session, seed_data_dir: Path) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)
    write_workflows(seed_data_dir, IMAGE_YAML, "image.yaml")
    write_workflows(seed_data_dir, COMPANY_YAML, "company.yaml")

    report = seed_all(db, seed_data_dir)

    assert report.errors == []
    stats = report.workflows
    assert (stats.created, stats.updated, stats.skipped) == (2, 0, 0)
    assert (count(db, Workflow), count(db, WorkflowStep)) == (2, 4)
    assert [
        workflow.slug for workflow in db.scalars(select(Workflow).order_by(Workflow.position))
    ] == ["verify-an-image", "verify-a-company"]

    image = get_workflow(db, "verify-an-image")
    assert image.title == "Verify an image"
    assert image.objective == "Find the origin, date and place of an image."
    assert image.prerequisites == "Knowing how to save an image from a web page."
    assert image.difficulty_level is DifficultyLevel.BEGINNER
    assert (image.is_published, image.position) == (True, 1)

    first, second = image.steps  # ordered by position
    assert (first.position, first.title, first.description) == (
        1,
        "Gather the context",
        "Note where and by whom the image was published.",
    )
    assert (first.tips, first.precautions) == (
        "Archive the page right away.",
        "The publication date is not the capture date.",
    )
    assert first.recommended_source_ids == ["wayback-machine", "crt-sh"]  # slugs, stored as-is
    assert (second.position, second.title, second.recommended_source_ids) == (
        2,
        "Run a reverse search",
        ["crt-sh"],
    )
    assert (second.tips, second.precautions) == ("", "")

    company = get_workflow(db, "verify-a-company")
    assert (company.difficulty_level, company.position) == (DifficultyLevel.INTERMEDIATE, 4)
    assert company.prerequisites == ""  # omitted -> database default
    assert [step.title for step in company.steps] == [
        "Get the identifiers",
        "Follow the legal life",
    ]
    assert company.steps[-1].recommended_source_ids == []


def test_seeding_twice_skips_unchanged_workflows(db: Session, seed_data_dir: Path) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)
    write_workflows(seed_data_dir, IMAGE_YAML, "image.yaml")
    write_workflows(seed_data_dir, COMPANY_YAML, "company.yaml")
    seed_all(db, seed_data_dir)
    ids = step_ids(db, "verify-an-image")

    report = seed_all(db, seed_data_dir)

    assert report.errors == []
    stats = report.workflows
    assert (stats.created, stats.updated, stats.skipped) == (0, 0, 2)
    assert (count(db, Workflow), count(db, WorkflowStep)) == (2, 4)
    assert step_ids(db, "verify-an-image") == ids  # the steps were not rebuilt


def test_seeding_updates_changed_scalar_fields_only(db: Session, seed_data_dir: Path) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)
    write_workflows(seed_data_dir, IMAGE_YAML, "image.yaml")
    seed_all(db, seed_data_dir)
    ids = step_ids(db, "verify-an-image")

    write_workflows(
        seed_data_dir,
        IMAGE_YAML.replace("title: Verify an image\n", "title: Verify any image\n").replace(
            "difficulty_level: beginner", "difficulty_level: advanced"
        ),
        "image.yaml",
    )
    report = seed_all(db, seed_data_dir)

    assert report.errors == []
    stats = report.workflows
    assert (stats.created, stats.updated, stats.skipped) == (0, 1, 0)
    assert step_ids(db, "verify-an-image") == ids  # the steps were left alone
    image = get_workflow(db, "verify-an-image")
    assert (image.title, image.difficulty_level) == ("Verify any image", DifficultyLevel.ADVANCED)


def test_seeding_replaces_the_steps_when_their_content_changes(
    db: Session, seed_data_dir: Path
) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)
    write_workflows(seed_data_dir, IMAGE_YAML, "image.yaml")
    write_workflows(seed_data_dir, COMPANY_YAML, "company.yaml")
    seed_all(db, seed_data_dir)
    image_ids, company_ids = step_ids(db, "verify-an-image"), step_ids(db, "verify-a-company")

    write_workflows(seed_data_dir, IMAGE_EDITED_YAML, "image.yaml")
    report = seed_all(db, seed_data_dir)

    assert report.errors == []
    assert (report.workflows.updated, report.workflows.skipped) == (1, 1)
    assert count(db, WorkflowStep) == 3  # was 4: the dropped step is gone
    new_ids = step_ids(db, "verify-an-image")
    assert len(new_ids) == 1 and not set(new_ids) & set(image_ids)  # rebuilt, not edited in place
    assert step_ids(db, "verify-a-company") == company_ids  # the other workflow is untouched
    [only] = get_workflow(db, "verify-an-image").steps
    assert (only.position, only.title, only.description) == (
        1,
        "Gather every bit of context",
        "Note where, by whom and when the image was published.",
    )
    assert only.recommended_source_ids == ["crt-sh"]


def test_unpublished_workflows_are_never_published_again(db: Session, seed_data_dir: Path) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)
    write_workflows(seed_data_dir, IMAGE_YAML, "image.yaml")
    write_workflows(seed_data_dir, COMPANY_YAML, "company.yaml")
    write_workflows(seed_data_dir, DRAFT_YAML, "draft.yaml")
    assert seed_all(db, seed_data_dir).workflows.created == 3
    assert get_workflow(db, "verify-a-draft").is_published is False  # the data says so
    image = get_workflow(db, "verify-an-image")
    image.is_published = False  # unpublished by the admin
    db.flush()

    # Neither silence nor an explicit ``is_published: true`` undoes that choice.
    write_workflows(
        seed_data_dir,
        IMAGE_YAML.replace("position: 1\nsteps:", "position: 1\nis_published: true\nsteps:"),
        "image.yaml",
    )
    report = seed_all(db, seed_data_dir)

    assert report.errors == []
    assert (report.workflows.updated, report.workflows.skipped) == (0, 3)
    assert get_workflow(db, "verify-an-image").is_published is False

    # But the data may unpublish a workflow.
    write_workflows(seed_data_dir, UNPUBLISHED_COMPANY_YAML, "company.yaml")
    report = seed_all(db, seed_data_dir)

    assert report.errors == []
    assert (report.workflows.updated, report.workflows.skipped) == (1, 2)
    assert get_workflow(db, "verify-a-company").is_published is False


# --------------------------------------------------------------------------
# Validation and references
# --------------------------------------------------------------------------


def test_title_en_is_accepted_but_not_loaded(db: Session, seed_data_dir: Path) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)
    write_workflows(seed_data_dir, IMAGE_YAML)

    [(path, index, entry)] = load_workflows(seed_data_dir)

    assert (path.name, index, entry["slug"]) == ("demo.yaml", 0, "verify-an-image")
    assert entry["title_en"] == "V\u00e9rifier une image"  # kept in the file, for its readers
    assert "title_en" not in Workflow.__table__.columns  # and in no column

    report = seed_all(db, seed_data_dir)

    assert report.errors == []
    assert report.workflows.created == 1
    assert get_workflow(db, "verify-an-image").title == "Verify an image"


def test_seed_workflows_rejects_unknown_sources(db: Session, seed_data_dir: Path) -> None:
    """A direct call on an empty catalog: every reference is unknown."""
    write_workflows(seed_data_dir, IMAGE_YAML, "image.yaml")

    with pytest.raises(SeedValidationError) as excinfo:
        seed_workflows(db, load_workflows(seed_data_dir))

    assert excinfo.value.errors == [
        "image.yaml[0]: unknown source slug(s) ['crt-sh', 'wayback-machine']"
    ]
    assert count(db, Workflow) == 0


def test_unknown_recommended_source_writes_nothing(db: Session, seed_data_dir: Path) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)
    write_workflows(seed_data_dir, COMPANY_YAML, "company.yaml")  # valid on its own
    write_workflows(
        seed_data_dir,
        IMAGE_YAML.replace("recommended_sources: [crt-sh]", "recommended_sources: [ghost, nope]"),
        "image.yaml",
    )

    report = seed_all(db, seed_data_dir)

    assert report.errors == ["image.yaml[0]: unknown source slug(s) ['ghost', 'nope']"]
    assert report.workflows.errors == 1
    db.expire_all()
    assert (count(db, Category), count(db, Source)) == (0, 0)  # rolled back with the rest
    assert (count(db, Workflow), count(db, WorkflowStep)) == (0, 0)


def test_unknown_recommended_source_fails_the_cli(
    db: Session, seed_data_dir: Path, database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)
    write_workflows(
        seed_data_dir,
        IMAGE_YAML.replace("recommended_sources: [crt-sh]", "recommended_sources: [ghost, nope]"),
        "image.yaml",
    )
    caplog.set_level(logging.INFO)

    exit_code = main(
        ["--dry-run", "--data-dir", str(seed_data_dir), "--database-url", database_url]
    )

    assert exit_code == 1
    assert "image.yaml[0]: unknown source slug(s) ['ghost', 'nope']" in caplog.text
    assert (count(db, Category), count(db, Source), count(db, Workflow)) == (0, 0, 0)


def test_recommended_sources_are_checked_against_the_catalog_rows(
    db: Session, seed_data_dir: Path
) -> None:
    """References resolve against the ``sources`` table, not the YAML: a source
    dropped from the seed data keeps its row and still satisfies them."""
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)
    write_workflows(seed_data_dir, IMAGE_YAML, "image.yaml")
    assert seed_all(db, seed_data_dir).errors == []

    write_sources(seed_data_dir, WAYBACK_YAML)  # crt.sh leaves the seed data
    report = seed_all(db, seed_data_dir)

    assert report.errors == []
    assert report.workflows.skipped == 1
    db.execute(delete(Source).where(Source.slug == "crt-sh"))  # the row itself goes
    report = seed_all(db, seed_data_dir)

    assert report.errors == ["image.yaml[0]: unknown source slug(s) ['crt-sh']"]


def test_invalid_workflows_fail_validation_with_non_zero_exit(
    db: Session, seed_data_dir: Path, database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)
    write_workflows(
        seed_data_dir,
        "slug: no-steps\ntitle: No steps\nobjective: Nothing to do.\nsteps: []\n",
        "empty.yaml",
    )
    write_workflows(
        seed_data_dir,
        COMPANY_YAML.replace("position: 4\n", "position: 4\nlanguage: fr\n").replace(
            "[wayback-machine]", "[Wayback_Machine]"
        ),
        "company.yaml",
    )
    caplog.set_level(logging.INFO)

    exit_code = main(
        ["--dry-run", "--data-dir", str(seed_data_dir), "--database-url", database_url]
    )

    assert exit_code == 1
    assert "empty.yaml: $.steps: [] should be non-empty" in caplog.text
    assert (
        "company.yaml: $: Additional properties are not allowed ('language' was unexpected)"
        in caplog.text
    )
    assert "company.yaml: $.steps[0].recommended_sources[0]" in caplog.text
    assert "'Wayback_Machine' does not match" in caplog.text
    assert (count(db, Category), count(db, Source), count(db, Workflow)) == (0, 0, 0)


def test_dry_run_writes_nothing(db: Session, seed_data_dir: Path) -> None:
    write_sources(seed_data_dir, WAYBACK_YAML + CRT_YAML)
    write_workflows(seed_data_dir, IMAGE_YAML, "image.yaml")

    report = seed_all(db, seed_data_dir, dry_run=True)

    assert report.errors == []
    assert str(report).splitlines() == [
        "categories created=139 updated=0 skipped=0 errors=0",
        "tags       created=0 updated=0 skipped=0 errors=0",
        "sources    created=2 updated=0 skipped=0 errors=0",
        "workflows  created=1 updated=0 skipped=0 errors=0",
        "dry-run: no change was written",
    ]
    db.expire_all()
    assert (count(db, Category), count(db, Source)) == (0, 0)
    assert (count(db, Workflow), count(db, WorkflowStep)) == (0, 0)


# --------------------------------------------------------------------------
# Repository data
# --------------------------------------------------------------------------


def test_repository_workflows_seed_end_to_end(db: Session) -> None:
    """The real data seeds without errors: every ``recommended_sources`` slug
    of ``data/workflows`` is a source of ``data/sources``."""
    entries = load_workflows(DATA_DIR)

    assert [entry["slug"] for _, _, entry in entries] == EXPECTED_WORKFLOWS

    report = seed_all(db, DATA_DIR)

    assert report.errors == []
    assert report.workflows.created == len(EXPECTED_WORKFLOWS)
    assert count(db, Workflow) == len(EXPECTED_WORKFLOWS)
    assert count(db, WorkflowStep) == sum(len(entry["steps"]) for _, _, entry in entries)
    image = get_workflow(db, "verifier-une-image")
    assert image.difficulty_level is DifficultyLevel.BEGINNER
    assert [step.position for step in image.steps] == [1, 2, 3, 4, 5]
    assert image.steps[1].recommended_source_ids == ["google-lens", "tineye", "bing-visual-search"]
