"""Search: French full-text ranking, trigram fallback for typos, visibility of
paid and archived sources, category and tag sections, validation."""

from __future__ import annotations

from typing import Any
from uuid import UUID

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

SEARCH = f"{API}/search"
LIST_ITEM_KEYS = {
    "id",
    "slug",
    "name",
    "description",
    "homepage_url",
    "source_type",
    "pricing_model",
    "difficulty_level",
    "verification_status",
    "availability_status",
    "popularity_score",
    "is_archived",
    "updated_at",
    "categories",
    "rank",
}


def create_source(
    client: TestClient, name: str, description: str = "", **extra: Any
) -> dict[str, Any]:
    slug = name.lower().replace(" ", "-")
    response = client.post(
        f"{API}/sources",
        json={
            "name": name,
            "homepage_url": f"https://{slug}.example.com/",
            "description": description,
            **extra,
        },
        headers=csrf_headers(client),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def search(client: TestClient, query: str, **params: Any) -> dict[str, Any]:
    response = client.get(SEARCH, params={"q": query, **params})
    assert response.status_code == 200, response.text
    return dict(response.json())


def source_names(results: dict[str, Any]) -> list[str]:
    return [item["name"] for item in results["sources"]]


def test_full_text_search_ranks_name_matches_first(admin_client: TestClient) -> None:
    create_source(admin_client, "Archives web", "Machine temporelle du web")
    create_source(admin_client, "Wayback Machine", "Archives du web et pages sauvegardees")
    create_source(admin_client, "Certificats TLS", "Transparence des certificats")

    results = search(admin_client, "archives")
    assert source_names(results) == ["Archives web", "Wayback Machine"]
    ranks = [item["rank"] for item in results["sources"]]
    assert ranks[0] > ranks[1] > 0
    assert set(results["sources"][0]) == LIST_ITEM_KEYS
    assert results["query"] == "archives"

    # French stemming: "certificats" finds "Certificats TLS".
    assert source_names(search(admin_client, "certificats")) == ["Certificats TLS"]
    assert source_names(search(admin_client, "machine temporelle")) == ["Archives web"]


def test_trigram_similarity_finds_typos(admin_client: TestClient) -> None:
    create_source(admin_client, "OpenStreetMap", "Cartographie libre et collaborative")
    create_source(admin_client, "Certificats TLS", "Transparence des certificats")

    typo = search(admin_client, "openstreetma")
    assert source_names(typo) == ["OpenStreetMap"]
    exact = search(admin_client, "OpenStreetMap")
    assert source_names(exact) == ["OpenStreetMap"]
    assert exact["sources"][0]["rank"] > typo["sources"][0]["rank"]


def test_search_hides_archived_and_paid_sources_unless_requested(
    admin_client: TestClient, engine: Engine
) -> None:
    create_source(admin_client, "Archives libres", "Archives gratuites")
    create_source(admin_client, "Archives payantes", "Archives commerciales")
    gone = create_source(admin_client, "Archives oubliees", "Archives disparues")
    assert (
        admin_client.post(
            f"{API}/sources/{gone['id']}/archive", headers=csrf_headers(admin_client)
        ).status_code
        == 200
    )
    with engine.begin() as connection:
        connection.execute(
            update(Source)
            .where(Source.slug == "archives-payantes")
            .values(pricing_status=PricingStatus.PAID_ONLY)
        )

    assert source_names(search(admin_client, "archives")) == ["Archives libres"]
    paid_too = search(admin_client, "archives", include_paid="true")
    assert source_names(paid_too) == ["Archives libres", "Archives payantes"]
    assert search(admin_client, "oubliees", include_paid="true")["sources"] == []


def test_search_returns_matching_categories_and_tags(admin_client: TestClient) -> None:
    category = admin_client.post(
        f"{API}/categories",
        json={"slug": "certificats-tls", "name": "Certificats TLS"},
        headers=csrf_headers(admin_client),
    )
    tag = admin_client.post(f"{API}/tags", json={"name": "TLS"}, headers=csrf_headers(admin_client))
    assert category.status_code == 201 and tag.status_code == 201

    results = search(admin_client, "certificats")
    assert [item["slug"] for item in results["categories"]] == ["certificats-tls"]
    assert [item["slug"] for item in results["tags"]] == []
    assert results["sources"] == []  # no source mentions it
    assert set(results["categories"][0]) == {"id", "slug", "name", "rank"}

    results = search(admin_client, "tls")
    assert [item["slug"] for item in results["tags"]] == ["tls"]
    assert [item["slug"] for item in results["categories"]] == ["certificats-tls"]

    nothing = search(admin_client, "zzzzzzzz")
    assert nothing == {"query": "zzzzzzzz", "sources": [], "categories": [], "tags": []}


def test_search_validates_its_parameters(admin_client: TestClient) -> None:
    create_source(admin_client, "Alpha One")
    create_source(admin_client, "Alpha Two")
    assert admin_client.get(SEARCH).status_code == 422
    assert admin_client.get(SEARCH, params={"q": "a"}).status_code == 422
    assert admin_client.get(SEARCH, params={"q": "alpha", "limit": 0}).status_code == 422
    assert admin_client.get(SEARCH, params={"q": "alpha", "limit": 101}).status_code == 422
    assert len(search(admin_client, "alpha", limit=1)["sources"]) == 1
    blank = search(admin_client, "   ")
    assert blank["sources"] == []


def test_search_requires_authentication_and_the_sources_read_scope(clean_db: None) -> None:
    with TestClient(create_app()) as anonymous:
        assert anonymous.get(SEARCH, params={"q": "xx"}).status_code == 401
    with admin_session() as admin:
        reader = str(mint_token(admin, scopes=["sources:read"])["token"])
        stats_only = str(mint_token(admin, scopes=["stats:read"])["token"])
    with bearer_session(reader) as client:
        assert client.get(SEARCH, params={"q": "xx"}).status_code == 200
    with bearer_session(stats_only) as client:
        denied = client.get(SEARCH, params={"q": "xx"})
        assert denied.status_code == 403
        assert denied.json()["code"] == "insufficient_scope"


def test_source_ids_are_stable_uuids(admin_client: TestClient) -> None:
    created = create_source(admin_client, "Stable Id")
    assert UUID(created["id"]) == UUID(search(admin_client, "stable")["sources"][0]["id"])
