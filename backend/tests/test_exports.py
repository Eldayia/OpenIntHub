"""Catalog exports: JSON privacy and seed-schema shape, the import
round-trip, the Markdown zip and the mutually exclusive filters."""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import API, create_app, csrf_headers, login

EXPORT = f"{API}/export"
PREVIEW = f"{API}/import/preview"
USER_PASSWORD = "ExportPass123!"


def create_category(admin_client: TestClient, slug: str, name: str) -> dict[str, Any]:
    response = admin_client.post(
        f"{API}/categories", json={"slug": slug, "name": name}, headers=csrf_headers(admin_client)
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def create_source(admin_client: TestClient, name: str, **links: Any) -> dict[str, Any]:
    response = admin_client.post(
        f"{API}/sources",
        json={
            "name": name,
            "homepage_url": f"https://{name.lower().replace(' ', '-')}.example.com/",
            **links,
        },
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def create_collection(admin_client: TestClient, slug: str, name: str) -> dict[str, Any]:
    response = admin_client.post(
        f"{API}/collections", json={"slug": slug, "name": name}, headers=csrf_headers(admin_client)
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def create_user(admin_client: TestClient, email: str) -> dict[str, Any]:
    response = admin_client.post(
        f"{API}/admin/users",
        json={"email": email, "password": USER_PASSWORD, "display_name": email.split("@")[0]},
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


@contextmanager
def user_session(email: str) -> Iterator[TestClient]:
    """A fresh application with ``email`` signed in through the session cookie."""
    with TestClient(create_app()) as client:
        login(client, email=email, password=USER_PASSWORD)
        yield client


# --------------------------------------------------------------------------
# JSON export
# --------------------------------------------------------------------------


def test_json_export_is_seed_shaped_and_keeps_others_data_private(
    admin_client: TestClient,
) -> None:
    dns = create_category(admin_client, "dns", "DNS")
    tag = admin_client.post(
        f"{API}/tags", json={"name": "networking"}, headers=csrf_headers(admin_client)
    ).json()
    source = create_source(
        admin_client, "Exported Tool", category_ids=[dns["id"]], tag_ids=[tag["id"]]
    )
    admin_client.post(
        f"{API}/sources/{source['id']}/notes",
        json={"title": "Mine", "content": "admin note"},
        headers=csrf_headers(admin_client),
    )
    create_collection(admin_client, "admin-kit", "Admin Kit")

    create_user(admin_client, "bob@test.local")
    with user_session("bob@test.local") as bob:
        bob.post(
            f"{API}/collections",
            json={"slug": "bob-private", "name": "Bob Private"},
            headers=csrf_headers(bob),
        )
        bob.post(
            f"{API}/collections",
            json={"slug": "bob-public", "name": "Bob Public", "is_private": False},
            headers=csrf_headers(bob),
        )
        bob.post(
            f"{API}/sources/{source['id']}/notes",
            json={"content": "bob note"},
            headers=csrf_headers(bob),
        )

    response = admin_client.get(EXPORT, params={"format": "json"})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["content-disposition"] == 'attachment; filename="openint-export.json"'
    payload = response.json()

    # Never any account material, not even the other user's email.
    assert set(payload) == {
        "generated_at",
        "counts",
        "sources",
        "categories",
        "workflows",
        "collections",
        "notes",
    }
    dumped = json.dumps(payload)
    assert "password" not in dumped
    assert "token" not in dumped
    assert "bob@test.local" not in dumped

    # The caller's own notes and own + public collections only.
    assert [note["content"] for note in payload["notes"]] == ["admin note"]
    assert {collection["slug"] for collection in payload["collections"]} == {
        "admin-kit",
        "bob-public",
    }

    # Sources in the seed-schema shape (slug categories and tags).
    assert payload["counts"] == {
        "sources": 1,
        "categories": 1,
        "workflows": 0,
        "collections": 2,
        "notes": 1,
    }
    entry = payload["sources"][0]
    assert entry["slug"] == "exported-tool"
    assert entry["name"] == "Exported Tool"
    assert entry["homepage_url"] == "https://exported-tool.example.com/"
    assert entry["categories"] == ["dns"]
    assert entry["tags"] == ["networking"]
    assert "id" not in entry
    assert "added_by" not in entry


def test_json_export_round_trips_through_import_preview(admin_client: TestClient) -> None:
    dns = create_category(admin_client, "dns", "DNS")
    tag = admin_client.post(
        f"{API}/tags", json={"name": "roundtrip"}, headers=csrf_headers(admin_client)
    ).json()
    create_source(
        admin_client, "Round One", category_ids=[dns["id"]], tag_ids=[tag["id"]], open_source=True
    )
    create_source(admin_client, "Round Two", category_ids=[dns["id"]], pricing_model="freemium")

    payload = admin_client.get(EXPORT, params={"format": "json"}).json()
    response = admin_client.post(
        PREVIEW,
        json={"format": "json", "content": json.dumps(payload["sources"])},
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == len(payload["sources"]) == 2
    assert all(item["errors"] == [] for item in body["items"]), body["items"]
    # Every exported row already lives in the catalog, so all are flagged.
    assert body["duplicates"] == 2


# --------------------------------------------------------------------------
# Markdown zip
# --------------------------------------------------------------------------


def test_markdown_export_is_a_wikilinked_zip(admin_client: TestClient) -> None:
    dns = create_category(admin_client, "dns", "DNS")
    create_source(admin_client, "Wiki Tool", category_ids=[dns["id"]])

    response = admin_client.get(EXPORT, params={"format": "markdown"})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"] == 'attachment; filename="openint-export.zip"'

    archive = zipfile.ZipFile(io.BytesIO(response.content))
    names = archive.namelist()
    assert "README.md" in names
    assert "Sources/wiki-tool.md" in names
    assert "Categories/dns.md" in names

    page = archive.read("Sources/wiki-tool.md").decode()
    frontmatter = page.split("---\n")[1]
    for key in ("type:", "category:", "tags:", "url:", "pricing:", "status:"):
        assert key in frontmatter, key
    assert "url: https://wiki-tool.example.com/" in frontmatter
    assert "[[dns]]" in page  # the source links its category

    category_page = archive.read("Categories/dns.md").decode()
    assert "[[wiki-tool]]" in category_page  # and the category links back

    readme = archive.read("README.md").decode()
    assert "OpenINT Hub export" in readme
    assert "- sources: 1" in readme
    assert "- categories: 1" in readme


# --------------------------------------------------------------------------
# Filters
# --------------------------------------------------------------------------


def test_export_filters_are_mutually_exclusive(admin_client: TestClient) -> None:
    dns = create_category(admin_client, "dns", "DNS")
    create_source(admin_client, "In Category", category_ids=[dns["id"]])
    plain = create_source(admin_client, "Uncategorized")
    collection = create_collection(admin_client, "kit", "Kit")
    admin_client.post(
        f"{API}/collections/{collection['id']}/items",
        json={"source_id": plain["id"]},
        headers=csrf_headers(admin_client),
    )

    both = admin_client.get(
        EXPORT, params={"format": "json", "category_slug": "dns", "collection_id": collection["id"]}
    )
    assert both.status_code == 422, both.text
    assert both.json()["code"] == "validation_error"

    by_category = admin_client.get(EXPORT, params={"format": "json", "category_slug": "dns"})
    assert [item["slug"] for item in by_category.json()["sources"]] == ["in-category"]
    by_collection = admin_client.get(
        EXPORT, params={"format": "json", "collection_id": collection["id"]}
    )
    assert [item["slug"] for item in by_collection.json()["sources"]] == ["uncategorized"]

    unknown = admin_client.get(EXPORT, params={"format": "json", "category_slug": "ghost"})
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "category_not_found"
