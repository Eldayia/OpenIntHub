"""Bulk imports: the seven stdlib parsers, preview validation (errors,
warnings, duplicate detection, nothing written) and the commit modes."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.models import AuditLog, ImportJob, ImportStatus
from tests.conftest import API, csrf_headers

IMPORT = f"{API}/import"

# Two sources ("Alpha Tool" / "Bravo Tool"), each written in one of the seven
# supported formats.  Categories reference the "search" category created by
# the tests; formats without a category notion (bookmarks) simply omit it.
FORMAT_PAYLOADS: dict[str, str] = {
    "json": """
[
  {"name": "Alpha Tool", "url": "https://alpha.example.com/",
   "description": "first", "categories": ["search"]},
  {"name": "Bravo Tool", "url": "https://bravo.example.com/",
   "description": "second", "categories": ["search"]}
]
""",
    "yaml": """
- name: Alpha Tool
  url: https://alpha.example.com/
  description: first
  categories: [search]
- name: Bravo Tool
  url: https://bravo.example.com/
  description: second
  categories: [search]
""",
    "csv": """
name,url,description,categories
Alpha Tool,https://alpha.example.com/,first,search
Bravo Tool,https://bravo.example.com/,second,search
""",
    "markdown": """
## Search

- [Alpha Tool](https://alpha.example.com/) - first
- [Bravo Tool](https://bravo.example.com/) - second
""",
    "opml": """<?xml version="1.0" encoding="UTF-8"?>
<opml version="2.0">
  <body>
    <outline text="Search">
      <outline text="Alpha Tool" htmlUrl="https://alpha.example.com/" description="first"/>
      <outline text="Bravo Tool" htmlUrl="https://bravo.example.com/" description="second"/>
    </outline>
  </body>
</opml>
""",
    "bookmarks": """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<DL><p>
    <DT><A HREF="https://alpha.example.com/">Alpha Tool</A>
    <DD>first
    <DT><A HREF="https://bravo.example.com/">Bravo Tool</A>
    <DD>second
</DL><p>
""",
    "osintframework": """
{"name": "Search", "children": [
  {"name": "Alpha Tool", "url": "https://alpha.example.com/"},
  {"name": "Bravo Tool", "url": "https://bravo.example.com/"}
]}
""",
}

FORMATS = ["json", "yaml", "csv", "markdown", "opml", "bookmarks", "osintframework"]


def preview(admin_client: TestClient, format_name: str, content: str) -> dict[str, Any]:
    response = admin_client.post(
        f"{IMPORT}/preview",
        json={"format": format_name, "content": content},
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 200, response.text
    return dict(response.json())


def create_category(admin_client: TestClient, slug: str, name: str) -> dict[str, Any]:
    response = admin_client.post(
        f"{API}/categories", json={"slug": slug, "name": name}, headers=csrf_headers(admin_client)
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def create_source(admin_client: TestClient, name: str) -> dict[str, Any]:
    slug = name.lower().replace(" ", "-")
    response = admin_client.post(
        f"{API}/sources",
        json={"name": name, "homepage_url": f"https://{slug}.example.com/"},
        headers=csrf_headers(admin_client),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def source_names(admin_client: TestClient) -> list[str]:
    response = admin_client.get(f"{API}/sources", params={"per_page": 100})
    assert response.status_code == 200, response.text
    return [item["name"] for item in response.json()["items"]]


# --------------------------------------------------------------------------
# Preview: parsing the seven formats
# --------------------------------------------------------------------------


@pytest.mark.parametrize("fmt", FORMATS)
def test_every_format_parses_clean_rows(admin_client: TestClient, fmt: str) -> None:
    create_category(admin_client, "search", "Search")
    body = preview(admin_client, fmt, FORMAT_PAYLOADS[fmt])

    assert (body["format"], body["total"], body["valid"], body["duplicates"]) == (fmt, 2, 2, 0)
    alpha, bravo = body["items"]
    assert alpha["errors"] == [] and alpha["warnings"] == []
    assert bravo["errors"] == [] and bravo["warnings"] == []
    expected = {
        "name": "Alpha Tool",
        "homepage_url": "https://alpha.example.com/",
        "categories": [] if fmt == "bookmarks" else ["search"],
        "tags": [],
    }
    if fmt != "osintframework":  # that tree carries no description at all
        expected["description"] = "first"
    assert alpha["data"] == expected
    assert bravo["data"]["name"] == "Bravo Tool"
    assert bravo["data"]["homepage_url"] == "https://bravo.example.com/"

    # A preview never writes a source.
    assert admin_client.get(f"{API}/sources").json()["total"] == 0


def test_preview_reports_errors_and_warnings_without_writing(admin_client: TestClient) -> None:
    body = preview(
        admin_client,
        "json",
        """
[
  {"name": "Good", "url": "https://good.example.com/"},
  {"name": "No Url"},
  {"name": "Bad Url", "url": "ftp://nope.example.com/"},
  {"url": "https://noname.example.com/"},
  {"name": "Mystery Cat", "url": "https://mystery.example.com/", "categories": ["ghost"]},
  {"name": "Bad Enum", "url": "https://enum.example.com/", "source_type": "spaceship"},
  {"name": "Unknown Field", "url": "https://field.example.com/", "sparkles": true},
  "not an object"
]
""",
    )
    assert (body["total"], body["valid"]) == (8, 3)
    by_index = {item["index"]: item for item in body["items"]}

    assert by_index[0]["errors"] == []
    assert by_index[1]["errors"] == ["missing url"]
    assert by_index[2]["errors"] == ["invalid url: ftp://nope.example.com/"]
    assert by_index[3]["errors"] == ["missing name"]
    # An unknown category slug is a warning, never an error.
    assert by_index[4]["errors"] == []
    assert by_index[4]["warnings"] == ["unknown category slug 'ghost' (skipped)"]
    assert by_index[4]["data"]["categories"] == []
    assert by_index[5]["errors"] == ["invalid source_type: 'spaceship'"]
    assert by_index[6]["warnings"] == ["unknown field 'sparkles' ignored"]
    assert by_index[7]["errors"] == ["entry is not an object"]

    assert admin_client.get(f"{API}/sources").json()["total"] == 0


# --------------------------------------------------------------------------
# Preview: duplicate detection
# --------------------------------------------------------------------------


def test_preview_flags_catalog_and_in_file_duplicates(admin_client: TestClient) -> None:
    existing = create_source(admin_client, "Existing")
    body = preview(
        admin_client,
        "json",
        """
[
  {"name": "Catalog Dup", "url": "https://existing.example.com/?utm_source=newsletter"},
  {"name": "Case Variant", "url": "HTTPS://EXISTING.example.COM"},
  {"name": "Slash Variant", "url": "https://existing.example.com:443"},
  {"name": "Distinct Scheme", "url": "http://existing.example.com/"},
  {"name": "Fresh", "url": "https://fresh.example.com/"},
  {"name": "Fresh Again", "url": "https://fresh.example.com/?fbclid=abc"}
]
""",
    )
    assert (body["total"], body["valid"], body["duplicates"]) == (6, 6, 3)
    by_index = {item["index"]: item for item in body["items"]}

    # Case, tracking parameters and default ports collapse onto the catalog row.
    for index in (0, 1, 2):
        assert by_index[index]["duplicate_of"] == existing["id"], index
        assert any("duplicate of source 'existing'" in w for w in by_index[index]["warnings"])
    # http and https stay distinct...
    assert by_index[3]["duplicate_of"] is None
    assert by_index[3]["warnings"] == []
    # ... and a genuinely new URL is clean.
    assert by_index[4]["duplicate_of"] is None
    assert by_index[4]["warnings"] == []
    # A repeat inside the file is warned about, whatever the decoration.
    assert by_index[5]["duplicate_of"] is None
    assert by_index[5]["warnings"] == ["duplicate of item 4 in this import"]

    # Still nothing written.
    assert source_names(admin_client) == ["Existing"]


# --------------------------------------------------------------------------
# Commit
# --------------------------------------------------------------------------


def test_commit_create_only_creates_every_valid_row(
    admin_client: TestClient, engine: Engine
) -> None:
    create_source(admin_client, "Keeper")
    body = preview(
        admin_client,
        "json",
        """
[
  {"name": "Imported One", "url": "https://imported-one.example.com/"},
  {"name": "Imported Two", "url": "https://imported-two.example.com/",
   "description": "second"},
  {"name": "No Url"},
  {"name": "Keeper Clone", "url": "https://keeper.example.com/?utm_campaign=x"}
]
""",
    )
    assert (body["total"], body["valid"], body["duplicates"]) == (4, 3, 1)

    committed = admin_client.post(
        IMPORT,
        json={"job_id": body["job_id"], "mode": "create_only"},
        headers=csrf_headers(admin_client),
    )
    assert committed.status_code == 200, committed.text
    result = committed.json()
    assert result["created"] == 3  # duplicates included
    assert result["skipped"] == 1  # the invalid row only
    assert result["errors"] == ["item 2: missing url"]

    assert sorted(source_names(admin_client)) == [
        "Imported One",
        "Imported Two",
        "Keeper",
        "Keeper Clone",
    ]
    listing = {
        item["name"]: item
        for item in admin_client.get(f"{API}/sources", params={"per_page": 100}).json()["items"]
    }
    detail = admin_client.get(f"{API}/sources/{listing['Imported One']['id']}").json()
    assert detail["discovery_origin"] == "import"
    assert detail["verification_status"] == "unverified"
    assert detail["slug"] == "imported-one"

    with Session(engine) as session:
        job = session.get(ImportJob, UUID(body["job_id"]))
        assert job is not None
        assert job.status is ImportStatus.COMPLETED
        assert job.finished_at is not None
        assert job.stats["counts"] == {
            "total": 4,
            "valid": 3,
            "invalid": 1,
            "duplicates": 1,
            "warnings": 1,
        }
        assert job.stats["commit"] == {"mode": "create_only", "created": 3, "skipped": 1}
        actions = set(
            session.scalars(select(AuditLog.action).where(AuditLog.entity_type == "import_job"))
        )
    assert actions == {"import.preview", "import.commit"}


def test_commit_skip_duplicates_leaves_flagged_rows_alone(
    admin_client: TestClient, engine: Engine
) -> None:
    create_source(admin_client, "Keeper")
    body = preview(
        admin_client,
        "json",
        """
[
  {"name": "New One", "url": "https://new-one.example.com/"},
  {"name": "Keeper Clone", "url": "https://keeper.example.com/"},
  {"name": "New One Again", "url": "https://NEW-ONE.example.com"},
  {"url": "https://broken.example.com/"}
]
""",
    )
    assert body["duplicates"] == 1

    committed = admin_client.post(
        IMPORT,
        json={"job_id": body["job_id"], "mode": "skip_duplicates"},
        headers=csrf_headers(admin_client),
    )
    assert committed.status_code == 200, committed.text
    result = committed.json()
    assert result["created"] == 1  # only the genuinely new URL
    assert result["skipped"] == 3  # catalog duplicate, in-file repeat, invalid row
    assert result["errors"] == ["item 3: missing name"]

    assert sorted(source_names(admin_client)) == ["Keeper", "New One"]

    # The job can only be applied once...
    again = admin_client.post(
        IMPORT, json={"job_id": body["job_id"]}, headers=csrf_headers(admin_client)
    )
    assert again.status_code == 409
    assert again.json()["code"] == "import_job_not_preview"
    # ... an unknown job is a 404, and with no pending preview there is
    # nothing to fall back to either.
    unknown = admin_client.post(
        IMPORT, json={"job_id": str(uuid4())}, headers=csrf_headers(admin_client)
    )
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "import_job_not_found"
    fallback = admin_client.post(IMPORT, json={}, headers=csrf_headers(admin_client))
    assert fallback.status_code == 404
    assert fallback.json()["code"] == "import_job_not_found"


def test_preview_rejects_unparsable_files(admin_client: TestClient) -> None:
    invalid_json = admin_client.post(
        f"{IMPORT}/preview",
        json={"format": "json", "content": "{not json"},
        headers=csrf_headers(admin_client),
    )
    assert invalid_json.status_code == 422
    assert invalid_json.json()["code"] == "import_invalid"

    invalid_format = admin_client.post(
        f"{IMPORT}/preview",
        json={"format": "parquet", "content": "whatever"},
        headers=csrf_headers(admin_client),
    )
    assert invalid_format.status_code == 422
    assert invalid_format.json()["code"] == "validation_error"


def test_preview_rejects_oversized_multipart_files(
    admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Oversized multipart uploads answer 413 without being fully buffered:
    first on the announced Content-Length, then on the bytes actually read
    (the cap is shrunk so the test stays cheap; both code paths are real)."""
    monkeypatch.setattr("app.api.v1.imports.MAX_IMPORT_BYTES", 2048)
    headers = csrf_headers(admin_client)

    # A declared Content-Length beyond the cap is rejected before the
    # multipart parser buffers the body.
    oversized = admin_client.post(
        f"{IMPORT}/preview",
        files={"file": ("links.opml", b"x" * (2048 + 64 * 1024 + 1), "text/xml")},
        data={"format": "opml"},
        headers=headers,
    )
    assert oversized.status_code == 413, oversized.text
    assert oversized.json()["code"] == "payload_too_large"

    # A truthful Content-Length but a file part bigger than the cap: the
    # chunked read rejects it.
    sneaky = admin_client.post(
        f"{IMPORT}/preview",
        files={"file": ("links.opml", b"x" * 4096, "text/xml")},
        data={"format": "opml"},
        headers=headers,
    )
    assert sneaky.status_code == 413, sneaky.text
    assert sneaky.json()["code"] == "payload_too_large"

    # A file under the cap still goes through the multipart path.
    fine = admin_client.post(
        f"{IMPORT}/preview",
        files={"file": ("links.opml", FORMAT_PAYLOADS["opml"].encode(), "text/xml")},
        data={"format": "opml"},
        headers=headers,
    )
    assert fine.status_code == 200, fine.text
    assert fine.json()["format"] == "opml"
