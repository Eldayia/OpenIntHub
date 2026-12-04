"""Category and tag endpoints: tree with counts, flat list, create / update /
archive, tags with source counts."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import Engine, update

from app.models import PricingStatus, Source
from tests.conftest import (
    API,
    admin_session,
    bearer_session,
    create_app,
    csrf_headers,
    mint_token,
)

CATEGORIES = f"{API}/categories"
TAGS = f"{API}/tags"


def create_category(
    client: TestClient, slug: str, name: str, parent_id: str | None = None, **extra: Any
) -> dict[str, Any]:
    body: dict[str, Any] = {"slug": slug, "name": name, **extra}
    if parent_id is not None:
        body["parent_id"] = parent_id
    response = client.post(CATEGORIES, json=body, headers=csrf_headers(client))
    assert response.status_code == 201, response.text
    return dict(response.json())


def create_source(client: TestClient, name: str, **links: Any) -> dict[str, Any]:
    response = client.post(
        f"{API}/sources",
        json={"name": name, "homepage_url": f"https://{name.lower()}.example.com/", **links},
        headers=csrf_headers(client),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def create_tag(client: TestClient, name: str, slug: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"name": name}
    if slug is not None:
        body["slug"] = slug
    response = client.post(TAGS, json=body, headers=csrf_headers(client))
    assert response.status_code == 201, response.text
    return dict(response.json())


def slugs(items: list[dict[str, Any]]) -> list[str]:
    return [item["slug"] for item in items]


# --------------------------------------------------------------------------
# Categories
# --------------------------------------------------------------------------


def test_tree_counts_live_sources_including_descendants(
    admin_client: TestClient, engine: Engine
) -> None:
    geo = create_category(admin_client, "geo", "Geoint")
    maps = create_category(admin_client, "maps", "Maps", parent_id=geo["id"])
    tools = create_category(admin_client, "tools", "Tools")
    assert tools["id"] != geo["id"]
    create_source(admin_client, "Free Maps", category_ids=[maps["id"]])
    create_source(admin_client, "Paid Maps", category_ids=[maps["id"]])
    gone = create_source(admin_client, "Gone", category_ids=[maps["id"]])
    assert (
        admin_client.post(
            f"{API}/sources/{gone['id']}/archive", headers=csrf_headers(admin_client)
        ).status_code
        == 200
    )
    # Paid sources are live: they count even though listings hide them by default.
    with engine.begin() as connection:
        connection.execute(
            update(Source)
            .where(Source.slug == "paid-maps")
            .values(pricing_status=PricingStatus.PAID_ONLY)
        )

    tree = admin_client.get(f"{CATEGORIES}/tree").json()
    assert slugs(tree) == ["geo", "tools"]
    assert [node["source_count"] for node in tree] == [2, 0]
    assert slugs(tree[0]["children"]) == ["maps"]
    assert tree[0]["children"][0]["source_count"] == 2  # Free Maps + Paid Maps
    assert tree[0]["children"][0]["id"] == maps["id"]

    flat = admin_client.get(CATEGORIES).json()
    assert slugs(flat) == ["geo", "maps", "tools"]
    assert flat[0]["parent_id"] is None
    assert flat[1]["parent_id"] == geo["id"]


def test_category_create_patch_archive(admin_client: TestClient) -> None:
    created = create_category(admin_client, "social", "Social", position=3, icon="users")
    assert created["is_archived"] is False
    assert (created["position"], created["icon"]) == (3, "users")

    duplicate = admin_client.post(
        CATEGORIES, json={"slug": "social", "name": "Other"}, headers=csrf_headers(admin_client)
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "slug_taken"
    orphan = admin_client.post(
        CATEGORIES,
        json={"slug": "child", "name": "Child", "parent_id": str(uuid4())},
        headers=csrf_headers(admin_client),
    )
    assert orphan.status_code == 404
    assert orphan.json()["code"] == "parent_not_found"
    invalid_slug = admin_client.post(
        CATEGORIES, json={"slug": "Not A Slug", "name": "x"}, headers=csrf_headers(admin_client)
    )
    assert invalid_slug.status_code == 422

    child = create_category(admin_client, "forums", "Forums", parent_id=created["id"])
    url = f"{CATEGORIES}/{created['id']}"
    renamed = admin_client.patch(url, json={"name": "Socials"}, headers=csrf_headers(admin_client))
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Socials"
    assert renamed.json()["slug"] == "social"  # untouched

    # A category cannot become its own descendant.
    self_parent = admin_client.patch(
        url, json={"parent_id": created["id"]}, headers=csrf_headers(admin_client)
    )
    assert self_parent.status_code == 400
    assert self_parent.json()["code"] == "category_cycle"
    under_child = admin_client.patch(
        url, json={"parent_id": child["id"]}, headers=csrf_headers(admin_client)
    )
    assert under_child.status_code == 400
    assert under_child.json()["code"] == "category_cycle"
    missing_parent = admin_client.patch(
        url, json={"parent_id": str(uuid4())}, headers=csrf_headers(admin_client)
    )
    assert missing_parent.status_code == 404
    taken_slug = admin_client.patch(
        f"{CATEGORIES}/{child['id']}", json={"slug": "social"}, headers=csrf_headers(admin_client)
    )
    assert taken_slug.status_code == 409
    null_name = admin_client.patch(url, json={"name": None}, headers=csrf_headers(admin_client))
    assert null_name.status_code == 422

    archived = admin_client.post(f"{url}/archive", headers=csrf_headers(admin_client))
    assert archived.status_code == 200
    assert archived.json()["is_archived"] is True
    # The archived category is hidden; its live child is kept (as a root).
    assert slugs(admin_client.get(CATEGORIES).json()) == ["forums"]
    assert slugs(admin_client.get(CATEGORIES, params={"include_archived": True}).json()) == [
        "social",
        "forums",
    ]
    assert slugs(admin_client.get(f"{CATEGORIES}/tree").json()) == ["forums"]
    again = admin_client.post(f"{url}/archive", headers=csrf_headers(admin_client))
    assert again.status_code == 200  # idempotent

    restored = admin_client.patch(
        url, json={"is_archived": False}, headers=csrf_headers(admin_client)
    )
    assert restored.status_code == 200
    assert restored.json()["is_archived"] is False
    assert slugs(admin_client.get(CATEGORIES).json()) == ["social", "forums"]
    assert (
        admin_client.get(f"{CATEGORIES}/{uuid4()}", headers=csrf_headers(admin_client)).status_code
        == 405
    )
    assert (
        admin_client.post(
            f"{CATEGORIES}/{uuid4()}/archive", headers=csrf_headers(admin_client)
        ).status_code
        == 404
    )


def test_categories_and_tags_need_authentication_and_admin_rights(clean_db: None) -> None:
    with TestClient(create_app()) as anonymous:
        assert anonymous.get(CATEGORIES).status_code == 401
        assert anonymous.get(f"{CATEGORIES}/tree").status_code == 401
        assert anonymous.get(TAGS).status_code == 401
    with admin_session() as admin:
        no_csrf = admin.post(CATEGORIES, json={"slug": "x", "name": "x"})
        assert no_csrf.status_code == 403
        reader_token = str(mint_token(admin, scopes=["sources:read"])["token"])
        admin_token = str(mint_token(admin, scopes=["admin"])["token"])
    with bearer_session(reader_token) as reader:
        assert reader.get(CATEGORIES).status_code == 200
        assert reader.get(f"{CATEGORIES}/tree").status_code == 200
        assert reader.get(TAGS).status_code == 200
        for url, body in ((CATEGORIES, {"slug": "x", "name": "x"}), (TAGS, {"name": "x"})):
            denied = reader.post(url, json=body)
            assert denied.status_code == 403
            assert denied.json()["code"] == "forbidden"
    with bearer_session(admin_token) as writer:
        created = writer.post(CATEGORIES, json={"slug": "by-token", "name": "By token"})
        assert created.status_code == 201
        tag = writer.post(TAGS, json={"name": "By token"})
        assert tag.status_code == 201


# --------------------------------------------------------------------------
# Tags
# --------------------------------------------------------------------------


def test_tags_carry_live_source_counts(admin_client: TestClient) -> None:
    tls = create_tag(admin_client, "TLS")
    net = create_tag(admin_client, "Networking", slug="net")
    assert (tls["slug"], tls["source_count"]) == ("tls", 0)
    assert (net["slug"], net["source_count"]) == ("net", 0)
    duplicate = admin_client.post(TAGS, json={"name": "tls"}, headers=csrf_headers(admin_client))
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "slug_taken"
    blank = admin_client.post(TAGS, json={"name": "   "}, headers=csrf_headers(admin_client))
    assert blank.status_code == 422

    create_source(admin_client, "Cert 0", tag_ids=[tls["id"]])
    create_source(admin_client, "Net 0", tag_ids=[net["id"]])
    net_one = create_source(admin_client, "Net 1", tag_ids=[net["id"], tls["id"]])
    listing = admin_client.get(TAGS)
    assert listing.status_code == 200
    tags = listing.json()
    assert [(tag["slug"], tag["source_count"]) for tag in tags] == [("net", 2), ("tls", 2)]

    archived = admin_client.post(
        f"{API}/sources/{net_one['id']}/archive", headers=csrf_headers(admin_client)
    )
    assert archived.status_code == 200
    tags = admin_client.get(TAGS).json()
    assert [(tag["slug"], tag["source_count"]) for tag in tags] == [("net", 1), ("tls", 1)]
    assert {tag["slug"] for tag in tags} == {"net", "tls"}  # unused tags stay listed
