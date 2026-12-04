"""JSON MCP resources over the OpenINT Hub catalog.

Four read-only snapshots: catalog stats, the nested category tree, pending
submissions and recent audit changes. Like the tools, they open their own
database session and their content is untrusted external data.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from sqlalchemy import select

from app.db import session_scope
from app.mcp.tools_read import (
    LIST_LIMIT,
    UNTRUSTED_NOTICE,
    _sanitize_mapping,
    _sanitize_text,
    _sanitize_value,
)
from app.models import SourceSubmission, SubmissionStatus
from app.services.admin import list_audit
from app.services.categories import category_tree
from app.services.stats import compute_stats


def register_resources(mcp: FastMCP[Any]) -> None:
    """Attach the four JSON resources to ``mcp``."""

    @mcp.resource("openint://catalog/stats", mime_type="application/json")
    def catalog_stats() -> dict[str, Any]:
        (
            """Live catalog counters: totals, recent changes, upcoming jobs.

        """
            + UNTRUSTED_NOTICE
        )
        with session_scope() as session:
            return _sanitize_mapping(compute_stats(session).model_dump(mode="json"))

    @mcp.resource("openint://categories/tree", mime_type="application/json")
    def categories_tree() -> dict[str, Any]:
        (
            """The nested category taxonomy, every node with its live source
        count (descendants included).

        """
            + UNTRUSTED_NOTICE
        )
        with session_scope() as session:
            tree = category_tree(session)
            return {
                "root_count": len(tree),
                "roots": _sanitize_value([node.model_dump(mode="json") for node in tree]),
            }

    @mcp.resource("openint://submissions/pending", mime_type="application/json")
    def pending_submissions() -> dict[str, Any]:
        (
            """Submissions waiting for review, newest first (max 50).

        """
            + UNTRUSTED_NOTICE
        )
        with session_scope() as session:
            rows = session.scalars(
                select(SourceSubmission)
                .where(SourceSubmission.status == SubmissionStatus.PENDING)
                .order_by(SourceSubmission.created_at.desc())
                .limit(LIST_LIMIT)
            )
            items = [
                {
                    "id": str(row.id),
                    "submitted_by": row.submitted_by.value,
                    "kind": row.payload.get("kind", "source"),
                    "url": _sanitize_text(row.url, 500),
                    "name": _sanitize_text(row.name, 255) if row.name is not None else None,
                    "created_at": (
                        row.created_at.isoformat() if row.created_at is not None else None
                    ),
                }
                for row in rows
            ]
            return {"count": len(items), "submissions": items}

    @mcp.resource("openint://changes/recent", mime_type="application/json")
    def recent_changes() -> dict[str, Any]:
        (
            """The 20 most recent audit-trail entries, newest first.

        """
            + UNTRUSTED_NOTICE
        )
        with session_scope() as session:
            entries, total = list_audit(session, per_page=20)
            return {
                "total": total,
                "count": len(entries),
                "changes": _sanitize_value([entry.model_dump(mode="json") for entry in entries]),
            }
