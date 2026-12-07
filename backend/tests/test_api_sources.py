"""Source endpoints: CRUD, filters, pagination, sorting, revisions, revert,
archive and verification jobs."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    JobQueue,
    JobStatus,
    MaintenanceStatus,
    PricingStatus,
    Source,
    SourceRevision,
)
from tests.conftest import (
    ADMIN_EMAIL,
    API,
    admin_session,
    bearer_session,
    create_app,
    csrf_headers,
    mint_token,
)

SOURCES = f"{API}/sources"


def payload(name: str, **overrides: Any) -> dict[str, Any]:
    slug = name.lower().replace(" ", "-")
    return {
        "name": name,
        "homepage_url": f"https://{slug}.example.com/",
        "description": f"{name} description",
        **overrides,
    }


def create_source(client: TestClient, name: str, **overrides: Any) -> dict[str, Any]:
    response = client.post(SOURCES, json=payload(name, **overrides), headers=csrf_headers(client))
    assert response.status_code == 201, response.text
    return dict(response.json())


def set_columns(engine: Engine, source_id: UUID, **values: Any) -> None:
    """Worker-managed columns are not part of the API payloads: set them directly."""
    with engine.begin() as connection:
        connection.execute(update(Source).where(Source.id == source_id).values(**values))


def names(client: TestClient, **params: Any) -> list[str]:
    response = client.get(SOURCES, params=params)
    assert response.status_code == 200, response.text
    return [item["name"] for item in response.json()["items"]]


def create_category(
    client: TestClient, slug: str, name: str, parent_id: str | None = None
) -> dict[str, Any]:
    body: dict[str, Any] = {"slug": slug, "name": name}
    if parent_id is not None:
        body["parent_id"] = parent_id
    response = client.post(f"{API}/categories", json=body, headers=csrf_headers(client))
    assert response.status_code == 201, response.text
    return dict(response.json())


# --------------------------------------------------------------------------
# CRUD
# --------------------------------------------------------------------------


def test_create_derives_a_unique_slug_and_writes_the_first_revision(
    admin_client: TestClient, engine: Engine
) -> None:
    created = create_source(admin_client, "Some Tool", open_source=True)
    assert created["slug"] == "some-tool"
    assert created["user_modified"] is False
    assert created["discovery_origin"] == "manual"
    assert created["open_source"] is True
    with Session(engine) as session:
        admin_id = session.scalar(select(Source.added_by).where(Source.slug == "some-tool"))
    assert created["added_by"] == str(admin_id)

    history = admin_client.get(f"{SOURCES}/{created['id']}/history").json()
    assert [revision["revision"] for revision in history] == [1]
    assert history[0]["changed_by"] == ADMIN_EMAIL
    assert history[0]["change_reason"] == "created"
    assert history[0]["data"]["name"] == "Some Tool"
    assert history[0]["data"]["categories"] == []

    second = create_source(admin_client, "Some Tool")
    third = create_source(admin_client, "Some Tool")
    assert (second["slug"], third["slug"]) == ("some-tool-2", "some-tool-3")
    assert second["id"] != created["id"]


def test_get_returns_the_complete_source(admin_client: TestClient) -> None:
    category = create_category(admin_client, "dns", "DNS")
    tag = admin_client.post(
        f"{API}/tags", json={"name": "network"}, headers=csrf_headers(admin_client)
    )
    assert tag.status_code == 201
    created = create_source(
        admin_client, "Full", category_ids=[category["id"]], tag_ids=[tag.json()["id"]]
    )
    fetched = admin_client.get(f"{SOURCES}/{created['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == created
    assert [item["slug"] for item in fetched.json()["categories"]] == ["dns"]
    assert [item["slug"] for item in fetched.json()["tags"]] == ["network"]


def test_patch_updates_fields_flags_user_modified_and_snapshots_a_revision(
    admin_client: TestClient, engine: Engine
) -> None:
    created = create_source(admin_client, "Before", pricing_model="freemium")
    response = admin_client.patch(
        f"{SOURCES}/{created['id']}",
        json={"description": "Changed", "pricing_model": "paid", "open_source": False},
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["description"] == "Changed"
    assert updated["pricing_model"] == "paid"
    assert updated["open_source"] is False
    assert updated["user_modified"] is True
    assert updated["slug"] == created["slug"]  # the slug is stable
    assert updated["name"] == "Before"  # only the provided fields changed

    history = admin_client.get(f"{SOURCES}/{created['id']}/history").json()
    assert [revision["revision"] for revision in history] == [2, 1]
    assert history[0]["data"]["description"] == "Changed"
    assert history[1]["data"]["description"] == "Before description"
    with Session(engine) as session:
        revision = session.get(SourceRevision, UUID(history[0]["id"]))
        assert revision is not None and revision.changed_by == ADMIN_EMAIL
        audit = session.scalars(select(AuditLog).where(AuditLog.action == "source.update")).all()
    assert len(audit) == 1
    assert audit[0].entity_id == created["id"]
    assert audit[0].details == {"fields": ["description", "open_source", "pricing_model"]}

    empty = admin_client.patch(
        f"{SOURCES}/{created['id']}", json={}, headers=csrf_headers(admin_client)
    )
    assert empty.status_code == 200
    assert len(admin_client.get(f"{SOURCES}/{created['id']}/history").json()) == 2


def test_patch_can_clear_nullable_fields_and_replace_links(admin_client: TestClient) -> None:
    category = create_category(admin_client, "dns", "DNS")
    other = create_category(admin_client, "whois", "Whois")
    created = create_source(
        admin_client,
        "Links",
        canonical_url="https://old.example.com/",
        category_ids=[category["id"]],
    )
    response = admin_client.patch(
        f"{SOURCES}/{created['id']}",
        json={"canonical_url": None, "category_ids": [other["id"]]},
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 200, response.text
    assert response.json()["canonical_url"] is None
    assert [item["slug"] for item in response.json()["categories"]] == ["whois"]


def test_patch_rejects_null_required_fields_and_unknown_links(admin_client: TestClient) -> None:
    created = create_source(admin_client, "Validations")
    url = f"{SOURCES}/{created['id']}"
    null_name = admin_client.patch(url, json={"name": None}, headers=csrf_headers(admin_client))
    assert null_name.status_code == 422
    assert null_name.json()["code"] == "validation_error"
    unknown_category = admin_client.patch(
        url, json={"category_ids": [str(uuid4())]}, headers=csrf_headers(admin_client)
    )
    assert unknown_category.status_code == 422
    assert unknown_category.json()["code"] == "unknown_category"
    unknown_tag = admin_client.patch(
        url, json={"tag_ids": [str(uuid4())]}, headers=csrf_headers(admin_client)
    )
    assert unknown_tag.status_code == 422
    assert unknown_tag.json()["code"] == "unknown_tag"
    bad_url = admin_client.patch(
        url, json={"homepage_url": "ftp://x"}, headers=csrf_headers(admin_client)
    )
    assert bad_url.status_code == 422
    assert admin_client.get(url).json()["name"] == "Validations"


def test_patch_accepts_the_status_axes_the_edit_form_sends(
    admin_client: TestClient, engine: Engine
) -> None:
    created = create_source(admin_client, "Statuses")
    body = {
        "description": "Edited by hand",
        "availability_status": "degraded",
        "maintenance_status": "stale",
        "verification_status": "verified",
        "pricing_status": "free_confirmed",
    }
    response = admin_client.patch(
        f"{SOURCES}/{created['id']}", json=body, headers=csrf_headers(admin_client)
    )
    assert response.status_code == 200, response.text
    fetched = admin_client.get(f"{SOURCES}/{created['id']}").json()
    assert {key: fetched[key] for key in body} == body
    assert fetched["is_archived"] is False

    history = admin_client.get(f"{SOURCES}/{created['id']}/history").json()
    assert [revision["revision"] for revision in history] == [2, 1]
    assert {key: history[0]["data"][key] for key in body} == body
    with Session(engine) as session:
        audit = session.scalars(select(AuditLog).where(AuditLog.action == "source.update")).all()
    assert len(audit) == 1
    assert audit[0].entity_id == created["id"]
    assert audit[0].details == {"fields": sorted(body)}


def test_patch_with_only_the_status_axes_is_accepted(admin_client: TestClient) -> None:
    created = create_source(admin_client, "Only Statuses")
    statuses = {
        "availability_status": "restricted",
        "maintenance_status": "maintained",
        "verification_status": "pending",
        "pricing_status": "unknown",
    }
    response = admin_client.patch(
        f"{SOURCES}/{created['id']}", json=statuses, headers=csrf_headers(admin_client)
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert {key: updated[key] for key in statuses} == statuses
    assert updated["name"] == created["name"]  # only the provided fields changed
    assert len(admin_client.get(f"{SOURCES}/{created['id']}/history").json()) == 2


def test_patch_archiving_through_maintenance_status_sets_is_archived(
    admin_client: TestClient, engine: Engine
) -> None:
    created = create_source(admin_client, "To Retire")
    response = admin_client.patch(
        f"{SOURCES}/{created['id']}",
        json={"maintenance_status": "archived"},
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 200, response.text
    assert response.json()["is_archived"] is True
    assert response.json()["maintenance_status"] == "archived"
    assert names(admin_client) == []
    assert names(admin_client, is_archived="true") == ["To Retire"]

    # The other direction still holds: un-archiving restores a neutral status.
    restored = admin_client.patch(
        f"{SOURCES}/{created['id']}",
        json={"is_archived": False},
        headers=csrf_headers(admin_client),
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["maintenance_status"] == "unknown"

    with Session(engine) as session:
        audit = session.scalars(
            select(AuditLog)
            .where(AuditLog.entity_id == created["id"])
            .order_by(AuditLog.created_at)
        ).all()
    assert [(entry.action, entry.details) for entry in audit] == [
        ("source.create", {"slug": "to-retire", "name": "To Retire"}),
        ("source.archive", {"fields": ["is_archived", "maintenance_status"]}),
        ("source.unarchive", {"fields": ["is_archived"]}),
    ]


def test_patch_rejects_an_invalid_status_value(admin_client: TestClient) -> None:
    created = create_source(admin_client, "Bad Status")
    response = admin_client.patch(
        f"{SOURCES}/{created['id']}",
        json={"maintenance_status": "deleted"},
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 422
    fetched = admin_client.get(f"{SOURCES}/{created['id']}").json()
    assert fetched["maintenance_status"] == "unknown"
    assert fetched["user_modified"] is False


def test_patch_resending_the_current_values_is_a_noop(
    admin_client: TestClient, engine: Engine
) -> None:
    # The edit form re-sends every field on each save: identical values must not
    # count as a change (no user_modified flag, no revision, no audit row).
    dns = create_category(admin_client, "dns", "DNS")
    whois = create_category(admin_client, "whois", "Whois")
    created = create_source(admin_client, "Untouched", category_ids=[dns["id"], whois["id"]])
    body = {
        "name": created["name"],
        "description": created["description"],
        "availability_status": created["availability_status"],
        "maintenance_status": created["maintenance_status"],
        "verification_status": created["verification_status"],
        "pricing_status": created["pricing_status"],
        "is_archived": False,
        "category_ids": [whois["id"], dns["id"]],  # same set, another order
    }
    response = admin_client.patch(
        f"{SOURCES}/{created['id']}", json=body, headers=csrf_headers(admin_client)
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["user_modified"] is False
    assert {item["slug"] for item in updated["categories"]} == {"dns", "whois"}

    history = admin_client.get(f"{SOURCES}/{created['id']}/history").json()
    assert [revision["revision"] for revision in history] == [1]
    with Session(engine) as session:
        entries = session.scalars(select(AuditLog).where(AuditLog.entity_id == created["id"])).all()
    assert [(entry.action, entry.details) for entry in entries] == [
        ("source.create", {"slug": "untouched", "name": "Untouched"})
    ]


def test_patch_audits_only_the_effective_changes(admin_client: TestClient, engine: Engine) -> None:
    created = create_source(admin_client, "Mostly Untouched")
    body = {
        "name": created["name"],
        "description": "Edited for real",
        "availability_status": created["availability_status"],
        "maintenance_status": created["maintenance_status"],
        "verification_status": created["verification_status"],
        "pricing_status": created["pricing_status"],
        "is_archived": False,
    }
    response = admin_client.patch(
        f"{SOURCES}/{created['id']}", json=body, headers=csrf_headers(admin_client)
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["user_modified"] is True
    assert updated["description"] == "Edited for real"

    history = admin_client.get(f"{SOURCES}/{created['id']}/history").json()
    assert [revision["revision"] for revision in history] == [2, 1]
    assert history[0]["data"]["description"] == "Edited for real"
    with Session(engine) as session:
        audit = session.scalars(select(AuditLog).where(AuditLog.action == "source.update")).all()
    assert len(audit) == 1
    assert audit[0].entity_id == created["id"]
    assert audit[0].details == {"fields": ["description"]}


def test_patch_reordering_the_links_writes_no_revision(admin_client: TestClient) -> None:
    dns = create_category(admin_client, "dns", "DNS")
    whois = create_category(admin_client, "whois", "Whois")
    alpha = admin_client.post(
        f"{API}/tags", json={"name": "alpha"}, headers=csrf_headers(admin_client)
    )
    assert alpha.status_code == 201, alpha.text
    beta = admin_client.post(
        f"{API}/tags", json={"name": "beta"}, headers=csrf_headers(admin_client)
    )
    assert beta.status_code == 201, beta.text
    created = create_source(
        admin_client,
        "Reordered",
        category_ids=[dns["id"], whois["id"]],
        tag_ids=[alpha.json()["id"], beta.json()["id"]],
    )
    response = admin_client.patch(
        f"{SOURCES}/{created['id']}",
        json={
            "category_ids": [whois["id"], dns["id"]],
            "tag_ids": [beta.json()["id"], alpha.json()["id"]],
        },
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 200, response.text
    assert response.json()["user_modified"] is False
    assert len(admin_client.get(f"{SOURCES}/{created['id']}/history").json()) == 1


def test_unknown_source_is_404(admin_client: TestClient) -> None:
    assert admin_client.get(f"{SOURCES}/{uuid4()}").status_code == 404
    assert admin_client.get(f"{SOURCES}/{uuid4()}").json() == {
        "detail": "Source not found",
        "code": "source_not_found",
    }
    assert (
        admin_client.patch(
            f"{SOURCES}/{uuid4()}", json={}, headers=csrf_headers(admin_client)
        ).status_code
        == 404
    )
    assert (
        admin_client.post(
            f"{SOURCES}/{uuid4()}/archive", headers=csrf_headers(admin_client)
        ).status_code
        == 404
    )
    assert (
        admin_client.post(
            f"{SOURCES}/{uuid4()}/verify", headers=csrf_headers(admin_client)
        ).status_code
        == 404
    )


def test_creation_is_audited(admin_client: TestClient, engine: Engine) -> None:
    created = create_source(admin_client, "Audited")
    with Session(engine) as session:
        entries = session.scalars(select(AuditLog).where(AuditLog.action == "source.create")).all()
    assert len(entries) == 1
    assert entries[0].entity_type == "source"
    assert entries[0].entity_id == created["id"]
    assert entries[0].details == {"slug": "audited", "name": "Audited"}


# --------------------------------------------------------------------------
# Filters
# --------------------------------------------------------------------------


@pytest.fixture
def catalog(admin_client: TestClient, engine: Engine) -> dict[str, Any]:
    """Three sources: a free open-source one filed under maps (child of geo),
    a paid one and an unknown one."""
    geo = create_category(admin_client, "geo", "Geoint")
    maps = create_category(admin_client, "maps", "Maps", parent_id=geo["id"])
    dns = create_category(admin_client, "dns", "DNS")
    tag = admin_client.post(
        f"{API}/tags", json={"name": "mapping"}, headers=csrf_headers(admin_client)
    ).json()
    free = create_source(
        admin_client,
        "Free Maps",
        pricing_model="free",
        open_source=True,
        source_type="web_tool",
        difficulty_level="beginner",
        category_ids=[maps["id"]],
        tag_ids=[tag["id"]],
    )
    paid = create_source(admin_client, "Paid Maps", pricing_model="paid", category_ids=[maps["id"]])
    unknown = create_source(admin_client, "Mystery", category_ids=[dns["id"]])
    set_columns(engine, UUID(paid["id"]), pricing_status=PricingStatus.PAID_ONLY)
    return {
        "geo": geo,
        "maps": maps,
        "dns": dns,
        "tag": tag,
        "free": free,
        "paid": paid,
        "unknown": unknown,
    }


def test_paid_sources_are_hidden_unless_explicitly_requested(
    admin_client: TestClient, catalog: dict[str, Any]
) -> None:
    assert names(admin_client) == ["Free Maps", "Mystery"]
    assert names(admin_client, include_paid="true") == ["Free Maps", "Mystery", "Paid Maps"]
    assert names(admin_client, include_paid="true", pricing_status="paid_only") == ["Paid Maps"]


def test_filters_narrow_the_list(admin_client: TestClient, catalog: dict[str, Any]) -> None:
    assert names(admin_client, pricing_model="free") == ["Free Maps"]
    assert names(admin_client, pricing_model="paid") == []
    assert names(admin_client, open_source="true") == ["Free Maps"]
    assert names(admin_client, open_source="false") == []
    assert names(admin_client, self_hostable="true") == []
    assert names(admin_client, source_type="web_tool") == ["Free Maps"]
    assert names(admin_client, difficulty_level="beginner") == ["Free Maps"]
    assert names(admin_client, tag="mapping") == ["Free Maps"]
    assert names(admin_client, tag="nope") == []
    assert names(admin_client, q="Mystery") == ["Mystery"]
    assert names(admin_client, q="free-maps.example.com") == ["Free Maps"]
    assert names(admin_client, q="%") == []  # LIKE wildcards are escaped
    assert names(admin_client, discovery_origin="manual") == ["Free Maps", "Mystery"]
    assert names(admin_client, discovery_origin="seed") == []
    # Archived sources only show up when asked for.
    assert names(admin_client, is_archived="true") == []


def test_category_filter_includes_descendants(
    admin_client: TestClient, catalog: dict[str, Any]
) -> None:
    assert names(admin_client, category_slug="maps") == ["Free Maps"]
    assert names(admin_client, category_slug="geo") == ["Free Maps"]  # maps is under geo
    assert names(admin_client, category_slug="geo", include_paid="true") == [
        "Free Maps",
        "Paid Maps",
    ]
    assert names(admin_client, category_slug="dns") == ["Mystery"]
    assert names(admin_client, category_slug="does-not-exist") == []


def test_pagination(admin_client: TestClient) -> None:
    for name in ("Alpha", "Bravo", "Charlie", "Delta", "Echo"):
        create_source(admin_client, name)
    response = admin_client.get(SOURCES, params={"page": 1, "per_page": 2})
    assert response.status_code == 200
    body = response.json()
    assert (body["total"], body["page"], body["per_page"]) == (5, 1, 2)
    assert [item["name"] for item in body["items"]] == ["Alpha", "Bravo"]
    assert names(admin_client, page=2, per_page=2) == ["Charlie", "Delta"]
    assert names(admin_client, page=3, per_page=2) == ["Echo"]
    assert names(admin_client, page=4, per_page=2) == []
    assert names(admin_client, per_page=100, q="lph") == ["Alpha"]
    assert names(admin_client, per_page=100, q="zzz") == []
    assert admin_client.get(SOURCES, params={"per_page": 101}).status_code == 422
    assert admin_client.get(SOURCES, params={"page": 0}).status_code == 422


def test_sorting(admin_client: TestClient, engine: Engine) -> None:
    created = {name: create_source(admin_client, name) for name in ("Alpha", "Bravo", "Charlie")}
    assert names(admin_client, sort="name", dir="desc") == ["Charlie", "Bravo", "Alpha"]
    assert names(admin_client, sort="created_at") == ["Alpha", "Bravo", "Charlie"]
    assert names(admin_client, sort="created_at", dir="desc") == ["Charlie", "Bravo", "Alpha"]
    assert names(admin_client, sort="updated_at", dir="desc") == ["Charlie", "Bravo", "Alpha"]

    set_columns(engine, UUID(created["Bravo"]["id"]), popularity_score=50)
    assert names(admin_client, sort="popularity_score", dir="desc") == ["Bravo", "Alpha", "Charlie"]
    assert names(admin_client, sort="popularity_score") == ["Alpha", "Charlie", "Bravo"]

    # Lifecycle order (maintained, stale, abandoned, archived, unknown), not alphabetical.
    set_columns(
        engine,
        UUID(created["Alpha"]["id"]),
        maintenance_status=MaintenanceStatus.STALE,
    )
    set_columns(
        engine,
        UUID(created["Charlie"]["id"]),
        maintenance_status=MaintenanceStatus.MAINTAINED,
    )
    assert names(admin_client, sort="maintenance_status") == ["Charlie", "Alpha", "Bravo"]
    assert names(admin_client, sort="maintenance_status", dir="desc") == [
        "Bravo",
        "Alpha",
        "Charlie",
    ]

    assert admin_client.get(SOURCES, params={"sort": "nope"}).status_code == 422
    assert admin_client.get(SOURCES, params={"dir": "sideways"}).status_code == 422


# --------------------------------------------------------------------------
# Revisions: revert and archive
# --------------------------------------------------------------------------


def test_revert_restores_a_snapshot_and_records_a_new_revision(admin_client: TestClient) -> None:
    category = create_category(admin_client, "dns", "DNS")
    other = create_category(admin_client, "whois", "Whois")
    original = create_source(
        admin_client, "Original", category_ids=[category["id"]], pricing_model="free"
    )
    edited = admin_client.patch(
        f"{SOURCES}/{original['id']}",
        json={"name": "Edited", "pricing_model": "paid", "category_ids": [other["id"]]},
        headers=csrf_headers(admin_client),
    )
    assert edited.status_code == 200

    first = admin_client.get(f"{SOURCES}/{original['id']}/history").json()[-1]
    response = admin_client.post(
        f"{SOURCES}/{original['id']}/revert/{first['id']}", headers=csrf_headers(admin_client)
    )
    assert response.status_code == 200, response.text
    reverted = response.json()
    assert reverted["name"] == "Original"
    assert reverted["pricing_model"] == "free"
    assert [item["slug"] for item in reverted["categories"]] == ["dns"]
    assert reverted["user_modified"] is True

    history = admin_client.get(f"{SOURCES}/{original['id']}/history").json()
    assert [revision["revision"] for revision in history] == [3, 2, 1]
    assert history[0]["change_reason"] == "Reverted to revision 1"
    assert history[0]["changed_by"] == ADMIN_EMAIL

    missing = admin_client.post(
        f"{SOURCES}/{original['id']}/revert/{uuid4()}", headers=csrf_headers(admin_client)
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "revision_not_found"
    stranger = create_source(admin_client, "Stranger")
    foreign = admin_client.post(
        f"{SOURCES}/{stranger['id']}/revert/{first['id']}", headers=csrf_headers(admin_client)
    )
    assert foreign.status_code == 404


def test_archive_hides_a_source_until_unarchived_through_patch(
    admin_client: TestClient, engine: Engine
) -> None:
    created = create_source(admin_client, "Old Tool")
    response = admin_client.post(
        f"{SOURCES}/{created['id']}/archive", headers=csrf_headers(admin_client)
    )
    assert response.status_code == 200, response.text
    archived = response.json()
    assert archived["is_archived"] is True
    assert archived["maintenance_status"] == "archived"
    assert archived["user_modified"] is True

    # Hidden from the default list and from searches, still reachable by id.
    assert names(admin_client) == []
    assert names(admin_client, include_paid="true") == []
    assert names(admin_client, is_archived="true") == ["Old Tool"]
    assert admin_client.get(f"{SOURCES}/{created['id']}").status_code == 200
    search = admin_client.get(f"{API}/search", params={"q": "Old Tool"})
    assert search.json()["sources"] == []

    # Idempotent: no extra revision.
    again = admin_client.post(
        f"{SOURCES}/{created['id']}/archive", headers=csrf_headers(admin_client)
    )
    assert again.status_code == 200
    assert len(admin_client.get(f"{SOURCES}/{created['id']}/history").json()) == 2

    restored = admin_client.patch(
        f"{SOURCES}/{created['id']}",
        json={"is_archived": False},
        headers=csrf_headers(admin_client),
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["is_archived"] is False
    assert restored.json()["maintenance_status"] == "unknown"
    assert names(admin_client) == ["Old Tool"]

    with Session(engine) as session:
        actions = session.scalars(
            select(AuditLog.action)
            .where(AuditLog.entity_type == "source")
            .order_by(AuditLog.created_at)
        ).all()
    assert actions == ["source.create", "source.archive", "source.unarchive"]


# --------------------------------------------------------------------------
# Verification
# --------------------------------------------------------------------------


def test_verify_enqueues_a_job_for_the_worker(admin_client: TestClient, engine: Engine) -> None:
    created = create_source(admin_client, "To Verify")
    response = admin_client.post(
        f"{SOURCES}/{created['id']}/verify", headers=csrf_headers(admin_client)
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body == {"job_id": body["job_id"], "source_id": created["id"], "status": "queued"}
    with Session(engine) as session:
        jobs = session.scalars(select(JobQueue)).all()
    assert len(jobs) == 1
    assert str(jobs[0].id) == body["job_id"]
    assert jobs[0].job_type == "verify_http"
    assert jobs[0].payload == {"source_id": created["id"]}
    assert jobs[0].status is JobStatus.QUEUED


def test_sources_need_authentication_and_write_scope(clean_db: None) -> None:
    with TestClient(create_app()) as anonymous:
        assert anonymous.get(SOURCES).status_code == 401
    with admin_session() as admin:
        token = str(mint_token(admin, scopes=["sources:read"])["token"])
    with bearer_session(token) as reader:
        listed = reader.get(SOURCES)
        assert listed.status_code == 200
        assert listed.json() == {"items": [], "total": 0, "page": 1, "per_page": 25}
        assert reader.get(f"{SOURCES}/{uuid4()}").status_code == 404  # read scope is enough
        denied = reader.post(f"{SOURCES}/{uuid4()}/verify")
        assert denied.status_code == 403
        assert denied.json()["code"] == "insufficient_scope"
