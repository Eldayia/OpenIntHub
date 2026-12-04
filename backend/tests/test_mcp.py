"""Tests for the MCP server: tools, resources, scopes and HTTP transport.

The tools commit through their own sessions, so every test runs on
``clean_db`` and seeds or inspects rows through the engine (the ``db``
fixture rolls back and would never be visible to the server).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client
from fastmcp.exceptions import McpError
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app import __version__
from app.mcp.auth import bind_auth
from app.mcp.server import create_mcp_server
from app.models import (
    ApiToken,
    AppSetting,
    AuditLog,
    AvailabilityStatus,
    Category,
    JobQueue,
    Source,
    SourceSubmission,
    SourceType,
    SubmissionOrigin,
    SubmissionStatus,
    Tag,
    User,
)
from app.security.tokens import (
    ALL_SCOPES,
    AuthContext,
    Scope,
    generate_api_token,
    hash_api_token,
)
from tests.conftest import API, admin_session, create_app, csrf_headers

READ_ONLY = frozenset({Scope.SOURCES_READ})

EXPECTED_TOOLS = frozenset(
    {
        "search_sources",
        "get_source",
        "check_duplicate",
        "submit_source",
        "submit_sources_batch",
        "list_categories",
        "get_catalog_stats",
        "list_tags",
        "list_recent_sources",
        "list_unverified_sources",
        "list_unavailable_sources",
        "request_source_verification",
    }
)

NEW_SOURCE: dict[str, Any] = {
    "url": "https://example.com/",
    "name": "Example Intel",
    "notes": "Synthetic source proposed by the MCP tests.",
}

INITIALIZE: dict[str, Any] = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}

ACCEPT = "application/json, text/event-stream"


@pytest.fixture(autouse=True)
def _clean_database(clean_db: None) -> None:
    """MCP tools commit through their own session, so every test starts clean."""


def _mint_token(engine: Engine, scopes: frozenset[str] = ALL_SCOPES) -> tuple[str, AuthContext]:
    """Insert a user and an ``ApiToken`` row by hand (no HTTP); returns the
    plaintext and the ``AuthContext`` that token resolves to."""
    plaintext, prefix, _ = generate_api_token()
    with Session(engine, expire_on_commit=False) as session:
        user = User(
            email="hermes@test.local",
            username="hermes",
            display_name="Hermes",
            password_hash="not-a-password-hash",
        )
        token = ApiToken(
            user=user,
            name="mcp test token",
            prefix=prefix,
            token_hash=hash_api_token(plaintext),
            scopes=sorted(scopes),
        )
        session.add(token)
        session.commit()
    return plaintext, AuthContext(user, frozenset(token.scopes), token)


@asynccontextmanager
async def _mcp(engine: Engine, scopes: frozenset[str] = ALL_SCOPES) -> AsyncIterator[Any]:
    """In-memory MCP client calling as a token holder with ``scopes``."""
    _, ctx = _mint_token(engine, scopes)
    with bind_auth(ctx):
        async with Client(create_mcp_server()) as client:
            yield client


def _seed(engine: Engine) -> tuple[Source, Source]:
    """Commit two root categories (one with a child), a tag and two sources;
    returns the sources."""
    network = Tag(slug="network", name="Network")
    tools = Category(slug="osint-tools", name="OSINT Tools")
    social = Category(slug="social-media", name="Social Media")
    twitter = Category(slug="twitter", name="Twitter", parent=social)
    shodan = Source(
        slug="shodan",
        name="Shodan",
        homepage_url="https://www.shodan.io/",
        # CSI (U+009B) instead of a space: the read tools must sanitize C1 controls.
        description="Search engine\x9bfor connected devices",
        source_type=SourceType.WEB_TOOL,
        categories=[tools],
        tags=[network],
    )
    twint = Source(
        slug="twint",
        name="Twint",
        homepage_url="https://github.com/twintproject/twint",
        source_type=SourceType.CLI,
        categories=[twitter],
        tags=[network],
        availability_status=AvailabilityStatus.DEGRADED,
    )
    with Session(engine, expire_on_commit=False) as session:
        session.add_all([shodan, twint])
        session.commit()
    return shodan, twint


def _batch(size: int) -> list[dict[str, Any]]:
    """``size`` distinct proposals, each shaped like ``submit_source``'s."""
    return [
        {**NEW_SOURCE, "name": f"Example {i}", "url": f"https://example{i}.org/"}
        for i in range(size)
    ]


def _count(engine: Engine, model: type[Any]) -> int:
    """Rows of ``model`` as committed in the scratch database."""
    with Session(engine) as session:
        return int(session.scalar(select(func.count()).select_from(model)) or 0)


def _error_text(result: Any) -> str:
    """Flatten a tool error result (content blocks and data) to lower-cased text."""
    blocks = " ".join(getattr(block, "text", "") for block in result.content or [])
    return f"{blocks} {result.data!r}".lower()


def _resource_text(result: Any) -> str:
    """Text of the first content block of a ``read_resource`` result."""
    contents = getattr(result, "contents", result)
    return str(contents[0].text)


def _post(client: TestClient, url: str, payload: dict[str, Any], token: str | None = None) -> Any:
    """POST a JSON-RPC message to the MCP endpoint (the Accept header listing
    both JSON and SSE is mandatory)."""
    headers = {"Accept": ACCEPT}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    return client.post(url, json=payload, headers=headers)


def _rpc_body(response: Any) -> dict[str, Any]:
    """Decode a JSON-RPC response, whether plain JSON or an SSE frame."""
    if response.headers["content-type"].startswith("text/event-stream"):
        for line in response.text.splitlines():
            if line.startswith("data:"):
                return dict(json.loads(line.removeprefix("data:").strip()))
        raise AssertionError("SSE response without a data frame")
    return dict(response.json())


def _slugs(payload: dict[str, Any]) -> list[str]:
    """Slugs of the source summaries in a listing payload."""
    return [source["slug"] for source in payload["sources"]]


@pytest.mark.asyncio
async def test_list_tools_exposes_the_catalog(engine: Engine) -> None:
    async with _mcp(engine) as client:
        tools = await client.list_tools()

    assert {tool.name for tool in tools} >= EXPECTED_TOOLS


@pytest.mark.asyncio
async def test_search_sources_finds_by_fuzzy_name(engine: Engine) -> None:
    _seed(engine)

    async with _mcp(engine) as client:
        result = await client.call_tool(
            "search_sources", {"query": "shodann"}, raise_on_error=False
        )

    assert result.is_error is False, result
    assert result.data["count"] == 1
    assert _slugs(result.data) == ["shodan"]


@pytest.mark.asyncio
async def test_get_source_accepts_slug_and_uuid(engine: Engine) -> None:
    shodan, _ = _seed(engine)

    async with _mcp(engine) as client:
        by_slug = await client.call_tool(
            "get_source", {"source_id": "shodan"}, raise_on_error=False
        )
        by_uuid = await client.call_tool(
            "get_source", {"source_id": str(shodan.id)}, raise_on_error=False
        )

    for result in (by_slug, by_uuid):
        assert result.is_error is False, result
        assert result.data["found"] is True
        assert result.data["source"]["slug"] == "shodan"
        assert result.data["source"]["id"] == str(shodan.id)
        assert result.data["source"]["description"] == "Search engine for connected devices"


@pytest.mark.asyncio
async def test_check_duplicate_normalizes_tracking_parameters(engine: Engine) -> None:
    shodan, _ = _seed(engine)

    async with _mcp(engine) as client:
        duplicate = await client.call_tool(
            "check_duplicate",
            {"url": "https://www.shodan.io/?utm_source=hermes"},
            raise_on_error=False,
        )
        unknown = await client.call_tool(
            "check_duplicate", {"url": "https://unknown.example/"}, raise_on_error=False
        )

    assert duplicate.is_error is False, duplicate
    assert duplicate.data["duplicate"] is True
    assert duplicate.data["source_slug"] == "shodan"
    assert duplicate.data["source_id"] == str(shodan.id)
    assert unknown.is_error is False, unknown
    assert unknown.data["duplicate"] is False
    assert unknown.data["source_slug"] is None


@pytest.mark.asyncio
async def test_submit_source_creates_a_pending_submission(engine: Engine) -> None:
    async with _mcp(engine) as client:
        result = await client.call_tool(
            "submit_source", {"source": NEW_SOURCE}, raise_on_error=False
        )

    assert result.is_error is False, result
    assert result.data["status"] == "pending"
    with Session(engine) as session:
        row = session.scalars(select(SourceSubmission)).one()
        assert row.id == UUID(result.data["submission_id"])
        assert row.status == SubmissionStatus.PENDING
        assert row.submitted_by == SubmissionOrigin.HERMES
        assert row.payload["kind"] == "source"
        assert row.url == NEW_SOURCE["url"]


@pytest.mark.asyncio
async def test_submit_sources_batch_enforces_size_limit(engine: Engine) -> None:
    async with _mcp(engine) as client:
        too_large = await client.call_tool(
            "submit_sources_batch", {"sources": _batch(51)}, raise_on_error=False
        )
        assert too_large.is_error is True
        assert "batch_too_large" in _error_text(too_large)
        assert _count(engine, SourceSubmission) == 0

        accepted = await client.call_tool(
            "submit_sources_batch", {"sources": _batch(2)}, raise_on_error=False
        )

    assert accepted.is_error is False, accepted
    assert accepted.data["count"] == 2
    assert accepted.data["created"] == 2
    assert [item["ok"] for item in accepted.data["results"]] == [True, True]
    assert _count(engine, SourceSubmission) == 2


@pytest.mark.asyncio
async def test_submit_sources_batch_keeps_valid_items_around_invalid_ones(engine: Engine) -> None:
    items = _batch(4)
    items[1]["url"] = "not-a-url"  # rejected by validation, before any SQL
    items[3]["url"] = f"https://{'a' * 3000}.org/"  # rejected by the database at flush

    async with _mcp(engine) as client:
        result = await client.call_tool(
            "submit_sources_batch", {"sources": items}, raise_on_error=False
        )

    assert result.is_error is False, result
    assert result.data["count"] == 4
    assert result.data["created"] == 2
    assert [item["ok"] for item in result.data["results"]] == [True, False, True, False]
    assert "invalid submission" in result.data["results"][1]["error"]
    # A rejected item only rolls back its own savepoint: the others were
    # really recorded, and every reported id is a persisted row.
    with Session(engine) as session:
        stored = session.scalars(select(SourceSubmission)).all()
    assert sorted(row.url for row in stored) == sorted([items[0]["url"], items[2]["url"]])
    reported = [item["submission_id"] for item in result.data["results"] if item["ok"]]
    assert sorted(reported) == sorted(str(row.id) for row in stored)


@pytest.mark.asyncio
async def test_list_categories_returns_a_tree(engine: Engine) -> None:
    _seed(engine)

    async with _mcp(engine) as client:
        result = await client.call_tool("list_categories", {}, raise_on_error=False)

    assert result.is_error is False, result
    assert result.data["root_count"] == 2
    roots = {root["slug"]: root for root in result.data["roots"]}
    assert set(roots) == {"osint-tools", "social-media"}
    assert [child["slug"] for child in roots["social-media"]["children"]] == ["twitter"]


@pytest.mark.asyncio
async def test_get_catalog_stats_returns_totals(engine: Engine) -> None:
    _seed(engine)

    async with _mcp(engine) as client:
        result = await client.call_tool("get_catalog_stats", {}, raise_on_error=False)

    assert result.is_error is False, result
    totals = result.data["totals"]
    assert totals["sources"] == 2
    assert totals["categories"] == 3
    assert totals["pending_submissions"] == 0


@pytest.mark.asyncio
async def test_source_listing_tools_answer(engine: Engine) -> None:
    _seed(engine)

    async with _mcp(engine) as client:
        tags = await client.call_tool("list_tags", {}, raise_on_error=False)
        recent = await client.call_tool("list_recent_sources", {}, raise_on_error=False)
        unverified = await client.call_tool("list_unverified_sources", {}, raise_on_error=False)
        unavailable = await client.call_tool("list_unavailable_sources", {}, raise_on_error=False)

    for result in (tags, recent, unverified, unavailable):
        assert result.is_error is False, result
    assert tags.data == {
        "count": 1,
        "tags": [{"slug": "network", "name": "Network", "source_count": 2}],
    }
    assert set(_slugs(recent.data)) == {"shodan", "twint"}
    assert set(_slugs(unverified.data)) == {"shodan", "twint"}
    assert _slugs(unavailable.data) == ["twint"]


@pytest.mark.asyncio
async def test_request_source_verification_enqueues_a_job(engine: Engine) -> None:
    shodan, _ = _seed(engine)

    async with _mcp(engine) as client:
        result = await client.call_tool(
            "request_source_verification", {"source_id": str(shodan.id)}, raise_on_error=False
        )

    assert result.is_error is False, result
    assert result.data["queued"] is True
    assert result.data["source_id"] == str(shodan.id)
    with Session(engine) as session:
        job = session.get(JobQueue, UUID(result.data["job_id"]))
        assert job is not None
        assert job.job_type == "verify_http"
        assert job.payload["source_id"] == str(shodan.id)


def test_reviewing_hermes_suggestions_never_duplicates_their_source(engine: Engine) -> None:
    """End to end through the real tools: the administrator approves one
    submission of every kind and only the genuine source proposal adds a
    Source (the other kinds used to be approved as a copy of their target)."""
    shodan, twint = _seed(engine)

    async def propose() -> dict[str, str]:
        calls = {
            "source": ("submit_source", {"source": NEW_SOURCE}),
            "update": (
                "suggest_source_update",
                {
                    "source_id": "shodan",
                    "field": "description",
                    "value": "Internet-connected devices.",
                    "justification": "clearer summary",
                },
            ),
            "note": (
                "add_public_source_note",
                {"source_id": "shodan", "note": "The API needs a key."},
            ),
            # No http_status: the evidence waits for review like the rest.
            "evidence": (
                "add_verification_evidence",
                {
                    "source_id": "shodan",
                    "evidence": {"final_url": "https://www.shodan.io/"},
                    "note": "Reachable without an account.",
                },
            ),
            "broken": (
                "report_broken_source",
                {"source_id": "twint", "reason": "Repository archived."},
            ),
            "category": (
                "suggest_category",
                {"name": "Device Search", "parent_slug": "osint-tools", "justification": "Finer"},
            ),
        }
        ids: dict[str, str] = {}
        async with _mcp(engine) as client:
            for kind, (tool, arguments) in calls.items():
                result = await client.call_tool(tool, arguments, raise_on_error=False)
                assert result.is_error is False, result
                ids[kind] = str(result.data["submission_id"])
        return ids

    # Opened first: the administrator is bootstrapped only while no user
    # exists, and ``_mcp`` creates Hermes' account.
    with admin_session() as admin:
        submissions = asyncio.run(propose())
        # The REST list and detail answers expose the tag of each kind.
        listing = admin.get(f"{API}/submissions").json()
        assert {item["kind"] for item in listing["items"]} == set(submissions)
        for kind, submission_id in submissions.items():
            assert admin.get(f"{API}/submissions/{submission_id}").json()["kind"] == kind
            approved = admin.post(
                f"{API}/submissions/{submission_id}/approve", headers=csrf_headers(admin)
            )
            assert approved.status_code == 200, (kind, approved.text)
            assert approved.json()["status"] == "approved"
            assert approved.json()["kind"] == kind
        shodan_after = admin.get(f"{API}/sources/{shodan.id}").json()
        twint_after = admin.get(f"{API}/sources/{twint.id}").json()
        notes = admin.get(f"{API}/sources/{shodan.id}/notes").json()
        categories = admin.get(f"{API}/categories").json()

    # The two seeded sources plus the one genuine proposal: nothing else.
    assert _count(engine, Source) == 3
    assert shodan_after["description"] == "Internet-connected devices."
    assert shodan_after["user_modified"] is True
    assert twint_after["availability_status"] == "temporarily_unavailable"
    assert twint_after["is_archived"] is False
    assert [note["title"] for note in notes] == ["Note Hermes", "Note Hermes"]
    assert all(note["is_private"] is False for note in notes)
    assert any('"final_url": "https://www.shodan.io/"' in note["content"] for note in notes)
    tools = next(category for category in categories if category["slug"] == "osint-tools")
    device_search = next(category for category in categories if category["slug"] == "device-search")
    assert device_search["parent_id"] == tools["id"]


@pytest.mark.asyncio
async def test_kill_switch_blocks_hermes_writes(engine: Engine) -> None:
    with Session(engine) as session:
        session.add(AppSetting(key="app", value={"hermes_write_enabled": False}))
        session.commit()

    async with _mcp(engine) as client:
        denied = await client.call_tool(
            "submit_source", {"source": NEW_SOURCE}, raise_on_error=False
        )
        search = await client.call_tool("search_sources", {"query": "shodan"}, raise_on_error=False)

    assert denied.is_error is True
    assert "hermes_write_disabled" in _error_text(denied)
    assert _count(engine, SourceSubmission) == 0
    assert search.is_error is False, search


@pytest.mark.asyncio
async def test_write_tool_requires_its_scope(engine: Engine) -> None:
    async with _mcp(engine, READ_ONLY) as client:
        denied = await client.call_tool(
            "submit_source", {"source": NEW_SOURCE}, raise_on_error=False
        )
        allowed = await client.call_tool(
            "search_sources", {"query": "shodan"}, raise_on_error=False
        )

    assert denied.is_error is True
    assert "insufficient_scope" in _error_text(denied)
    assert allowed.is_error is False, allowed


@pytest.mark.asyncio
async def test_unlisted_tools_and_resources_are_refused(engine: Engine) -> None:
    # Deny by default: a tool or resource registered without an entry in the
    # scope tables stays unreachable, even for a token holding every scope.
    server = create_mcp_server()

    def unlisted_tool() -> str:
        return "should never be returned"

    server.tool(unlisted_tool, description="No entry in TOOL_SCOPES.")

    @server.resource("openint://unlisted", mime_type="application/json")
    def unlisted_resource() -> str:
        return "should never be returned"

    _, ctx = _mint_token(engine)
    with bind_auth(ctx):
        async with Client(server) as client:
            tool = await client.call_tool("unlisted_tool", {}, raise_on_error=False)
            with pytest.raises(McpError, match="insufficient_scope"):
                await client.read_resource("openint://unlisted")

    assert tool.is_error is True
    assert "insufficient_scope" in _error_text(tool)

    # Without a caller at all it is "unauthorized", never executed.
    async with Client(server) as client:
        anonymous = await client.call_tool("unlisted_tool", {}, raise_on_error=False)
    assert anonymous.is_error is True
    assert "unauthorized" in _error_text(anonymous)


@pytest.mark.asyncio
async def test_catalog_stats_resource_is_readable(engine: Engine) -> None:
    _seed(engine)

    async with _mcp(engine, frozenset({Scope.STATS_READ})) as client:
        result = await client.read_resource("openint://catalog/stats")

    stats = json.loads(_resource_text(result))
    assert stats["totals"]["sources"] == 2


def test_http_mcp_requires_a_bearer_token() -> None:
    with TestClient(create_app(), follow_redirects=False) as client:
        response = _post(client, "/mcp", INITIALIZE)

    assert response.status_code == 401, response.text


@pytest.mark.parametrize("url", ["/mcp", "/mcp/"])
def test_http_mcp_initialize_with_valid_token(engine: Engine, url: str) -> None:
    token, _ = _mint_token(engine)

    with TestClient(create_app(), follow_redirects=False) as client:
        response = _post(client, url, INITIALIZE, token)

    assert response.status_code == 200, response.text
    server_info = _rpc_body(response)["result"]["serverInfo"]
    assert server_info["name"] == "openint-hub"
    # The app version, not the FastMCP library version.
    assert server_info["version"] == __version__


def test_http_mcp_rejects_write_tool_for_read_only_token(engine: Engine) -> None:
    token, _ = _mint_token(engine, READ_ONLY)
    tools_call = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "submit_source", "arguments": {"source": NEW_SOURCE}},
    }

    with TestClient(create_app(), follow_redirects=False) as client:
        response = _post(client, "/mcp", tools_call, token)

    assert response.status_code == 403, response.text
    assert "insufficient_scope" in response.text


def test_http_mcp_tools_call_records_the_caller_ip(engine: Engine) -> None:
    token, _ = _mint_token(engine)
    tools_call = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "submit_source", "arguments": {"source": NEW_SOURCE}},
    }

    with TestClient(create_app(), follow_redirects=False) as client:
        initialized = _post(client, "/mcp", INITIALIZE, token)
        assert initialized.status_code == 200, initialized.text
        # Stateful transport: the session id issued on initialize must be
        # echoed on the tools/call POST of the same connection.
        session_id = initialized.headers.get("mcp-session-id")
        assert session_id, initialized.text
        headers = {
            "Accept": ACCEPT,
            "Authorization": f"Bearer {token}",
            "Mcp-Session-Id": session_id,
        }
        response = client.post("/mcp", json=tools_call, headers=headers)

    assert response.status_code == 200, response.text
    assert "error" not in _rpc_body(response), response.text
    with Session(engine) as session:
        entry = session.scalars(
            select(AuditLog).where(AuditLog.action == "submission.create")
        ).one()
    # Audit parity with the REST path: the peer address from the ASGI scope
    # (TestClient connects from "testclient"), not NULL.
    assert entry.entity_type == "submission"
    assert entry.ip == "testclient"
