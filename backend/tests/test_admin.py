"""Administrator endpoints: user accounts, scheduled jobs, application
settings, every API token, the audit feed and the verification views."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, insert
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.models import (
    ApiToken,
    AppSetting,
    CheckType,
    JobQueue,
    JobStatus,
    ScheduledJob,
    SourceVerification,
)
from app.schemas.admin import AdminUserUpdate
from app.security.tokens import AuthContext, generate_api_token, hash_api_token
from app.services.admin import update_user
from app.services.users import create_user
from tests.conftest import (
    ADMIN_EMAIL,
    API,
    bearer_session,
    create_app,
    csrf_headers,
    login,
)

ADMIN = f"{API}/admin"
CHANGES = f"{API}/changes"
VERIFICATION = f"{API}/verification"
USER_PASSWORD = "NewbiePass123!"


def create_category(admin_client: TestClient, slug: str, name: str) -> dict[str, Any]:
    response = admin_client.post(
        f"{API}/categories", json={"slug": slug, "name": name}, headers=csrf_headers(admin_client)
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def create_source(admin_client: TestClient, name: str) -> dict[str, Any]:
    response = admin_client.post(
        f"{API}/sources",
        json={"name": name, "homepage_url": f"https://{name.lower()}.example.com/"},
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def mint_engine_token(engine: Engine, user_id: UUID, scopes: list[str]) -> str:
    """Insert an ``ApiToken`` row by hand (generate + hash); returns the
    plaintext. ``POST /tokens`` is admin-only, so a non-admin user's token
    cannot be minted through the API."""
    plaintext, prefix, _ = generate_api_token()
    with engine.begin() as connection:
        connection.execute(
            insert(ApiToken).values(
                user_id=user_id,
                name="claimed",
                prefix=prefix,
                token_hash=hash_api_token(plaintext),
                scopes=scopes,
            )
        )
    return plaintext


# --------------------------------------------------------------------------
# User accounts
# --------------------------------------------------------------------------


def test_user_accounts_list_create_update(admin_client: TestClient) -> None:
    listing = admin_client.get(f"{ADMIN}/users").json()
    assert listing["total"] == 1
    admin = listing["items"][0]
    assert (admin["email"], admin["is_admin"], admin["is_active"]) == (ADMIN_EMAIL, True, True)

    created = admin_client.post(
        f"{ADMIN}/users",
        json={"email": "newbie@test.local", "password": USER_PASSWORD, "display_name": "Newbie"},
        headers=csrf_headers(admin_client),
    )
    assert created.status_code == 201, created.text
    assert created.json()["is_admin"] is False
    assert created.json()["is_active"] is True
    user_id = created.json()["id"]

    taken = admin_client.post(
        f"{ADMIN}/users",
        json={"email": "NEWBIE@test.local", "password": "WhateverPass1!"},
        headers=csrf_headers(admin_client),
    )
    assert taken.status_code == 409
    assert taken.json()["code"] == "email_taken"
    for payload in (
        {"email": "not-an-email", "password": "WhateverPass1!"},
        {"email": "short@test.local", "password": "short"},
    ):
        rejected = admin_client.post(
            f"{ADMIN}/users", json=payload, headers=csrf_headers(admin_client)
        )
        assert rejected.status_code == 422, payload
        assert rejected.json()["code"] == "validation_error"

    updated = admin_client.patch(
        f"{ADMIN}/users/{user_id}",
        json={"display_name": "Renamed", "password": "AnotherPass123!"},
        headers=csrf_headers(admin_client),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["display_name"] == "Renamed"

    # The new password signs the account in...
    with TestClient(create_app()) as client:
        login(client, email="newbie@test.local", password="AnotherPass123!")

    deactivated = admin_client.patch(
        f"{ADMIN}/users/{user_id}", json={"is_active": False}, headers=csrf_headers(admin_client)
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    # ... and a deactivated account cannot.
    with TestClient(create_app()) as client:
        refused = client.post(
            f"{API}/auth/login",
            json={"email": "newbie@test.local", "password": "AnotherPass123!"},
        )
        assert refused.status_code == 401

    missing = admin_client.patch(
        f"{ADMIN}/users/{uuid4()}",
        json={"display_name": "Ghost"},
        headers=csrf_headers(admin_client),
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "user_not_found"


def test_admin_cannot_deactivate_themselves(admin_client: TestClient) -> None:
    admin = admin_client.get(f"{ADMIN}/users").json()["items"][0]
    response = admin_client.patch(
        f"{ADMIN}/users/{admin['id']}",
        json={"is_active": False},
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 422
    assert response.json()["code"] == "cannot_deactivate_self"
    # The account was untouched by the refused request.
    assert admin_client.get(f"{ADMIN}/users").json()["items"][0]["is_active"] is True


def test_the_last_admin_cannot_be_demoted(admin_client: TestClient) -> None:
    admin = admin_client.get(f"{ADMIN}/users").json()["items"][0]
    demoted = admin_client.patch(
        f"{ADMIN}/users/{admin['id']}", json={"is_admin": False}, headers=csrf_headers(admin_client)
    )
    assert demoted.status_code == 422
    assert demoted.json()["code"] == "last_admin"
    assert admin_client.get(f"{ADMIN}/users").json()["items"][0]["is_admin"] is True

    # Once a second active administrator exists, either may step down.
    second = admin_client.post(
        f"{ADMIN}/users",
        json={"email": "second@test.local", "password": USER_PASSWORD, "is_admin": True},
        headers=csrf_headers(admin_client),
    )
    assert second.status_code == 201, second.text
    assert second.json()["is_admin"] is True
    stepped_down = admin_client.patch(
        f"{ADMIN}/users/{admin['id']}", json={"is_admin": False}, headers=csrf_headers(admin_client)
    )
    assert stepped_down.status_code == 200, stepped_down.text
    assert stepped_down.json()["is_admin"] is False


def test_update_user_keeps_an_active_admin(db: Session) -> None:
    # Through the API the sole active administrator is always the caller
    # (``cannot_deactivate_self`` answers first), so the rule is exercised
    # on the service directly.
    admin = create_user(db, email="sole-admin@test.local", password=USER_PASSWORD, is_admin=True)
    other = create_user(db, email="plain@test.local", password=USER_PASSWORD)
    as_other = AuthContext(other)
    as_admin = AuthContext(admin)

    # The last active administrator: neither demotion nor deactivation.
    payloads: list[dict[str, Any]] = [{"is_admin": False}, {"is_active": False}]
    for payload in payloads:
        with pytest.raises(ApiError) as refused:
            update_user(db, admin, AdminUserUpdate(**payload), actor=as_other)
        assert refused.value.status_code == 422
        assert refused.value.code == "last_admin"
    assert (admin.is_admin, admin.is_active) == (True, True)

    # Promoting another account lifts the rule...
    update_user(db, other, AdminUserUpdate(is_admin=True), actor=as_other)
    assert update_user(db, admin, AdminUserUpdate(is_admin=False), actor=as_other).is_admin is False
    # ... and the remaining active administrator cannot be deactivated.
    with pytest.raises(ApiError) as refused:
        update_user(db, other, AdminUserUpdate(is_active=False), actor=as_admin)
    assert refused.value.code == "last_admin"

    # An administrator who is already inactive may still be demoted.
    update_user(db, admin, AdminUserUpdate(is_admin=True), actor=as_admin)
    update_user(db, admin, AdminUserUpdate(is_active=False), actor=as_other)
    demoted = update_user(db, admin, AdminUserUpdate(is_admin=False), actor=as_admin)
    assert (demoted.is_admin, demoted.is_active) == (False, False)


# --------------------------------------------------------------------------
# Scheduled jobs and application settings
# --------------------------------------------------------------------------


def test_scheduled_job_updates_validate_the_cron(admin_client: TestClient, engine: Engine) -> None:
    job_id = uuid4()
    with engine.begin() as connection:
        connection.execute(
            insert(ScheduledJob).values(
                id=job_id,
                job_type="verify_priority",
                schedule_cron="0 4 * * *",
                next_run_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )

    listed = admin_client.get(f"{ADMIN}/jobs").json()
    assert [job["id"] for job in listed["items"]] == [str(job_id)]
    assert listed["items"][0]["enabled"] is True

    invalid = admin_client.patch(
        f"{ADMIN}/jobs/{job_id}",
        json={"schedule_cron": "not a cron"},
        headers=csrf_headers(admin_client),
    )
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "invalid_cron"
    assert admin_client.get(f"{ADMIN}/jobs").json()["items"][0]["schedule_cron"] == "0 4 * * *"

    updated = admin_client.patch(
        f"{ADMIN}/jobs/{job_id}",
        json={"schedule_cron": "30 3 * * *", "enabled": False},
        headers=csrf_headers(admin_client),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["schedule_cron"] == "30 3 * * *"
    assert updated.json()["enabled"] is False
    assert updated.json()["next_run_at"] is not None  # recomputed from the new cron

    missing = admin_client.patch(
        f"{ADMIN}/jobs/{uuid4()}", json={"enabled": True}, headers=csrf_headers(admin_client)
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "scheduled_job_not_found"


def test_settings_toggle_persists_across_reads(admin_client: TestClient, engine: Engine) -> None:
    before = admin_client.get(f"{ADMIN}/settings").json()
    assert set(before) == {"hermes_write_enabled"}
    flipped = not before["hermes_write_enabled"]

    patched = admin_client.patch(
        f"{ADMIN}/settings",
        json={"hermes_write_enabled": flipped},
        headers=csrf_headers(admin_client),
    )
    assert patched.status_code == 200, patched.text
    assert patched.json() == {"hermes_write_enabled": flipped}

    # A second GET re-reads the stored row: the toggle survived.
    assert admin_client.get(f"{ADMIN}/settings").json() == {"hermes_write_enabled": flipped}
    with Session(engine) as session:
        row = session.get(AppSetting, "app")
        assert row is not None
        assert row.value == {"hermes_write_enabled": flipped}

    restored = admin_client.patch(
        f"{ADMIN}/settings",
        json={"hermes_write_enabled": not flipped},
        headers=csrf_headers(admin_client),
    )
    assert restored.json() == {"hermes_write_enabled": not flipped}
    assert admin_client.get(f"{ADMIN}/settings").json() == {"hermes_write_enabled": not flipped}


# --------------------------------------------------------------------------
# API tokens
# --------------------------------------------------------------------------


def test_admin_lists_and_revokes_any_token(
    admin_client: TestClient, api_token: Callable[..., str]
) -> None:
    plaintext = api_token(scopes=["sources:read"], name="reader")

    listed = admin_client.get(f"{ADMIN}/tokens").json()
    assert len(listed) == 1
    entry = listed[0]
    assert entry["name"] == "reader"
    assert entry["user_email"] == ADMIN_EMAIL
    assert entry["prefix"]
    assert "token_hash" not in entry
    assert "token" not in entry

    revoked = admin_client.post(
        f"{ADMIN}/tokens/{entry['id']}/revoke", headers=csrf_headers(admin_client)
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["revoked_at"] is not None
    # Idempotent: the first revocation timestamp is kept.
    again = admin_client.post(
        f"{ADMIN}/tokens/{entry['id']}/revoke", headers=csrf_headers(admin_client)
    )
    assert again.status_code == 200
    assert again.json()["revoked_at"] == revoked.json()["revoked_at"]

    with bearer_session(plaintext) as client:
        assert client.get(f"{API}/sources").status_code == 401

    missing = admin_client.post(
        f"{ADMIN}/tokens/{uuid4()}/revoke", headers=csrf_headers(admin_client)
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "token_not_found"


def test_admin_endpoints_reject_non_admin_callers(
    admin_client: TestClient, api_token: Callable[..., str], engine: Engine
) -> None:
    # An administrator's token that lacks the admin scope...
    limited = api_token(scopes=["sources:read"])
    # ... and a non-admin user's token that even claims the admin scope.
    created = admin_client.post(
        f"{ADMIN}/users",
        json={"email": "charlie@test.local", "password": "IntruderPass123!", "display_name": "C"},
        headers=csrf_headers(admin_client),
    )
    assert created.status_code == 201, created.text
    claimed = mint_engine_token(engine, UUID(created.json()["id"]), ["admin"])

    guarded = (
        (f"{ADMIN}/users", "get"),
        (f"{ADMIN}/jobs", "get"),
        (f"{ADMIN}/settings", "get"),
        (f"{ADMIN}/tokens", "get"),
        (CHANGES, "get"),
        (f"{VERIFICATION}/queue", "get"),
        (f"{VERIFICATION}/results", "get"),
        (f"{API}/import/preview", "post"),
    )
    with bearer_session(limited) as reader, bearer_session(claimed) as intruder:
        for url, method in guarded:
            for client in (reader, intruder):
                response = getattr(client, method)(url)
                assert response.status_code == 403, (url, response.text)
                assert response.json()["code"] == "forbidden"


# --------------------------------------------------------------------------
# Audit feed and verification views
# --------------------------------------------------------------------------


def test_changes_feed_lists_and_filters_audit_entries(admin_client: TestClient) -> None:
    create_category(admin_client, "dns", "DNS")
    create_source(admin_client, "Audited")

    feed = admin_client.get(CHANGES).json()
    # The administrator's own sign-in is part of the trail.
    assert feed["total"] == 3
    assert {entry["action"] for entry in feed["items"]} == {
        "auth.login",
        "category.create",
        "source.create",
    }
    assert all(entry["user_email"] == ADMIN_EMAIL for entry in feed["items"])

    only_sources = admin_client.get(CHANGES, params={"entity_type": "source"}).json()
    assert only_sources["total"] == 1
    assert only_sources["items"][0]["action"] == "source.create"
    assert only_sources["items"][0]["entity_type"] == "source"
    assert only_sources["items"][0]["details"] == {"slug": "audited", "name": "Audited"}

    by_action = admin_client.get(CHANGES, params={"action": "category.create"}).json()
    assert by_action["total"] == 1
    assert [entry["action"] for entry in by_action["items"]] == ["category.create"]

    nothing = admin_client.get(CHANGES, params={"entity_type": "nope"}).json()
    assert nothing == {"items": [], "total": 0, "page": 1, "per_page": 25}


def test_verification_queue_and_results_filters(admin_client: TestClient, engine: Engine) -> None:
    checked = create_source(admin_client, "Checked")
    unchecked = create_source(admin_client, "Unchecked")
    stamp = datetime(2026, 12, 4, 12, 0, 0, tzinfo=UTC)

    with engine.begin() as connection:
        # The queue: two pending verify jobs (in claim order), a non-verify
        # job and a finished one, all invisible where they should be.
        connection.execute(
            insert(JobQueue).values(id=uuid4(), job_type="verify_pricing", payload={}, priority=10)
        )
        connection.execute(
            insert(JobQueue).values(
                id=uuid4(),
                job_type="verify_http",
                payload={"source_id": checked["id"]},
                priority=20,
            )
        )
        connection.execute(
            insert(JobQueue).values(id=uuid4(), job_type="reindex", payload={}, priority=1)
        )
        connection.execute(
            insert(JobQueue).values(
                id=uuid4(),
                job_type="verify_http",
                payload={},
                status=JobStatus.DONE,
                finished_at=stamp,
            )
        )
        # The results: three checks of two sources, deliberately staggered.
        connection.execute(
            insert(SourceVerification).values(
                source_id=UUID(checked["id"]),
                check_type=CheckType.HTTP,
                status="active",
                http_status=200,
                checked_at=stamp,
            )
        )
        connection.execute(
            insert(SourceVerification).values(
                source_id=UUID(unchecked["id"]),
                check_type=CheckType.HTTP,
                status="failed",
                error="boom",
                checked_at=stamp + timedelta(seconds=10),
            )
        )
        connection.execute(
            insert(SourceVerification).values(
                source_id=UUID(checked["id"]),
                check_type=CheckType.PRICING,
                status="paid_only",
                checked_at=stamp + timedelta(seconds=20),
            )
        )

    queue = admin_client.get(f"{VERIFICATION}/queue").json()
    assert queue["total"] == 2
    assert [job["job_type"] for job in queue["items"]] == ["verify_pricing", "verify_http"]
    assert all(job["status"] == "queued" for job in queue["items"])

    results = admin_client.get(f"{VERIFICATION}/results").json()
    assert results["total"] == 3
    # Newest first.
    assert [(item["check_type"], item["status"]) for item in results["items"]] == [
        ("pricing", "paid_only"),
        ("http", "failed"),
        ("http", "active"),
    ]

    by_source = admin_client.get(
        f"{VERIFICATION}/results", params={"source_id": checked["id"]}
    ).json()
    assert by_source["total"] == 2
    assert all(item["source_id"] == checked["id"] for item in by_source["items"])

    by_type = admin_client.get(f"{VERIFICATION}/results", params={"check_type": "http"}).json()
    assert by_type["total"] == 2

    by_status = admin_client.get(f"{VERIFICATION}/results", params={"status": "active"}).json()
    assert by_status["total"] == 1
    assert by_status["items"][0]["source_id"] == checked["id"]

    combined = admin_client.get(
        f"{VERIFICATION}/results",
        params={"source_id": unchecked["id"], "check_type": "http", "status": "failed"},
    ).json()
    assert combined["total"] == 1
    assert combined["items"][0]["error"] == "boom"

    # Per-source view, and the 404 for an unknown source.
    own = admin_client.get(f"{API}/sources/{checked['id']}/verifications").json()
    assert [item["check_type"] for item in own] == ["pricing", "http"]
    assert admin_client.get(f"{API}/sources/{uuid4()}/verifications").status_code == 404
