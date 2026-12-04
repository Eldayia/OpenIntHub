"""Model round-trips (every entity, M2M links, enums, constraints) and the
Alembic migration cycle, all against the scratch PostgreSQL."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from alembic import command
from pydantic import ValidationError
from sqlalchemy import Engine, func, select, text
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.models import (
    ApiToken,
    AuditLog,
    AvailabilityStatus,
    Category,
    CheckType,
    Collection,
    CollectionItem,
    ConfidenceLevel,
    DifficultyLevel,
    DiscoveryOrigin,
    Favorite,
    ImportJob,
    InteractionType,
    JobQueue,
    MaintenanceStatus,
    Notification,
    PersonalNote,
    PricingModel,
    PricingStatus,
    ScheduledJob,
    Source,
    SourceRevision,
    SourceSubmission,
    SourceType,
    SourceVerification,
    SubmissionStatus,
    Tag,
    User,
    UserSettings,
    VerificationStatus,
    Workflow,
    WorkflowStep,
)
from app.schemas import (
    CategoryCreate,
    CollectionRead,
    SourceCreate,
    SourceListItem,
    SourceRead,
    SourceUpdate,
    WorkflowRead,
)
from tests.conftest import alembic_config


def _suffix() -> str:
    return uuid4().hex[:12]


def make_user(db: Session, **overrides: Any) -> User:
    suffix = _suffix()
    fields: dict[str, Any] = {
        "email": f"{suffix}@example.com",
        "username": f"user-{suffix}",
        "display_name": "Test User",
        "password_hash": "argon2$placeholder",
    }
    user = User(**{**fields, **overrides})
    db.add(user)
    db.flush()
    return user


def make_source(db: Session, **overrides: Any) -> Source:
    suffix = _suffix()
    fields: dict[str, Any] = {
        "slug": f"source-{suffix}",
        "name": f"Source {suffix}",
        "homepage_url": f"https://{suffix}.example.com/",
        "source_type": SourceType.WEB_TOOL,
    }
    source = Source(**{**fields, **overrides})
    db.add(source)
    db.flush()
    return source


def test_create_one_of_each_entity(db: Session) -> None:
    user = make_user(db)
    db.add(UserSettings(user=user, preferences={"results_per_page": 50}))

    root = Category(slug=f"root-{_suffix()}", name="Root")
    child = Category(slug=f"child-{_suffix()}", name="Child", parent=root, position=1)
    tag = Tag(slug=f"tag-{_suffix()}", name="Tag")
    source = make_source(
        db,
        categories=[child],
        tags=[tag],
        added_by_user=user,
        verification_status=VerificationStatus.PENDING,
        supported_platforms=["web", "cli"],
    )

    collection = Collection(slug=f"kit-{_suffix()}", name="Kit", owner=user)
    collection.items.append(CollectionItem(source=source, position=0, note="must have"))
    db.add(collection)
    db.add(Favorite(user=user, source=source))
    db.add(PersonalNote(user=user, source=source, title="Note", content="Content"))

    workflow = Workflow(
        slug=f"workflow-{_suffix()}",
        title="Workflow",
        steps=[
            WorkflowStep(position=0, title="Step 1"),
            WorkflowStep(position=1, title="Step 2", tips="be careful"),
        ],
    )
    db.add(workflow)

    db.add(
        SourceSubmission(
            url="https://example.com/",
            name="Example",
            reviewer=user,
            source=source,
            status=SubmissionStatus.APPROVED,
        )
    )
    db.add(
        SourceVerification(
            source=source,
            check_type=CheckType.HTTP,
            status="ok",
            http_status=200,
            redirect_chain=["https://example.com/"],
            tls_info={"valid": True},
        )
    )
    db.add(SourceRevision(source=source, revision=1, data={"name": source.name}))
    db.add(ImportJob(user=user, format="csv", errors=[{"row": 2, "error": "bad"}]))
    db.add(ScheduledJob(job_type="verify_all", schedule_cron="0 3 * * *", config={"all": True}))
    db.add(JobQueue(job_type="verify_source", payload={"source_id": str(source.id)}, priority=10))
    token = ApiToken(user=user, name="cli", token_hash="h" * 64, prefix="abcdefgh", scopes=["read"])
    db.add(token)
    db.add(
        AuditLog(
            user=user,
            token=token,
            action="source.create",
            entity_type="source",
            entity_id=str(source.id),
            details={"id": str(source.id)},
            ip="127.0.0.1",
        )
    )
    db.add(Notification(user=user, kind="verification", title="Done", data={"source": True}))
    db.flush()

    # Tree and M2M links.
    assert root.children == [child]
    assert child.parent is root
    assert source.categories == [child]
    assert source.tags == [tag]
    assert child.sources == [source]
    assert tag.sources == [source]

    # Owned rows and back references.
    assert user.settings.preferences == {"results_per_page": 50}
    assert user.settings.user is user
    assert collection.items[0].source is source
    assert collection.items[0].note == "must have"
    assert collection.owner is user
    assert user.favorites[0].source is source
    assert user.notes[0].title == "Note"
    assert workflow.steps[1].position == 1
    assert workflow.steps[0].workflow is workflow
    assert source.verifications[0].check_type is CheckType.HTTP
    assert source.revisions[0].revision == 1
    assert source.submissions[0].status is SubmissionStatus.APPROVED
    assert user.reviewed_submissions[0].source is source
    assert user.tokens == [token]
    assert user.audit_logs[0].token is token
    assert user.notifications[0].kind == "verification"
    assert source.added_by_user is user

    # Defaults and server-side timestamps.
    assert source.pricing_model is PricingModel.UNKNOWN
    assert source.account_required is None
    assert source.created_at.tzinfo is not None
    assert source.updated_at.tzinfo is not None
    assert source.search_vector is not None
    assert workflow.steps[0].tips == ""
    assert db.scalar(text("select count(*) from collection_items")) == 1


def test_enum_round_trip(db: Session) -> None:
    source = make_source(
        db,
        source_type=SourceType.SELF_HOSTABLE,
        pricing_model=PricingModel.FREEMIUM,
        difficulty_level=DifficultyLevel.ADVANCED,
        interaction_type=InteractionType.CLI,
        availability_status=AvailabilityStatus.DEGRADED,
        maintenance_status=MaintenanceStatus.STALE,
        pricing_status=PricingStatus.PAID_ONLY,
        verification_status=VerificationStatus.VERIFIED,
        discovery_origin=DiscoveryOrigin.HERMES,
        confidence_level=ConfidenceLevel.LOW,
    )
    db.flush()
    db.expire(source)

    assert source.source_type is SourceType.SELF_HOSTABLE
    assert source.pricing_model is PricingModel.FREEMIUM
    assert source.difficulty_level is DifficultyLevel.ADVANCED
    assert source.interaction_type is InteractionType.CLI
    assert source.availability_status is AvailabilityStatus.DEGRADED
    assert source.maintenance_status is MaintenanceStatus.STALE
    assert source.pricing_status is PricingStatus.PAID_ONLY
    assert source.verification_status is VerificationStatus.VERIFIED
    assert source.discovery_origin is DiscoveryOrigin.HERMES
    assert source.confidence_level is ConfidenceLevel.LOW

    # PostgreSQL stores the lowercase values, and members are plain strings.
    row = db.execute(
        text("select source_type, pricing_model, discovery_origin from sources where id = :id"),
        {"id": source.id},
    ).one()
    assert tuple(row) == ("self_hostable", "freemium", "hermes")
    assert str(source.source_type) == "self_hostable"


def test_invalid_enum_string_is_rejected(db: Session) -> None:
    # The savepoint keeps the session usable after the failed flush.
    with pytest.raises(StatementError, match="not_a_type"), db.begin_nested():
        db.add(
            Source(
                slug=f"bad-{_suffix()}",
                name="Bad",
                homepage_url="https://example.com/",
                source_type="not_a_type",
            )
        )
        db.flush()


def test_revision_is_unique_per_source(db: Session) -> None:
    source = make_source(db)
    db.add(SourceRevision(source=source, revision=1, data={"v": 1}))
    db.flush()
    match = "uq_source_revisions_source_id_revision"
    with pytest.raises(IntegrityError, match=match), db.begin_nested():
        db.add(SourceRevision(source=source, revision=1, data={"v": "duplicate"}))
        db.flush()
    assert db.scalar(select(func.count()).select_from(SourceRevision)) == 1
    db.add(SourceRevision(source=source, revision=2, data={"v": 2}))
    db.flush()
    assert [revision.revision for revision in source.revisions] == [1, 2]


def test_search_vector_and_trigram_indexes(db: Session) -> None:
    make_source(db, name="Archives web", description="Machine temporelle du web")
    make_source(db, name="Certificats TLS", description="Transparence des certificats")
    db.flush()

    full_text = text(
        "select name from sources where search_vector @@ websearch_to_tsquery('french', 'archive')"
    )
    assert db.scalars(full_text).all() == ["Archives web"]

    trigram = text(
        "select name from sources where name % :query order by similarity(name, :query) desc"
    )
    assert db.scalars(trigram, {"query": "archive webb"}).all() == ["Archives web"]

    index_defs = db.scalars(
        text(
            "select indexdef from pg_indexes "
            "where tablename = 'sources' and indexdef like '%USING gin%'"
        )
    ).all()
    assert len(index_defs) == 4
    assert any("gin_trgm_ops" in index for index in index_defs)


def test_schemas_build_from_orm_instances(db: Session) -> None:
    user = make_user(db)
    category = Category(slug=f"cat-{_suffix()}", name="Category")
    tag = Tag(slug=f"tag-{_suffix()}", name="Tag")
    source = make_source(db, categories=[category], tags=[tag], added_by_user=user)
    collection = Collection(slug=f"kit-{_suffix()}", name="Kit", owner=user)
    collection.items.append(CollectionItem(source=source))
    db.add(collection)
    workflow = Workflow(slug=f"wf-{_suffix()}", title="Workflow", steps=[WorkflowStep(title="One")])
    db.add(workflow)
    db.flush()

    read = SourceRead.model_validate(source)
    assert read.slug == source.slug
    assert read.source_type is SourceType.WEB_TOOL
    assert [item.slug for item in read.categories] == [category.slug]
    assert [item.slug for item in read.tags] == [tag.slug]
    assert read.added_by == user.id
    assert read.created_at.tzinfo is not None

    item = SourceListItem.model_validate(source)
    assert item.categories[0].slug == category.slug
    assert CollectionRead.model_validate(collection).items[0].source_id == source.id
    assert WorkflowRead.model_validate(workflow).steps[0].title == "One"

    assert SourceUpdate().model_dump(exclude_unset=True) == {}
    assert SourceUpdate(name="New").model_dump(exclude_unset=True) == {"name": "New"}
    with pytest.raises(ValidationError):
        SourceCreate(name="x", homepage_url="ftp://example.com/")
    with pytest.raises(ValidationError):
        SourceCreate.model_validate(
            {"name": "x", "homepage_url": "https://example.com/", "unknown_field": 1}
        )
    with pytest.raises(ValidationError):
        CategoryCreate(slug="Not A Slug", name="x")


def test_migration_round_trip(engine: Engine) -> None:
    config = alembic_config(engine)
    command.downgrade(config, "base")
    with engine.connect() as connection:
        tables = connection.scalars(
            text(
                "select tablename from pg_tables where schemaname = current_schema() "
                "and tablename <> 'alembic_version'"
            )
        ).all()
        enum_types = connection.scalars(
            text("select typname from pg_type where typtype = 'e'")
        ).all()
        extensions = connection.scalars(text("select extname from pg_extension")).all()
    assert tables == []
    assert enum_types == []
    assert "pg_trgm" not in extensions

    command.upgrade(config, "head")
    # Raises AutogenerateDiffsDetected if the models and the database differ.
    command.check(config)
    with engine.connect() as connection:
        tables = connection.scalars(
            text("select tablename from pg_tables where schemaname = current_schema()")
        ).all()
        assert len(tables) == 23  # 22 application tables + alembic_version
        assert "pg_trgm" in connection.scalars(text("select extname from pg_extension")).all()
