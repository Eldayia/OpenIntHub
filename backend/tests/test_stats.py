"""Dashboard statistics: every counter is checked against exact fixtures."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.models import (
    AvailabilityStatus,
    Category,
    Favorite,
    PricingStatus,
    ScheduledJob,
    Source,
    SourceSubmission,
    SubmissionStatus,
    User,
    VerificationStatus,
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

STATS = f"{API}/stats"


def create_category(client: TestClient, slug: str, name: str, parent_id: str | None = None) -> str:
    body: dict[str, Any] = {"slug": slug, "name": name}
    if parent_id is not None:
        body["parent_id"] = parent_id
    response = client.post(f"{API}/categories", json=body, headers=csrf_headers(client))
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def create_source(client: TestClient, name: str, **extra: Any) -> dict[str, Any]:
    response = client.post(
        f"{API}/sources",
        json={
            "name": name,
            "homepage_url": f"https://{name.lower().replace(' ', '-')}.example.com/",
            **extra,
        },
        headers=csrf_headers(client),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def get_stats(client: TestClient) -> dict[str, Any]:
    response = client.get(STATS)
    assert response.status_code == 200, response.text
    return dict(response.json())


def test_stats_on_an_empty_catalog(admin_client: TestClient) -> None:
    body = get_stats(admin_client)
    assert body["totals"] == {
        "sources": 0,
        "categories": 0,
        "free": 0,
        "open_source": 0,
        "recent": 0,
        "verified": 0,
        "unavailable": 0,
        "pricing_unknown": 0,
        "pending_submissions": 0,
    }
    assert body["favorites_count"] == 0
    assert body["upcoming_verifications"] == []
    assert [entry["action"] for entry in body["recent_changes"]] == ["auth.login"]
    assert body["generated_at"]


def test_stats_reflect_the_fixtures_exactly(admin_client: TestClient, engine: Engine) -> None:
    geo = create_category(admin_client, "geo", "Geoint")
    maps = create_category(admin_client, "maps", "Maps", parent_id=geo)
    free = create_source(
        admin_client, "Free One", pricing_model="free", open_source=True, category_ids=[maps]
    )
    create_source(admin_client, "Paid One", pricing_model="paid", category_ids=[maps])
    create_source(admin_client, "Unknown One", category_ids=[geo])
    gone = create_source(admin_client, "Archived One", open_source=True)
    assert (
        admin_client.post(
            f"{API}/sources/{gone['id']}/archive", headers=csrf_headers(admin_client)
        ).status_code
        == 200
    )

    # Statuses are written by the worker, not by the API payloads.
    with engine.begin() as connection:
        connection.execute(
            update(Source)
            .where(Source.slug == "paid-one")
            .values(pricing_status=PricingStatus.PAID_ONLY)
        )
        connection.execute(
            update(Source)
            .where(Source.slug == "unknown-one")
            .values(
                pricing_status=PricingStatus.FREE_CONFIRMED,
                verification_status=VerificationStatus.VERIFIED,
                availability_status=AvailabilityStatus.DEGRADED,
            )
        )
        connection.execute(
            update(Source)
            .where(Source.slug == "archived-one")
            .values(verification_status=VerificationStatus.VERIFIED)
        )
    soon = datetime.now(UTC) + timedelta(hours=1)
    with Session(engine) as session:
        admin = session.scalar(select(User).where(User.email == ADMIN_EMAIL))
        assert admin is not None
        session.add(
            SourceSubmission(url="https://pending.example.com/", status=SubmissionStatus.PENDING)
        )
        session.add(
            SourceSubmission(url="https://done.example.com/", status=SubmissionStatus.APPROVED)
        )
        session.add(Favorite(user_id=admin.id, source_id=UUID(free["id"])))
        session.add(Favorite(user_id=admin.id, source_id=UUID(gone["id"])))
        session.add(
            ScheduledJob(
                job_type="verify_all", schedule_cron="0 4 * * *", enabled=True, next_run_at=soon
            )
        )
        session.add(ScheduledJob(job_type="cleanup", schedule_cron="0 5 * * *", enabled=True))
        session.add(
            ScheduledJob(
                job_type="off",
                schedule_cron="0 6 * * *",
                enabled=False,
                next_run_at=soon + timedelta(hours=1),
            )
        )
        session.add(Category(slug="old", name="Old", is_archived=True))
        session.commit()

    body = get_stats(admin_client)
    assert body["totals"] == {
        "sources": 3,  # Free One, Paid One, Unknown One (Archived One is excluded)
        "categories": 2,  # geo + maps, the archived one is excluded
        "free": 2,  # Free One (free) + Unknown One (pricing_status free_confirmed)
        "open_source": 1,
        "recent": 3,
        "verified": 1,
        "unavailable": 1,  # degraded
        "pricing_unknown": 1,
        "pending_submissions": 1,
    }
    assert body["favorites_count"] == 2
    assert [job["schedule_cron"] for job in body["upcoming_verifications"]] == ["0 4 * * *"]
    upcoming = body["upcoming_verifications"][0]
    assert set(upcoming) == {"id", "job_type", "schedule_cron", "next_run_at"}
    assert upcoming["job_type"] == "verify_all"

    actions = [entry["action"] for entry in body["recent_changes"]]
    assert actions[:2] == ["source.archive", "source.create"]  # newest first
    assert "auth.login" in actions and "source.create" in actions
    assert all(entry["ip"] == "testclient" for entry in body["recent_changes"])
    assert all(entry["user_email"] == ADMIN_EMAIL for entry in body["recent_changes"])
    assert len(body["recent_changes"]) <= 20


def test_recent_changes_are_capped_at_twenty_entries(admin_client: TestClient) -> None:
    for index in range(25):
        create_source(admin_client, f"Change {index:02d}")
    body = get_stats(admin_client)
    actions = [entry["action"] for entry in body["recent_changes"]]
    assert len(actions) == 20
    assert actions[0] == "source.create"  # newest first
    assert "auth.login" not in actions  # 26 entries exist, the oldest one is gone


def test_stats_require_authentication_and_the_stats_read_scope(clean_db: None) -> None:
    with TestClient(create_app()) as anonymous:
        assert anonymous.get(STATS).status_code == 401
    with admin_session() as admin:
        reader = str(mint_token(admin, scopes=["sources:read"])["token"])
        stats_only = str(mint_token(admin, scopes=["stats:read"])["token"])
    with bearer_session(reader) as client:
        denied = client.get(STATS)
        assert denied.status_code == 403
        assert denied.json()["code"] == "insufficient_scope"
    with bearer_session(stats_only) as client:
        assert client.get(STATS).status_code == 200
