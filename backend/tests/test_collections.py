"""Collections: CRUD, items with position and note, privacy of private
lists, favorites (idempotent bookmarking) and personal notes (own-only,
with an administrator override)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select

from app.models import Favorite
from tests.conftest import API, create_app, csrf_headers, login

COLLECTIONS = f"{API}/collections"
FAVORITES = f"{API}/favorites"
NOTES = f"{API}/notes"
USER_PASSWORD = "SecondPass123!"


def create_user(admin_client: TestClient, email: str) -> dict[str, Any]:
    """A non-admin account created by the administrator."""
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


def create_collection(client: TestClient, slug: str, name: str, **extra: Any) -> dict[str, Any]:
    response = client.post(
        COLLECTIONS, json={"slug": slug, "name": name, **extra}, headers=csrf_headers(client)
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def create_source(client: TestClient, name: str) -> dict[str, Any]:
    slug = name.lower().replace(" ", "-")
    response = client.post(
        f"{API}/sources",
        json={"name": name, "homepage_url": f"https://{slug}.example.com/"},
        headers=csrf_headers(client),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def slugs(client: TestClient) -> list[str]:
    response = client.get(COLLECTIONS)
    assert response.status_code == 200, response.text
    return [item["slug"] for item in response.json()["items"]]


# --------------------------------------------------------------------------
# Collections and their items
# --------------------------------------------------------------------------


def test_collection_crud(admin_client: TestClient) -> None:
    owner = create_user(admin_client, "carol@test.local")
    with user_session("carol@test.local") as carol:
        created = create_collection(carol, "carol-kit", "Carol's Kit", description="tools")
        assert created["is_private"] is True
        assert created["owner_id"] == owner["id"]
        assert created["items"] == []

        duplicate = carol.post(
            COLLECTIONS,
            json={"slug": "carol-kit", "name": "Other"},
            headers=csrf_headers(carol),
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["code"] == "slug_taken"
        invalid_slug = carol.post(
            COLLECTIONS, json={"slug": "Not A Slug", "name": "x"}, headers=csrf_headers(carol)
        )
        assert invalid_slug.status_code == 422

        patched = carol.patch(
            f"{COLLECTIONS}/{created['id']}",
            json={"name": "Carol's Kit II", "is_private": False, "position": 7},
            headers=csrf_headers(carol),
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["name"] == "Carol's Kit II"
        assert patched.json()["is_private"] is False
        assert patched.json()["position"] == 7

        taken = carol.patch(
            f"{COLLECTIONS}/{created['id']}",
            json={"slug": "carol-kit"},
            headers=csrf_headers(carol),
        )
        assert taken.status_code == 200  # same slug, no conflict

        assert slugs(carol) == ["carol-kit"]
        deleted = carol.delete(f"{COLLECTIONS}/{created['id']}", headers=csrf_headers(carol))
        assert deleted.status_code == 204
        assert slugs(carol) == []
        assert carol.get(f"{COLLECTIONS}/{created['id']}").status_code == 404
        assert carol.get(f"{COLLECTIONS}/{created['id']}").json()["code"] == "collection_not_found"


def test_private_collections_are_invisible_to_other_users(
    admin_client: TestClient,
) -> None:
    create_user(admin_client, "alice@test.local")
    create_user(admin_client, "bob@test.local")
    with user_session("alice@test.local") as alice:
        private = create_collection(alice, "alice-private", "Alice's private")
        create_collection(alice, "alice-public", "Alice's public", is_private=False)

    with user_session("bob@test.local") as bob:
        assert slugs(bob) == ["alice-public"]  # the private one is not even listed
        for method, url in (
            ("get", f"{COLLECTIONS}/{private['id']}"),
            ("patch", f"{COLLECTIONS}/{private['id']}"),
            ("delete", f"{COLLECTIONS}/{private['id']}"),
        ):
            kwargs: dict[str, Any] = {"headers": csrf_headers(bob)}
            if method == "patch":
                kwargs["json"] = {"name": "hijacked"}
            response = getattr(bob, method)(url, **kwargs)
            assert response.status_code == 404, (method, response.text)
        assert (
            bob.post(
                f"{COLLECTIONS}/{private['id']}/items",
                json={"source_id": str(uuid4())},
                headers=csrf_headers(bob),
            ).status_code
            == 404
        )
        assert bob.get(f"{COLLECTIONS}/{uuid4()}").status_code == 404

    # The administrator sees and may edit every collection.
    visible = admin_client.get(f"{COLLECTIONS}/{private['id']}")
    assert visible.status_code == 200, visible.text
    assert visible.json()["slug"] == "alice-private"
    renamed = admin_client.patch(
        f"{COLLECTIONS}/{private['id']}",
        json={"name": "Alice's private (reviewed)"},
        headers=csrf_headers(admin_client),
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Alice's private (reviewed)"


def test_collection_items_are_positioned_and_annotated(admin_client: TestClient) -> None:
    create_user(admin_client, "dave@test.local")
    with user_session("dave@test.local") as dave:
        alpha = create_source(dave, "Item Alpha")
        bravo = create_source(dave, "Item Bravo")
        collection = create_collection(dave, "dave-kit", "Dave's Kit")

        first = dave.post(
            f"{COLLECTIONS}/{collection['id']}/items",
            json={"source_id": alpha["id"], "note": "first"},
            headers=csrf_headers(dave),
        )
        assert first.status_code == 201, first.text
        assert first.json()["position"] == 0
        second = dave.post(
            f"{COLLECTIONS}/{collection['id']}/items",
            json={"source_id": bravo["id"]},
            headers=csrf_headers(dave),
        )
        assert second.json()["position"] == 1  # positions follow the list

        # Re-adding a source updates its position and note instead of duplicating it.
        moved = dave.post(
            f"{COLLECTIONS}/{collection['id']}/items",
            json={"source_id": alpha["id"], "position": 5, "note": "moved"},
            headers=csrf_headers(dave),
        )
        assert moved.status_code == 201
        assert (moved.json()["position"], moved.json()["note"]) == (5, "moved")

        body = dave.get(f"{COLLECTIONS}/{collection['id']}").json()
        assert [(item["source_id"], item["position"], item["note"]) for item in body["items"]] == [
            (bravo["id"], 1, None),
            (alpha["id"], 5, "moved"),
        ]

        annotated = dave.patch(
            f"{COLLECTIONS}/{collection['id']}/items/{bravo['id']}",
            json={"position": 0, "note": "start here"},
            headers=csrf_headers(dave),
        )
        assert annotated.status_code == 200, annotated.text
        assert (annotated.json()["position"], annotated.json()["note"]) == (0, "start here")

        absent = dave.patch(
            f"{COLLECTIONS}/{collection['id']}/items/{uuid4()}",
            json={"position": 1},
            headers=csrf_headers(dave),
        )
        assert absent.status_code == 404
        assert absent.json()["code"] == "item_not_found"
        unknown = dave.post(
            f"{COLLECTIONS}/{collection['id']}/items",
            json={"source_id": str(uuid4())},
            headers=csrf_headers(dave),
        )
        assert unknown.status_code == 404
        assert unknown.json()["code"] == "source_not_found"

        # Removing an absent source is a silent success (idempotent).
        assert (
            dave.delete(
                f"{COLLECTIONS}/{collection['id']}/items/{bravo['id']}",
                headers=csrf_headers(dave),
            ).status_code
            == 204
        )
        assert (
            dave.delete(
                f"{COLLECTIONS}/{collection['id']}/items/{bravo['id']}",
                headers=csrf_headers(dave),
            ).status_code
            == 204
        )

        # source_ids on PATCH replaces the whole list, keeping kept notes.
        replaced = dave.patch(
            f"{COLLECTIONS}/{collection['id']}",
            json={"source_ids": [bravo["id"], alpha["id"]]},
            headers=csrf_headers(dave),
        )
        assert replaced.status_code == 200, replaced.text
        items = replaced.json()["items"]
        assert [(item["source_id"], item["position"], item["note"]) for item in items] == [
            (bravo["id"], 0, None),
            (alpha["id"], 1, "moved"),
        ]

        bad_replace = dave.patch(
            f"{COLLECTIONS}/{collection['id']}",
            json={"source_ids": [str(uuid4())]},
            headers=csrf_headers(dave),
        )
        assert bad_replace.status_code == 422
        assert bad_replace.json()["code"] == "unknown_source"

        # Deleting the collection keeps the sources in the catalog.
        assert (
            dave.delete(f"{COLLECTIONS}/{collection['id']}", headers=csrf_headers(dave)).status_code
            == 204
        )
        assert dave.get(f"{API}/sources/{alpha['id']}").status_code == 200


# --------------------------------------------------------------------------
# Favorites
# --------------------------------------------------------------------------


def test_favorites_are_idempotent(admin_client: TestClient, engine: Engine) -> None:
    create_user(admin_client, "erin@test.local")
    with user_session("erin@test.local") as erin:
        source = create_source(erin, "Favorite Tool")
        first = erin.post(f"{FAVORITES}/{source['id']}", headers=csrf_headers(erin))
        assert first.status_code == 201, first.text
        second = erin.post(f"{FAVORITES}/{source['id']}", headers=csrf_headers(erin))
        assert second.status_code == 201
        assert second.json()["created_at"] == first.json()["created_at"]

        listing = erin.get(FAVORITES).json()
        assert listing["total"] == 1
        assert listing["items"][0]["source_id"] == source["id"]

        assert erin.post(f"{FAVORITES}/{uuid4()}", headers=csrf_headers(erin)).status_code == 404

    with engine.begin() as connection:
        rows = connection.scalar(select(func.count()).select_from(Favorite))
    assert rows == 1  # the double add never wrote a second row

    with user_session("erin@test.local") as erin:
        assert (
            erin.delete(f"{FAVORITES}/{source['id']}", headers=csrf_headers(erin)).status_code
            == 204
        )
        # The double delete succeeds too.
        assert (
            erin.delete(f"{FAVORITES}/{source['id']}", headers=csrf_headers(erin)).status_code
            == 204
        )
        assert erin.get(FAVORITES).json() == {"items": [], "total": 0, "page": 1, "per_page": 25}


# --------------------------------------------------------------------------
# Personal notes
# --------------------------------------------------------------------------


def test_notes_are_own_only_until_an_administrator_steps_in(
    admin_client: TestClient,
) -> None:
    create_user(admin_client, "frank@test.local")
    create_user(admin_client, "grace@test.local")
    with user_session("frank@test.local") as frank:
        source = create_source(frank, "Noted Tool")
        # ``source_id`` always comes from the path, whatever the body claims.
        created = frank.post(
            f"{API}/sources/{source['id']}/notes",
            json={"source_id": str(uuid4()), "title": "Findings", "content": "frank's notes"},
            headers=csrf_headers(frank),
        )
        assert created.status_code == 201, created.text
        assert created.json()["source_id"] == source["id"]
        note = dict(created.json())
        assert (
            frank.post(
                f"{API}/sources/{uuid4()}/notes",
                json={"content": "x"},
                headers=csrf_headers(frank),
            ).status_code
            == 404
        )

    with user_session("grace@test.local") as grace:
        assert grace.get(f"{API}/sources/{source['id']}/notes").json() == []
        hijack = grace.patch(
            f"{NOTES}/{note['id']}", json={"content": "hijacked"}, headers=csrf_headers(grace)
        )
        assert hijack.status_code == 404
        assert hijack.json()["code"] == "note_not_found"
        assert grace.delete(f"{NOTES}/{note['id']}", headers=csrf_headers(grace)).status_code == 404
        own = grace.post(
            f"{API}/sources/{source['id']}/notes",
            json={"content": "grace's notes"},
            headers=csrf_headers(grace),
        ).json()
        listed = grace.get(f"{API}/sources/{source['id']}/notes").json()
        assert [item["id"] for item in listed] == [own["id"]]

    # The administrator may edit and delete anybody's note, and the list
    # stays scoped to the caller's own notes.
    assert admin_client.get(f"{API}/sources/{source['id']}/notes").json() == []
    patched = admin_client.patch(
        f"{NOTES}/{note['id']}", json={"content": "admin edit"}, headers=csrf_headers(admin_client)
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["content"] == "admin edit"
    assert (
        admin_client.delete(f"{NOTES}/{own['id']}", headers=csrf_headers(admin_client)).status_code
        == 204
    )
    # The edit never changed hands: Frank's own list still holds his note,
    # now carrying the administrator's content.
    with user_session("frank@test.local") as frank:
        remaining = frank.get(f"{API}/sources/{source['id']}/notes").json()
        assert [item["id"] for item in remaining] == [note["id"]]
        assert remaining[0]["content"] == "admin edit"
