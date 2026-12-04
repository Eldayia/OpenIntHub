"""Source submissions: intake through a ``submissions:write`` token,
duplicate flagging, and the administrator review (approve / reject /
review alias), including the dispatch on ``payload['kind']`` for the
submissions the MCP write tools create.

The submitter's token is inserted directly with the helpers of
``app.security.tokens`` (generate + hash) so the API never mints it.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, insert, select
from sqlalchemy.orm import Session

from app.models import (
    ApiToken,
    AuditLog,
    Category,
    PersonalNote,
    Source,
    SourceRevision,
    SourceSubmission,
    SubmissionOrigin,
)
from app.security.tokens import generate_api_token, hash_api_token
from app.services.submissions import REVIEW_NOTE_MAX_CHARS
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
        assert body["kind"] == "source"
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
        assert {item["kind"] for item in listing["items"]} == {"source"}
        detail = client.get(f"{SUBMISSIONS}/{body['id']}")
        assert detail.status_code == 200
        assert detail.json()["kind"] == "source"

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
    assert actions["submission.approve"].details == {
        "kind": "source",
        "source_id": reviewed["source_id"],
        "slug": source["slug"],
    }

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


# --------------------------------------------------------------------------
# Review of tagged submissions (``payload['kind']``, set by the MCP write tools)
# --------------------------------------------------------------------------


def hermes_submission(
    engine: Engine, *, url: str, name: str | None, kind: str | None, **extra: Any
) -> UUID:
    """Insert by hand a submission as the MCP write tools leave it (tagged
    ``payload['kind']``, which the REST intake cannot set); returns its id.
    ``kind=None`` leaves the tag out, like the REST intake and the extension."""
    submission_id = uuid4()
    payload: dict[str, Any] = {"submitter_id": str(uuid4()), **extra}
    if kind is not None:
        payload["kind"] = kind
    with engine.begin() as connection:
        connection.execute(
            insert(SourceSubmission).values(
                id=submission_id,
                submitted_by=SubmissionOrigin.HERMES,
                url=url,
                name=name,
                payload=payload,
            )
        )
    return submission_id


def approve(admin_client: TestClient, submission_id: UUID) -> Any:
    """The administrator's approve call (CSRF header in place)."""
    return admin_client.post(
        f"{SUBMISSIONS}/{submission_id}/approve", headers=csrf_headers(admin_client)
    )


def approval_audit(engine: Engine, submission_id: UUID) -> AuditLog:
    with Session(engine) as session:
        return session.scalars(
            select(AuditLog).where(
                AuditLog.action == "submission.approve", AuditLog.entity_id == str(submission_id)
            )
        ).one()


def count_rows(engine: Engine, model: type[Any]) -> int:
    """Rows of ``model`` as committed in the scratch database."""
    with Session(engine) as session:
        return int(session.scalar(select(func.count()).select_from(model)) or 0)


def source_revisions(engine: Engine, source_id: UUID) -> list[SourceRevision]:
    with Session(engine) as session:
        return list(
            session.scalars(
                select(SourceRevision)
                .where(SourceRevision.source_id == source_id)
                .order_by(SourceRevision.revision)
            )
        )


@pytest.mark.parametrize("kind", [None, "source"])
def test_approve_creates_the_source_for_untagged_and_source_submissions(
    admin_client: TestClient, engine: Engine, kind: str | None
) -> None:
    """No ``kind`` (REST intake, browser extension) and ``kind=source`` both
    take the original path: the source is created."""
    create_category(admin_client, "dns", "DNS")
    submission_id = hermes_submission(
        engine,
        url="https://proposed.example.com/",
        name="Proposed",
        kind=kind,
        category_slug="dns",
        tags=["dns"],
    )

    response = approve(admin_client, submission_id)
    assert response.status_code == 200, response.text
    reviewed = response.json()
    assert reviewed["status"] == "approved"
    assert reviewed["kind"] == "source"
    assert reviewed["source_id"] is not None

    source = admin_client.get(f"{API}/sources/{reviewed['source_id']}").json()
    assert source["name"] == "Proposed"
    assert source["homepage_url"] == "https://proposed.example.com/"
    assert [category["slug"] for category in source["categories"]] == ["dns"]
    assert [tag["slug"] for tag in source["tags"]] == ["dns"]
    assert count_rows(engine, Source) == 1
    assert approval_audit(engine, submission_id).details == {
        "kind": "source",
        "source_id": reviewed["source_id"],
        "slug": source["slug"],
    }


def test_approve_update_applies_the_field_without_duplicating_the_source(
    admin_client: TestClient, engine: Engine
) -> None:
    """Regression: an ``update`` suggestion used to be approved like a new
    source, which duplicated its target under a fresh slug."""
    existing = create_source(admin_client, "Existing")
    source_id = UUID(existing["id"])
    submission_id = hermes_submission(
        engine,
        url=existing["homepage_url"],
        name="Existing",
        kind="update",
        source_id=str(source_id),
        field="description",
        value="Suggested by Hermes",
        justification="clearer summary",
    )

    response = approve(admin_client, submission_id)
    assert response.status_code == 200, response.text
    reviewed = response.json()
    assert reviewed["status"] == "approved"
    assert reviewed["source_id"] == existing["id"]

    # An approved suggestion is an administrator edit.
    source = admin_client.get(f"{API}/sources/{source_id}").json()
    assert source["description"] == "Suggested by Hermes"
    assert source["user_modified"] is True
    revisions = source_revisions(engine, source_id)
    assert [revision.revision for revision in revisions] == [1, 2]
    assert revisions[1].changed_by == ADMIN_EMAIL
    assert count_rows(engine, Source) == 1
    assert approval_audit(engine, submission_id).details == {
        "kind": "update",
        "source_id": existing["id"],
        "slug": existing["slug"],
        "field": "description",
    }


def test_approve_update_refuses_what_a_patch_would_refuse(
    admin_client: TestClient, engine: Engine
) -> None:
    """The field must be editable and the value valid; either refusal is a 422
    that leaves the submission pending and the source untouched."""
    existing = create_source(admin_client, "Guarded")
    cases = [
        ("is_archived", True, "unsupported_field"),  # a suggestion cannot archive
        ("name", None, "validation_error"),  # NOT NULL column
        ("homepage_url", "not-a-url", "validation_error"),  # pydantic
    ]
    for field, value, code in cases:
        submission_id = hermes_submission(
            engine,
            url=existing["homepage_url"],
            name="Guarded",
            kind="update",
            source_id=existing["id"],
            field=field,
            value=value,
            justification="try",
        )
        response = approve(admin_client, submission_id)
        assert response.status_code == 422, (field, response.text)
        assert response.json()["code"] == code, field
        assert admin_client.get(f"{SUBMISSIONS}/{submission_id}").json()["status"] == "pending"

    # A pydantic failure keeps the request-validation shape.
    last = approve(admin_client, submission_id)
    assert last.json()["errors"] == [
        {
            "field": "homepage_url",
            "message": "Value error, must be an absolute http:// or https:// URL",
        }
    ]
    assert admin_client.get(f"{API}/sources/{existing['id']}").json() == existing
    assert count_rows(engine, Source) == 1
    assert len(source_revisions(engine, UUID(existing["id"]))) == 1


def test_approve_category_creates_the_category_and_never_a_source(
    admin_client: TestClient, engine: Engine
) -> None:
    """Regression: a ``category`` suggestion used to be approved as a source
    whose homepage was ``openint://category/<slug>``."""
    parent = create_category(admin_client, "social-media", "Social Media")
    by_slug = hermes_submission(
        engine,
        url="openint://category/twitter",
        name="Twitter",
        kind="category",
        slug="twitter",
        parent_slug="social-media",
        justification="nest it",
    )
    by_id = hermes_submission(
        engine,
        url="openint://category/instagram",
        name="Instagram",
        kind="category",
        slug="instagram",
        parent_slug=None,
        parent_id=parent["id"],
    )
    root = hermes_submission(
        engine,
        url="openint://category/datasets",
        name=None,
        kind="category",
        slug="datasets",
        justification="",
    )

    for submission_id in (by_slug, by_id, root):
        response = approve(admin_client, submission_id)
        assert response.status_code == 200, response.text
        reviewed = response.json()
        assert reviewed["status"] == "approved"
        assert reviewed["source_id"] is None

    with Session(engine) as session:
        parents = dict(session.execute(select(Category.slug, Category.parent_id)).all())
        datasets = session.scalars(select(Category).where(Category.slug == "datasets")).one()
    assert parents == {
        "social-media": None,
        "twitter": UUID(parent["id"]),
        "instagram": UUID(parent["id"]),
        "datasets": None,
    }
    assert datasets.name == "datasets"  # the slug stands in for the missing name
    assert count_rows(engine, Source) == 0
    assert approval_audit(engine, root).details == {
        "kind": "category",
        "slug": "datasets",
        "name": "datasets",
    }


def test_approve_category_keeps_the_slug_collision_error(
    admin_client: TestClient, engine: Engine
) -> None:
    """A taken slug keeps ``create_category``'s own 409: the administrator
    rejects the suggestion instead."""
    create_category(admin_client, "dns", "DNS")
    submission_id = hermes_submission(
        engine,
        url="openint://category/dns",
        name="Domain Name System",
        kind="category",
        slug="dns",
        justification="",
    )

    response = approve(admin_client, submission_id)
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "slug_taken"
    assert admin_client.get(f"{SUBMISSIONS}/{submission_id}").json()["status"] == "pending"
    assert count_rows(engine, Category) == 1
    assert count_rows(engine, Source) == 0


def test_approve_note_and_evidence_write_a_note_for_the_reviewing_administrator(
    admin_client: TestClient, engine: Engine
) -> None:
    existing = create_source(admin_client, "Noted")
    source_id = UUID(existing["id"])
    note_id = hermes_submission(
        engine,
        url=existing["homepage_url"],
        name="Noted",
        kind="note",
        source_id=str(source_id),
        note="The search API needs a key.",
    )
    evidence = {"final_url": "https://noted.example.com/login", "redirects": 1, "free": False}
    evidence_id = hermes_submission(
        engine,
        url=existing["homepage_url"],
        name="Noted",
        kind="evidence",
        source_id=str(source_id),
        evidence=evidence,
        note="No longer open",
    )
    bare_id = hermes_submission(
        engine,
        url=existing["homepage_url"],
        name="Noted",
        kind="evidence",
        source_id=str(source_id),
        evidence={"tls": "ok"},
    )

    for submission_id in (note_id, evidence_id, bare_id):
        response = approve(admin_client, submission_id)
        assert response.status_code == 200, response.text
        assert response.json()["source_id"] == existing["id"]

    notes = admin_client.get(f"{API}/sources/{source_id}/notes").json()
    assert len(notes) == 3
    assert {(note["user_id"], note["is_private"], note["title"]) for note in notes} == {
        (admin_id(admin_client), False, "Note Hermes")
    }
    # The optional comment comes first, then the evidence as pretty-printed
    # JSON (JSONB reorders object keys, so compare the parsed object).
    contents = {note["content"] for note in notes}
    assert "The search API needs a key." in contents
    assert json.dumps({"tls": "ok"}, indent=2, ensure_ascii=False) in contents
    commented = next(content for content in contents if content.startswith("No longer open\n\n"))
    assert json.loads(commented.split("\n\n", 1)[1]) == evidence
    assert '  "final_url": "https://noted.example.com/login"' in commented
    assert count_rows(engine, Source) == 1
    approval = approval_audit(engine, evidence_id)
    assert approval.details["kind"] == "evidence"
    assert approval.details["note_id"] in {note["id"] for note in notes}


def test_approve_broken_flags_the_source_without_archiving_it(
    admin_client: TestClient, engine: Engine
) -> None:
    existing = create_source(admin_client, "Broken")
    source_id = UUID(existing["id"])
    submission_id = hermes_submission(
        engine,
        url=existing["homepage_url"],
        name="Broken",
        kind="broken",
        source_id=str(source_id),
        reason="DNS NXDOMAIN",
        observed_at="2026-12-04T10:00:00Z",
    )

    response = approve(admin_client, submission_id)
    assert response.status_code == 200, response.text
    assert response.json()["source_id"] == existing["id"]

    source = admin_client.get(f"{API}/sources/{source_id}").json()
    assert source["availability_status"] == "temporarily_unavailable"
    assert source["is_archived"] is False
    assert source["user_modified"] is False
    revisions = source_revisions(engine, source_id)
    assert [revision.revision for revision in revisions] == [1, 2]
    assert revisions[1].change_reason == "broken source confirmed on review"
    assert revisions[1].changed_by == ADMIN_EMAIL
    assert count_rows(engine, Source) == 1
    assert approval_audit(engine, submission_id).details == {
        "kind": "broken",
        "source_id": existing["id"],
        "slug": existing["slug"],
        "availability_status": "temporarily_unavailable",
    }


def test_approve_refuses_unknown_kinds_and_missing_targets(
    admin_client: TestClient, engine: Engine
) -> None:
    unknown = hermes_submission(
        engine, url="https://merge.example.com/", name="Merge", kind="merge"
    )
    response = approve(admin_client, unknown)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "unsupported_submission_kind"
    assert admin_client.get(f"{SUBMISSIONS}/{unknown}").json()["status"] == "pending"

    # Every kind acting on a source answers 409 when the named source is
    # gone, and 422 ``invalid_submission`` naming ``source_id`` when the
    # payload never names a target at all.
    for kind in ("update", "note", "evidence", "broken"):
        for source_id in (str(uuid4()), None):
            extra = {"source_id": source_id} if source_id is not None else {}
            submission_id = hermes_submission(
                engine,
                url="https://orphan.example.com/",
                name="Orphan",
                kind=kind,
                field="description",
                value="x",
                note="n",
                evidence={"a": 1},
                reason="r",
                **extra,
            )
            response = approve(admin_client, submission_id)
            assert response.status_code == (409 if source_id else 422), (kind, response.text)
            body = response.json()
            if source_id is None:
                assert body["code"] == "invalid_submission", kind
                assert "source_id" in body["detail"], kind
            else:
                assert body["code"] == "source_not_found", kind
            assert admin_client.get(f"{SUBMISSIONS}/{submission_id}").json()["status"] == "pending"

    assert count_rows(engine, Source) == 0
    assert count_rows(engine, PersonalNote) == 0
    with Session(engine) as session:
        approved = session.scalars(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == "submission.approve")
        ).one()
    assert approved == 0


def test_approve_refuses_payloads_missing_what_their_kind_needs(
    admin_client: TestClient, engine: Engine
) -> None:
    """A tagged submission whose payload lacks a key its branch needs is
    malformed: 422 ``invalid_submission`` naming the key, nothing written
    (an ``evidence`` submission without its key used to create a note
    containing ``null``)."""
    existing = create_source(admin_client, "Fragile")
    cases = [
        ("update", "source_id", {"field": "description", "value": "x"}),
        ("update", "field", {"source_id": existing["id"], "value": "x"}),
        ("update", "value", {"source_id": existing["id"], "field": "description"}),
        ("note", "note", {"source_id": existing["id"], "note": "   "}),
        ("evidence", "evidence", {"source_id": existing["id"], "note": "no key"}),
        ("broken", "source_id", {}),
        ("category", "slug", {}),
    ]
    for kind, key, extra in cases:
        url = "openint://category/unnamed" if kind == "category" else existing["homepage_url"]
        submission_id = hermes_submission(engine, url=url, name="Fragile", kind=kind, **extra)
        response = approve(admin_client, submission_id)
        assert response.status_code == 422, (kind, key, response.text)
        body = response.json()
        assert body["code"] == "invalid_submission", (kind, key)
        assert key in body["detail"], (kind, key, body["detail"])
        assert admin_client.get(f"{SUBMISSIONS}/{submission_id}").json()["status"] == "pending"

    # Nothing was written: no note, no category, no new source, and the
    # target keeps the single revision its creation wrote.
    assert count_rows(engine, Source) == 1
    assert count_rows(engine, PersonalNote) == 0
    assert count_rows(engine, Category) == 0
    assert len(source_revisions(engine, UUID(existing["id"]))) == 1


@pytest.mark.parametrize(
    "source_id",
    [7, True, None, ["x"], {"id": "x"}],
    ids=["int", "bool", "null", "array", "object"],
)
def test_approve_refuses_a_target_that_is_not_a_uuid_string(
    admin_client: TestClient, engine: Engine, source_id: Any
) -> None:
    """``payload['source_id']`` must name its target with a string: any other
    JSON type is a malformed payload (422 ``invalid_submission``), not a
    missing source (it used to answer 409 ``source_not_found``)."""
    existing = create_source(admin_client, "Mistyped")
    submission_id = hermes_submission(
        engine,
        url=existing["homepage_url"],
        name="Mistyped",
        kind="update",
        source_id=source_id,
        field="description",
        value="x",
    )

    response = approve(admin_client, submission_id)
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "invalid_submission"
    assert body["detail"] == "Invalid submission: 'source_id' must be a UUID string"
    assert admin_client.get(f"{SUBMISSIONS}/{submission_id}").json()["status"] == "pending"

    # Nothing was written: no source was touched and nothing was approved.
    assert admin_client.get(f"{API}/sources/{existing['id']}").json() == existing
    assert len(source_revisions(engine, UUID(existing["id"]))) == 1
    assert count_rows(engine, Source) == 1


def test_approve_refuses_a_note_over_the_cap(admin_client: TestClient, engine: Engine) -> None:
    """A ``note`` longer than ``REVIEW_NOTE_MAX_CHARS`` characters is refused
    (an MCP caller can carry up to the 1 MiB request body in it): 422 and no
    note row. Exactly the cap is still a note."""
    existing = create_source(admin_client, "Capped")
    common: dict[str, Any] = {
        "url": existing["homepage_url"],
        "name": "Capped",
        "kind": "note",
        "source_id": existing["id"],
    }

    too_long = hermes_submission(engine, **common, note="x" * (REVIEW_NOTE_MAX_CHARS + 1))
    response = approve(admin_client, too_long)
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "invalid_submission"
    assert body["detail"] == "Invalid submission: 'note' is longer than 32000 characters"
    assert admin_client.get(f"{SUBMISSIONS}/{too_long}").json()["status"] == "pending"
    assert count_rows(engine, PersonalNote) == 0

    # Exactly the cap is still a note.
    at_cap = hermes_submission(engine, **common, note="x" * REVIEW_NOTE_MAX_CHARS)
    assert approve(admin_client, at_cap).status_code == 200
    assert count_rows(engine, PersonalNote) == 1


@pytest.mark.parametrize(
    "extra",
    [
        # 40 keys of 1000 characters: about 40 kB once rendered.
        {"evidence": {f"k{i:02d}": "x" * 1000 for i in range(40)}},
        # Under the cap each, over it once the comment precedes the JSON.
        {"evidence": {"k": "x" * 20_000}, "note": "y" * 20_000},
    ],
    ids=["object", "with-comment"],
)
def test_approve_refuses_evidence_rendering_over_the_cap(
    admin_client: TestClient, engine: Engine, extra: dict[str, Any]
) -> None:
    """The ``evidence`` object is measured once pretty-printed, with its
    optional comment: more than ``REVIEW_NOTE_MAX_CHARS`` characters is 422
    and no note row."""
    existing = create_source(admin_client, "Capped")
    submission_id = hermes_submission(
        engine,
        url=existing["homepage_url"],
        name="Capped",
        kind="evidence",
        source_id=existing["id"],
        **extra,
    )

    response = approve(admin_client, submission_id)
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "invalid_submission"
    assert body["detail"] == "Invalid submission: 'evidence' renders to more than 32000 characters"
    assert admin_client.get(f"{SUBMISSIONS}/{submission_id}").json()["status"] == "pending"
    assert count_rows(engine, PersonalNote) == 0


def test_reject_leaves_the_target_untouched_whatever_the_kind(
    admin_client: TestClient, engine: Engine
) -> None:
    existing = create_source(admin_client, "Kept")
    cases = [
        ("update", {"source_id": existing["id"], "field": "description", "value": "changed"}),
        ("broken", {"source_id": existing["id"], "reason": "gone"}),
        ("note", {"source_id": existing["id"], "note": "n"}),
        ("evidence", {"source_id": existing["id"], "evidence": {"a": 1}}),
        ("category", {"slug": "new"}),
        ("merge", {}),
    ]
    for kind, extra in cases:
        url = "openint://category/new" if kind == "category" else existing["homepage_url"]
        submission_id = hermes_submission(engine, url=url, name="Kept", kind=kind, **extra)
        response = admin_client.post(
            f"{SUBMISSIONS}/{submission_id}/reject",
            json={"reason": "not convinced"},
            headers=csrf_headers(admin_client),
        )
        assert response.status_code == 200, (kind, response.text)
        reviewed = response.json()
        assert reviewed["status"] == "rejected"
        assert reviewed["rejection_reason"] == "not convinced"
        assert reviewed["source_id"] is None

    assert admin_client.get(f"{API}/sources/{existing['id']}").json() == existing
    assert count_rows(engine, Source) == 1
    assert count_rows(engine, PersonalNote) == 0
    assert count_rows(engine, Category) == 0
