"""Source submissions: intake through a ``submissions:write`` token,
duplicate flagging, and the administrator review (approve / reject /
review alias).

The submitter's token is inserted directly with the helpers of
``app.security.tokens`` (generate + hash) so the API never mints it.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import Engine, insert, select
from sqlalchemy.orm import Session

from app.models import ApiToken, AuditLog, SourceRevision
from app.security.tokens import generate_api_token, hash_api_token
from tests.conftest import ADMIN_EMAIL, API, bearer_session, csrf_headers

SUBMISSIONS = f"{API}/submissions"
USER_PASSWORD = "Submitter123!"


def create_submitter(admin_client: TestClient, email: str) -> dict[str, Any]:
    response = admin_client.post(
        f"{API}/admin/users",
        json={"email": email, "password": USER_PASSWORD, "display_name": email.split("@")[0]},
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def mint_engine_token(engine: Engine, user_id: UUID, scopes: list[str]) -> str:
    """Insert an ``ApiToken`` row by hand (generate + hash); returns the plaintext."""
    plaintext, prefix, _ = generate_api_token()
    with engine.begin() as connection:
        connection.execute(
            insert(ApiToken).values(
                user_id=user_id,
                name="submitter token",
                prefix=prefix,
                token_hash=hash_api_token(plaintext),
                scopes=scopes,
            )
        )
    return plaintext


def submitter_token(admin_client: TestClient, engine: Engine, email: str) -> str:
    user = create_submitter(admin_client, email)
    return mint_engine_token(engine, UUID(user["id"]), ["submissions:read", "submissions:write"])


def create_source(admin_client: TestClient, name: str) -> dict[str, Any]:
    response = admin_client.post(
        f"{API}/sources",
        json={"name": name, "homepage_url": f"https://{name.lower()}.example.com/"},
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def create_category(admin_client: TestClient, slug: str, name: str) -> dict[str, Any]:
    response = admin_client.post(
        f"{API}/categories", json={"slug": slug, "name": name}, headers=csrf_headers(admin_client)
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def admin_id(admin_client: TestClient) -> str:
    users = admin_client.get(f"{API}/admin/users").json()["items"]
    return str(next(user["id"] for user in users if user["is_admin"]))


# --------------------------------------------------------------------------
# Intake
# --------------------------------------------------------------------------


def test_submission_intake_with_a_write_token(admin_client: TestClient, engine: Engine) -> None:
    token = submitter_token(admin_client, engine, "submitter-one@test.local")
    existing = create_source(admin_client, "Existing")
    with bearer_session(token) as client:
        created = client.post(
            SUBMISSIONS,
            json={
                "url": "https://new-tool.example.com/",
                "name": "New Tool",
                "category_slug": "dns",
                "tags": ["dns", "lookup"],
                "notes": "suggested by a colleague",
            },
        )
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["status"] == "pending"
        assert body["submitted_by"] == "manual"
        assert body["name"] == "New Tool"
        assert body["notes"] == "suggested by a colleague"
        assert body["source_id"] is None
        submitter = body["payload"]["submitter_id"]
        assert body["payload"] == {
            "submitter_id": submitter,
            "category_slug": "dns",
            "tags": ["dns", "lookup"],
        }

        # A URL already in the catalog (any spelling that normalizes alike).
        duplicate = client.post(
            SUBMISSIONS, json={"url": "https://EXISTING.example.com:443/?utm_source=social"}
        )
        assert duplicate.status_code == 201
        assert duplicate.json()["payload"]["duplicate_of"] == existing["id"]
        # ... but http and https stay distinct, so this one is not flagged.
        distinct = client.post(SUBMISSIONS, json={"url": "http://existing.example.com/"})
        assert distinct.json()["payload"].get("duplicate_of") is None

        # The submitter only ever sees their own submissions.
        listing = client.get(SUBMISSIONS).json()
        assert listing["total"] == 3
        assert client.get(f"{SUBMISSIONS}/{body['id']}").status_code == 200

        bad_url = client.post(SUBMISSIONS, json={"url": "ftp://nope.example.com/"})
        assert bad_url.status_code == 422

    # Another submitter's token sees nothing of the first one's work.
    other = submitter_token(admin_client, engine, "submitter-two@test.local")
    with bearer_session(other) as client:
        assert client.get(SUBMISSIONS).json()["total"] == 0
        assert client.get(f"{SUBMISSIONS}/{body['id']}").status_code == 404


def test_write_only_token_submits_without_the_read_scope(
    admin_client: TestClient, engine: Engine
) -> None:
    """POST /submissions needs submissions:write only; the read scope guards
    the listing and detail routes (it used to be a router-wide dependency,
    which locked write-only tokens out of the intake)."""
    user = create_submitter(admin_client, "submitter-write@test.local")
    token = mint_engine_token(engine, UUID(user["id"]), ["submissions:write"])
    with bearer_session(token) as client:
        created = client.post(
            SUBMISSIONS,
            json={"url": "https://write-only.example.com/", "name": "Write Only"},
        )
        assert created.status_code == 201, created.text
        assert created.json()["status"] == "pending"

        denied = client.get(SUBMISSIONS)
        assert denied.status_code == 403, denied.text
        assert denied.json()["code"] == "insufficient_scope"
        assert client.get(f"{SUBMISSIONS}/{created.json()['id']}").status_code == 403


# --------------------------------------------------------------------------
# Review
# --------------------------------------------------------------------------


def test_approve_creates_the_source_and_records_everything(
    admin_client: TestClient, engine: Engine
) -> None:
    token = submitter_token(admin_client, engine, "submitter-three@test.local")
    create_category(admin_client, "dns", "DNS")
    with bearer_session(token) as client:
        created = client.post(
            SUBMISSIONS,
            json={
                "url": "https://approved.example.com/",
                "name": "Approved Tool",
                "category_slug": "dns",
                "tags": ["dns"],
            },
        ).json()

    response = admin_client.post(
        f"{SUBMISSIONS}/{created['id']}/approve", headers=csrf_headers(admin_client)
    )
    assert response.status_code == 200, response.text
    reviewed = response.json()
    assert reviewed["status"] == "approved"
    assert reviewed["source_id"] is not None
    assert reviewed["reviewer_id"] == admin_id(admin_client)
    assert reviewed["reviewed_at"] is not None

    source = admin_client.get(f"{API}/sources/{reviewed['source_id']}").json()
    assert source["name"] == "Approved Tool"
    assert source["homepage_url"] == "https://approved.example.com/"
    assert source["discovery_origin"] == "manual"
    assert source["verification_status"] == "unverified"
    assert [category["slug"] for category in source["categories"]] == ["dns"]
    assert [tag["slug"] for tag in source["tags"]] == ["dns"]

    with Session(engine) as session:
        revisions = session.scalars(
            select(SourceRevision).where(SourceRevision.source_id == UUID(reviewed["source_id"]))
        ).all()
        assert [revision.revision for revision in revisions] == [1]
        assert revisions[0].changed_by == ADMIN_EMAIL
        assert revisions[0].change_reason == "created"
        audits = session.scalars(select(AuditLog).where(AuditLog.entity_type == "submission")).all()
    actions = {audit.action: audit for audit in audits}
    assert set(actions) == {"submission.create", "submission.approve"}
    assert actions["submission.approve"].entity_id == created["id"]
    assert actions["submission.approve"].details["slug"] == source["slug"]

    # Already reviewed: no second decision.
    twice = admin_client.post(
        f"{SUBMISSIONS}/{created['id']}/approve", headers=csrf_headers(admin_client)
    )
    assert twice.status_code == 409
    assert twice.json()["code"] == "submission_already_reviewed"
    assert admin_client.get(f"{SUBMISSIONS}/{uuid4()}").status_code == 404


def test_reject_records_the_reason_and_tolerates_an_empty_body(
    admin_client: TestClient,
) -> None:
    first = admin_client.post(
        SUBMISSIONS,
        json={"url": "https://rejected.example.com/", "name": "Rejected Tool"},
        headers=csrf_headers(admin_client),
    ).json()
    rejected = admin_client.post(
        f"{SUBMISSIONS}/{first['id']}/reject",
        json={"reason": "already covered"},
        headers=csrf_headers(admin_client),
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["rejection_reason"] == "already covered"
    assert rejected.json()["reviewer_id"] == admin_id(admin_client)

    # Regression: no body at all is accepted, not a 422.
    second = admin_client.post(
        SUBMISSIONS,
        json={"url": "https://bodyless.example.com/", "name": "No Reason"},
        headers=csrf_headers(admin_client),
    ).json()
    bodyless = admin_client.post(
        f"{SUBMISSIONS}/{second['id']}/reject", headers=csrf_headers(admin_client)
    )
    assert bodyless.status_code == 200, bodyless.text
    assert bodyless.json()["status"] == "rejected"
    assert bodyless.json()["rejection_reason"] is None

    # No source was ever created for a rejected URL.
    names = [
        item["name"]
        for item in admin_client.get(f"{API}/sources", params={"per_page": 100}).json()["items"]
    ]
    assert names == []


def test_review_alias_approves_and_rejects(admin_client: TestClient) -> None:
    approved = admin_client.post(
        SUBMISSIONS,
        json={"url": "https://alias-approve.example.com/", "name": "Alias Approve"},
        headers=csrf_headers(admin_client),
    ).json()
    rejected = admin_client.post(
        SUBMISSIONS,
        json={"url": "https://alias-reject.example.com/", "name": "Alias Reject"},
        headers=csrf_headers(admin_client),
    ).json()

    ok = admin_client.post(
        f"{SUBMISSIONS}/{approved['id']}/review",
        json={"action": "approve"},
        headers=csrf_headers(admin_client),
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "approved"
    assert ok.json()["source_id"] is not None

    ko = admin_client.post(
        f"{SUBMISSIONS}/{rejected['id']}/review",
        json={"action": "reject", "reason": "out of scope"},
        headers=csrf_headers(admin_client),
    )
    assert ko.status_code == 200, ko.text
    assert ko.json()["status"] == "rejected"
    assert ko.json()["rejection_reason"] == "out of scope"

    invalid = admin_client.post(
        f"{SUBMISSIONS}/{rejected['id']}/review",
        json={"action": "maybe"},
        headers=csrf_headers(admin_client),
    )
    assert invalid.status_code == 422
    again = admin_client.post(
        f"{SUBMISSIONS}/{approved['id']}/review",
        json={"action": "reject"},
        headers=csrf_headers(admin_client),
    )
    assert again.status_code == 409  # already reviewed


def test_review_requires_an_administrator(admin_client: TestClient, engine: Engine) -> None:
    token = submitter_token(admin_client, engine, "submitter-four@test.local")
    with bearer_session(token) as client:
        created = client.post(
            SUBMISSIONS, json={"url": "https://guarded.example.com/", "name": "Guarded"}
        ).json()
        for action in ("approve", "reject"):
            denied = client.post(f"{SUBMISSIONS}/{created['id']}/{action}")
            assert denied.status_code == 403, denied.text
            assert denied.json()["code"] == "forbidden"
        denied = client.post(f"{SUBMISSIONS}/{created['id']}/review", json={"action": "approve"})
        assert denied.status_code == 403
        assert denied.json()["code"] == "forbidden"
        # The submission itself is still readable by its author.
        assert client.get(f"{SUBMISSIONS}/{created['id']}").status_code == 200
        assert client.get(SUBMISSIONS).json()["total"] == 1
