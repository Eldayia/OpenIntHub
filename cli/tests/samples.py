"""Sample API payloads and constants shared by the tests (shapes from backend/app/schemas)."""

from __future__ import annotations

from typing import Any

BASE = "https://hub.test"
API = f"{BASE}/api/v1"
TOKEN = "oit_1a2b3c4d_secretSECRET1234"
MASKED = "oit_1a2b****...1234"
SOURCE_ID = "3f2a9c1e-7b2d-4e8a-9c1f-2d5b8e4a7c90"
JOB_ID = "6b0c2d4e-8f91-4a7b-9c3d-5e6f7a8b9c0d"
SUBMISSION_ID = "9d1f3b5c-7a2e-4c8d-9e0f-1a2b3c4d5e6f"

SOURCE_ITEM: dict[str, Any] = {
    "id": SOURCE_ID,
    "slug": "shodan",
    "name": "Shodan",
    "description": "Moteur de recherche d'appareils connectés",
    "homepage_url": "https://www.shodan.io/",
    "source_type": "web_tool",
    "pricing_model": "freemium",
    "difficulty_level": "beginner",
    "verification_status": "verified",
    "availability_status": "active",
    "popularity_score": 80,
    "is_archived": False,
    "updated_at": "2026-11-30T10:00:00Z",
    "categories": [{"id": "c1", "slug": "search-engines", "name": "Moteurs de recherche"}],
}

SOURCE_READ: dict[str, Any] = {
    **SOURCE_ITEM,
    "detailed_description": "Description longue de la source.",
    "canonical_url": None,
    "documentation_url": "https://docs.shodan.io/",
    "repository_url": None,
    "pricing_url": None,
    "api_documentation_url": "https://developer.shodan.io/",
    "publisher": "Shodan Ltd",
    "license": None,
    "free_access_details": None,
    "free_tier_limits": "10 requêtes par jour",
    "account_required": True,
    "open_source": False,
    "self_hostable": False,
    "api_available": True,
    "free_api_available": False,
    "supported_platforms": ["web"],
    "supported_languages": ["en"],
    "geographical_coverage": "Monde",
    "use_cases": ["Rechercher des serveurs", "Audit de surface d'exposition"],
    "usage_instructions": "Créez un compte puis utilisez la recherche.",
    "limitations": "Quota limité.",
    "privacy_notes": None,
    "legal_notes": None,
    "interaction_type": "web_ui",
    "maintenance_status": "maintained",
    "pricing_status": "free_tier_changed",
    "last_http_check_at": "2026-11-29T08:00:00Z",
    "last_functional_check_at": None,
    "last_pricing_check_at": None,
    "last_verified_at": "2026-11-30T10:00:00Z",
    "last_repository_activity_at": None,
    "verification_evidence": {},
    "added_by": None,
    "discovery_origin": "seed",
    "confidence_level": "high",
    "user_modified": False,
    "created_at": "2026-10-01T12:00:00Z",
    "tags": [
        {
            "id": "t1",
            "slug": "geolocation",
            "name": "Géolocalisation",
            "created_at": "2026-10-01T12:00:00Z",
        }
    ],
}

PAGE: dict[str, Any] = {"items": [SOURCE_ITEM], "total": 120, "page": 1, "per_page": 25}
EMPTY_PAGE: dict[str, Any] = {"items": [], "total": 0, "page": 1, "per_page": 25}

SEARCH: dict[str, Any] = {
    "query": "shodan",
    "sources": [{**SOURCE_ITEM, "rank": 0.93}],
    "categories": [
        {"id": "c1", "slug": "search-engines", "name": "Moteurs de recherche", "rank": 0.5}
    ],
    "tags": [{"id": "t1", "slug": "geolocation", "name": "Géolocalisation", "rank": 0.2}],
}

SUBMISSION: dict[str, Any] = {
    "id": SUBMISSION_ID,
    "submitted_by": "manual",
    "url": "https://example.org/tool",
    "name": "Mon outil",
    "payload": {},
    "status": "pending",
    "reviewer_id": None,
    "reviewed_at": None,
    "rejection_reason": None,
    "source_id": None,
    "notes": "Gratuit",
    "created_at": "2026-12-01T09:30:00Z",
}

VERIFIED: dict[str, Any] = {"job_id": JOB_ID, "source_id": SOURCE_ID, "status": "queued"}
HEALTH: dict[str, Any] = {"status": "ok", "version": "0.1.0"}

STATS: dict[str, Any] = {
    "totals": {
        "sources": 120,
        "categories": 12,
        "free": 70,
        "open_source": 40,
        "recent": 5,
        "verified": 90,
        "unavailable": 7,
        "pricing_unknown": 9,
        "pending_submissions": 3,
    },
    "generated_at": "2026-12-04T08:00:00Z",
    "favorites_count": 2,
    "recent_changes": [
        {
            "id": "a1",
            "action": "source.update",
            "entity_type": "source",
            "entity_id": SOURCE_ID,
            "details": {},
            "ip": None,
            "user_email": "admin@example.com",
            "created_at": "2026-12-03T18:00:00Z",
        }
    ],
    "upcoming_verifications": [
        {
            "id": "j1",
            "job_type": "verify_all",
            "schedule_cron": "0 3 * * *",
            "next_run_at": "2026-12-05T03:00:00Z",
        }
    ],
}

TREE: list[dict[str, Any]] = [
    {
        "id": "c1",
        "slug": "search-engines",
        "name": "Moteurs de recherche",
        "name_en": None,
        "description": None,
        "parent_id": None,
        "position": 0,
        "icon": None,
        "is_archived": False,
        "created_at": "2026-10-01T12:00:00Z",
        "updated_at": "2026-10-01T12:00:00Z",
        "source_count": 12,
        "children": [
            {
                "id": "c2",
                "slug": "people-search",
                "name": "Recherche de personnes",
                "name_en": None,
                "description": None,
                "parent_id": "c1",
                "position": 0,
                "icon": None,
                "is_archived": False,
                "created_at": "2026-10-01T12:00:00Z",
                "updated_at": "2026-10-01T12:00:00Z",
                "source_count": 4,
                "children": [],
            }
        ],
    },
    {
        "id": "c3",
        "slug": "old",
        "name": "Ancienne catégorie",
        "name_en": None,
        "description": None,
        "parent_id": None,
        "position": 1,
        "icon": None,
        "is_archived": True,
        "created_at": "2026-10-01T12:00:00Z",
        "updated_at": "2026-10-01T12:00:00Z",
        "source_count": 0,
        "children": [],
    },
]
