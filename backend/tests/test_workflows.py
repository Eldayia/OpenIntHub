"""Investigation workflows: creation with steps, recommended sources
resolved on read, drafts hidden unless an administrator asks, and step
replacement through PATCH."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.models import Workflow
from tests.conftest import API, bearer_session, csrf_headers

WORKFLOWS = f"{API}/workflows"


def create_source(admin_client: TestClient, name: str) -> dict[str, Any]:
    slug = name.lower().replace(" ", "")
    response = admin_client.post(
        f"{API}/sources",
        json={"name": name, "homepage_url": f"https://{slug}.example.com/"},
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def create_workflow(admin_client: TestClient, payload: dict[str, Any]) -> dict[str, Any]:
    response = admin_client.post(WORKFLOWS, json=payload, headers=csrf_headers(admin_client))
    assert response.status_code == 201, response.text
    return dict(response.json())


# --------------------------------------------------------------------------
# Steps and their recommended sources
# --------------------------------------------------------------------------


def test_create_resolves_recommended_sources_on_read(admin_client: TestClient) -> None:
    alpha = create_source(admin_client, "Alpha")
    bravo = create_source(admin_client, "Bravo")
    created = create_workflow(
        admin_client,
        {
            "slug": "verify-identity",
            "title": "Verify an identity",
            "objective": "Confirm a handle belongs to a person",
            "difficulty_level": "intermediate",
            "steps": [
                {
                    "title": "Collect",
                    "description": "Gather the handle",
                    "recommended_source_ids": [alpha["slug"], bravo["id"]],
                    "tips": "stay polite",
                },
                {
                    "title": "Cross-check",
                    "recommended_source_ids": [str(uuid4()), alpha["slug"]],
                },
            ],
        },
    )
    assert created["slug"] == "verify-identity"
    assert created["difficulty_level"] == "intermediate"
    assert [step["position"] for step in created["steps"]] == [0, 1]

    collect, cross_check = created["steps"]
    assert collect["recommended_source_ids"] == [alpha["slug"], bravo["id"]]
    # Slugs and UUIDs both resolve, in order, to full SourceListItem payloads.
    assert [(item["id"], item["slug"]) for item in collect["recommended_sources"]] == [
        (alpha["id"], "alpha"),
        (bravo["id"], "bravo"),
    ]
    assert collect["recommended_sources"][0]["homepage_url"] == "https://alpha.example.com/"
    assert collect["tips"] == "stay polite"
    # Unknown references are skipped, repeats deduplicated.
    assert [item["slug"] for item in cross_check["recommended_sources"]] == ["alpha"]

    # GET by slug resolves the same way.
    fetched = admin_client.get(f"{WORKFLOWS}/verify-identity")
    assert fetched.status_code == 200
    assert fetched.json()["steps"][0]["recommended_sources"][0]["id"] == alpha["id"]

    listed = admin_client.get(WORKFLOWS).json()
    assert listed["total"] == 1
    assert [workflow["slug"] for workflow in listed["items"]] == ["verify-identity"]
    # The list view does not resolve the steps' sources.
    assert listed["items"][0]["steps"][0]["recommended_sources"] == []


def test_create_validates_slug_and_uniqueness(admin_client: TestClient) -> None:
    invalid = admin_client.post(
        WORKFLOWS, json={"slug": "Not A Slug", "title": "x"}, headers=csrf_headers(admin_client)
    )
    assert invalid.status_code == 422
    create_workflow(admin_client, {"slug": "one-flow", "title": "One"})
    duplicate = admin_client.post(
        WORKFLOWS, json={"slug": "one-flow", "title": "Two"}, headers=csrf_headers(admin_client)
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "slug_taken"
    assert admin_client.get(f"{WORKFLOWS}/missing-flow").status_code == 404
    assert admin_client.get(f"{WORKFLOWS}/missing-flow").json()["code"] == "workflow_not_found"


# --------------------------------------------------------------------------
# Drafts
# --------------------------------------------------------------------------


def test_drafts_need_the_flag_and_an_administrator(
    admin_client: TestClient, api_token: Callable[..., str]
) -> None:
    create_workflow(admin_client, {"slug": "published-flow", "title": "Published"})
    create_workflow(admin_client, {"slug": "draft-flow", "title": "Draft", "is_published": False})

    # The administrator sees drafts only when asking for them.
    assert [w["slug"] for w in admin_client.get(WORKFLOWS).json()["items"]] == ["published-flow"]
    with_flag = admin_client.get(WORKFLOWS, params={"include_unpublished": "true"}).json()
    assert {w["slug"] for w in with_flag["items"]} == {"published-flow", "draft-flow"}

    assert admin_client.get(f"{WORKFLOWS}/draft-flow").status_code == 404
    visible = admin_client.get(f"{WORKFLOWS}/draft-flow", params={"include_unpublished": "true"})
    assert visible.status_code == 200
    assert visible.json()["is_published"] is False

    # A reader token never sees the draft, flag or not.
    reader = api_token(scopes=["sources:read"])
    with bearer_session(reader) as client:
        assert [w["slug"] for w in client.get(WORKFLOWS).json()["items"]] == ["published-flow"]
        flagged = client.get(WORKFLOWS, params={"include_unpublished": "true"}).json()
        assert [w["slug"] for w in flagged["items"]] == ["published-flow"]
        assert client.get(f"{WORKFLOWS}/published-flow").status_code == 200
        draft = client.get(f"{WORKFLOWS}/draft-flow", params={"include_unpublished": "true"})
        assert draft.status_code == 404
        # Only administrators may write workflows at all.
        denied = client.post(WORKFLOWS, json={"slug": "nope", "title": "Nope"})
        assert denied.status_code == 403
        assert denied.json()["code"] == "forbidden"


# --------------------------------------------------------------------------
# Update and delete
# --------------------------------------------------------------------------


def test_patch_replaces_the_steps(admin_client: TestClient, engine: Engine) -> None:
    alpha = create_source(admin_client, "Alpha")
    created = create_workflow(
        admin_client,
        {
            "slug": "patch-me",
            "title": "Before",
            "steps": [{"title": "One"}, {"title": "Two"}],
        },
    )
    assert [step["title"] for step in created["steps"]] == ["One", "Two"]

    patched = admin_client.patch(
        f"{WORKFLOWS}/patch-me",
        json={
            "title": "After",
            "is_published": False,
            "steps": [
                {
                    "title": "Solo",
                    "recommended_source_ids": [alpha["slug"]],
                    "precautions": "handle with care",
                }
            ],
        },
        headers=csrf_headers(admin_client),
    )
    assert patched.status_code == 200, patched.text
    body = patched.json()
    assert body["title"] == "After"
    assert body["is_published"] is False
    assert [step["title"] for step in body["steps"]] == ["Solo"]  # the old steps are gone
    assert body["steps"][0]["precautions"] == "handle with care"
    assert [item["slug"] for item in body["steps"][0]["recommended_sources"]] == ["alpha"]

    # The steps were replaced in the database, not just hidden.
    with Session(engine) as session:
        workflow = session.scalar(select(Workflow).where(Workflow.slug == "patch-me"))
        assert workflow is not None
        assert [(step.position, step.title) for step in workflow.steps] == [(0, "Solo")]
    # And the draft is now hidden from the plain read.
    assert admin_client.get(f"{WORKFLOWS}/patch-me").status_code == 404

    # Slug rules on update.
    create_workflow(admin_client, {"slug": "other-flow", "title": "Other"})
    taken = admin_client.patch(
        f"{WORKFLOWS}/patch-me", json={"slug": "other-flow"}, headers=csrf_headers(admin_client)
    )
    assert taken.status_code == 409
    renamed = admin_client.patch(
        f"{WORKFLOWS}/patch-me", json={"slug": "patched-me"}, headers=csrf_headers(admin_client)
    )
    assert renamed.status_code == 200
    assert renamed.json()["slug"] == "patched-me"
    assert admin_client.get(f"{WORKFLOWS}/patch-me").status_code == 404
    assert (
        admin_client.get(
            f"{WORKFLOWS}/patched-me", params={"include_unpublished": "true"}
        ).status_code
        == 200
    )

    deleted = admin_client.delete(f"{WORKFLOWS}/patched-me", headers=csrf_headers(admin_client))
    assert deleted.status_code == 204
    resurrected = admin_client.get(
        f"{WORKFLOWS}/patched-me", params={"include_unpublished": "true"}
    )
    assert resurrected.status_code == 404
