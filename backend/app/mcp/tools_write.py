"""Write-side MCP tools: Hermes proposes, an administrator disposes.

Writes never publish anything directly. Except for the two documented cases
(``add_verification_evidence`` with an ``http_status`` records one check
result, ``report_broken_source`` flags the source for manual check) every
tool creates a ``SourceSubmission`` row tagged ``submitted_by=hermes`` for
an administrator to review. Echoed text is untrusted external data.

What approving one of those submissions does depends on the ``kind`` tag
the tools leave in its payload: ``source`` creates the source with its
first revision, ``update`` applies the suggested field on the targeted
source, ``category`` creates the suggested category, ``note`` and
``evidence`` write a note for the reviewing administrator on the target,
and ``broken`` flags it ``temporarily_unavailable``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import session_scope
from app.mcp.auth import current_auth
from app.mcp.tools_read import (
    LIST_LIMIT,
    UNTRUSTED_NOTICE,
    _sanitize_text,
    _sanitize_value,
    resolve_source,
)
from app.models import (
    AvailabilityStatus,
    Category,
    Checker,
    CheckType,
    Source,
    SourceSubmission,
    SourceVerification,
    SubmissionOrigin,
)
from app.schemas.submission import SubmissionCreate
from app.security.audit import record_audit
from app.security.tokens import AuthContext
from app.services.jobs import enqueue
from app.services.seeding import slugify
from app.services.sources import EDITABLE_FIELDS, VERIFY_JOB_TYPE, write_revision
from app.services.submissions import create_submission


def _submission_create(**kwargs: Any) -> SubmissionCreate:
    """Submission schema or a clean ``ToolError`` naming the first problem."""
    try:
        return SubmissionCreate(**kwargs)
    except ValidationError as exc:
        raise ToolError(f"invalid submission: {exc.errors(include_url=False)[0]['msg']}") from exc


def _create_hermes_submission(
    session: Session,
    data: SubmissionCreate,
    *,
    auth: AuthContext,
    kind: str,
    extra: dict[str, Any] | None = None,
) -> SourceSubmission:
    """Record a submission on Hermes' behalf, tagged with its ``kind``.

    ``create_submission`` writes the ``submission.create`` audit entry; the
    payload is then extended with a fresh dict (JSONB columns track
    reassignment, not in-place edits) and the origin set to ``hermes``.
    """
    submission = create_submission(session, data, actor=auth)
    submission.submitted_by = SubmissionOrigin.HERMES
    submission.payload = {**submission.payload, "kind": kind, **(extra or {})}
    session.flush()
    return submission


def _proposal_data(item: Any) -> SubmissionCreate:
    """Submission schema built from one raw proposal object."""
    if not isinstance(item, dict):
        raise ToolError("each source must be an object")
    url = item.get("url")
    if not isinstance(url, str) or not url.strip():
        raise ToolError("'url' is required and must be a string")
    name = item.get("name")
    if name is not None and not isinstance(name, str):
        raise ToolError("'name' must be a string")
    category_slug = item.get("category_slug")
    if category_slug is not None and not isinstance(category_slug, str):
        raise ToolError("'category_slug' must be a string")
    raw_tags = item.get("tags")
    if raw_tags is not None and not isinstance(raw_tags, list):
        raise ToolError("'tags' must be a list of strings")
    notes = item.get("notes")
    if notes is not None and not isinstance(notes, str):
        raise ToolError("'notes' must be a string")
    return _submission_create(
        url=url.strip(),
        name=name,
        category_slug=category_slug,
        tags=[tag for tag in raw_tags if isinstance(tag, str)] if raw_tags is not None else [],
        notes=notes if notes is not None else "",
    )


def _submit_one(session: Session, item: Any, auth: AuthContext) -> SourceSubmission:
    """One Hermes source proposal (kind=source, raw data kept for review)."""
    return _create_hermes_submission(
        session,
        _proposal_data(item),
        auth=auth,
        kind="source",
        extra={"proposal": _sanitize_value(item)},
    )


def _http_availability(http_status: int) -> AvailabilityStatus:
    """Availability implied by one HTTP status code."""
    if 200 <= http_status < 400:
        return AvailabilityStatus.ACTIVE
    if http_status in (401, 403, 429):
        return AvailabilityStatus.MANUAL_CHECK_REQUIRED
    return AvailabilityStatus.TEMPORARILY_UNAVAILABLE


def _category_by_slug(session: Session, slug: str) -> Category | None:
    stmt = select(Category).where(Category.slug == slug)
    category: Category | None = session.scalars(stmt).first()
    return category


def _require_source(session: Session, source_id: str) -> Source:
    """Resolve a source by UUID or slug or fail with ``source_not_found``."""
    source = resolve_source(session, source_id)
    if source is None:
        raise ToolError("source_not_found")
    return source


def submit_source(source: dict[str, Any]) -> dict[str, Any]:
    (
        """Propose one new source for the catalog.

    ``source`` must carry ``url`` (absolute http/https); ``name``,
    ``category_slug``, ``tags`` and ``notes`` are optional and every other
    key is kept in the submission payload for the administrator who reviews
    it. The catalog is not modified until the submission is approved.

    """
        + UNTRUSTED_NOTICE
    )
    auth = current_auth()
    with session_scope() as session:
        submission = _submit_one(session, source, auth)
        return {
            "submission_id": str(submission.id),
            "status": submission.status.value,
            "url": _sanitize_text(submission.url, 500),
            "duplicate_of": submission.payload.get("duplicate_of"),
        }


def submit_sources_batch(sources: list[dict[str, Any]]) -> dict[str, Any]:
    (
        """Propose up to 50 sources in one call (same shape as ``submit_source``).

    Items are independent: a rejected item is reported in the results and
    never prevents the others from being recorded.

    """
        + UNTRUSTED_NOTICE
    )
    if not isinstance(sources, list):
        raise ToolError("'sources' must be a list of objects")
    if len(sources) > LIST_LIMIT:
        raise ToolError(f"batch_too_large: at most {LIST_LIMIT} sources per batch")
    auth = current_auth()
    results: list[dict[str, Any]] = []
    with session_scope() as session:
        for index, item in enumerate(sources):
            try:
                # A savepoint per item: a failure rolls back only that item,
                # never the ones recorded before it in the same transaction.
                with session.begin_nested():
                    submission = _submit_one(session, item, auth)
            except Exception as exc:  # one bad item must not sink the batch
                results.append({"index": index, "ok": False, "error": _sanitize_text(exc)})
            else:
                results.append({"index": index, "ok": True, "submission_id": str(submission.id)})
    created = sum(1 for result in results if result["ok"])
    return {"count": len(results), "created": created, "results": results}


def suggest_source_update(
    source_id: str, field: str, value: Any, justification: str
) -> dict[str, Any]:
    (
        """Suggest one field change on an existing source.

    ``field`` must be one of the editable source columns (the error lists
    them all); the suggestion becomes a review submission and the source
    itself is not modified.

    """
        + UNTRUSTED_NOTICE
    )
    auth = current_auth()
    field = str(field).strip()
    if field not in EDITABLE_FIELDS:
        raise ToolError("invalid_field: choose one of " + ", ".join(EDITABLE_FIELDS))
    if not str(justification).strip():
        raise ToolError("'justification' is required")
    with session_scope() as session:
        source = _require_source(session, source_id)
        submission = _create_hermes_submission(
            session,
            _submission_create(url=source.homepage_url, name=source.name, notes=justification),
            auth=auth,
            kind="update",
            extra={
                "source_id": str(source.id),
                "field": field,
                "value": _sanitize_value(value),
                "justification": _sanitize_text(justification),
            },
        )
        return {
            "submission_id": str(submission.id),
            "source_id": str(source.id),
            "field": field,
            "status": submission.status.value,
        }


def add_verification_evidence(
    source_id: str, evidence: dict[str, Any], note: str | None = None
) -> dict[str, Any]:
    (
        """Attach verification evidence to a source.

    When ``evidence`` carries a non-boolean integer ``http_status`` the
    check is recorded immediately: 2xx/3xx maps to ``active``, 401/403/429
    to ``manual_check_required``, anything else to
    ``temporarily_unavailable``; the source's availability is NOT changed.
    Any other evidence waits in the review queue as a submission.

    """
        + UNTRUSTED_NOTICE
    )
    if not isinstance(evidence, dict):
        raise ToolError("'evidence' must be an object")
    auth = current_auth()
    with session_scope() as session:
        source = _require_source(session, source_id)
        http_status = evidence.get("http_status")
        if isinstance(http_status, int) and not isinstance(http_status, bool):
            stored = {**evidence}
            if note is not None:
                stored["note"] = note
            availability = _http_availability(http_status)
            verification = SourceVerification(
                source_id=source.id,
                check_type=CheckType.HTTP,
                checker=Checker.HERMES,
                status=availability.value,
                http_status=http_status,
                evidence=_sanitize_value(stored),
                checked_at=datetime.now(UTC),
            )
            session.add(verification)
            session.flush()
            record_audit(
                session,
                "source.evidence_add",
                actor=auth,
                entity_type="source",
                entity_id=str(source.id),
                details={"via": "mcp", "http_status": http_status},
            )
            return {
                "recorded": True,
                "verification_id": str(verification.id),
                "http_status": http_status,
                "availability": availability.value,
            }
        submission = _create_hermes_submission(
            session,
            _submission_create(url=source.homepage_url, name=source.name, notes=note or ""),
            auth=auth,
            kind="evidence",
            extra={
                "source_id": str(source.id),
                "evidence": _sanitize_value(evidence),
                **({"note": _sanitize_text(note)} if note is not None else {}),
            },
        )
        return {
            "recorded": False,
            "submission_id": str(submission.id),
            "status": submission.status.value,
        }


def report_broken_source(
    source_id: str, reason: str, observed_at: str | None = None
) -> dict[str, Any]:
    (
        """Report a source as broken.

    The source is flagged ``manual_check_required`` right away (a revision
    snapshot records the change) and a ``broken`` submission carrying the
    reason waits for review; ``observed_at`` is recorded verbatim next to
    it.

    """
        + UNTRUSTED_NOTICE
    )
    if not str(reason).strip():
        raise ToolError("'reason' is required")
    auth = current_auth()
    with session_scope() as session:
        source = _require_source(session, source_id)
        submission = _create_hermes_submission(
            session,
            _submission_create(url=source.homepage_url, name=source.name, notes=reason),
            auth=auth,
            kind="broken",
            extra={
                "source_id": str(source.id),
                "reason": _sanitize_text(reason),
                **({"observed_at": _sanitize_text(observed_at)} if observed_at is not None else {}),
            },
        )
        source.availability_status = AvailabilityStatus.MANUAL_CHECK_REQUIRED
        session.flush()
        write_revision(session, source, actor=auth, reason="broken source reported via MCP")
        return {
            "submission_id": str(submission.id),
            "source_id": str(source.id),
            "availability_status": source.availability_status.value,
        }


def request_source_verification(source_id: str) -> dict[str, Any]:
    (
        """Queue an HTTP verification job for one source.

    Idempotent: while the same job is queued or running it is reused. No
    submission is created; the worker updates the source when it runs.

    """
        + UNTRUSTED_NOTICE
    )
    auth = current_auth()
    with session_scope() as session:
        source = _require_source(session, source_id)
        job = enqueue(session, VERIFY_JOB_TYPE, {"source_id": str(source.id)})
        record_audit(
            session,
            "source.verify_request",
            actor=auth,
            entity_type="source",
            entity_id=str(source.id),
            details={"via": "mcp", "job_id": str(job.id)},
        )
        return {"queued": True, "job_id": str(job.id), "source_id": str(source.id)}


def suggest_category(
    name: str, parent_slug: str | None = None, justification: str = ""
) -> dict[str, Any]:
    (
        """Suggest a new category for the taxonomy.

    ``parent_slug`` optionally nests it under an existing category (the
    parent must exist); the suggestion carries the synthetic URL
    ``openint://category/<slug>`` so the review queue never confuses it with
    a web source.

    """
        + UNTRUSTED_NOTICE
    )
    name = str(name).strip()
    if not name:
        raise ToolError("'name' is required")
    slug = slugify(name)
    if not slug:
        raise ToolError("'name' cannot be turned into a slug")
    auth = current_auth()
    with session_scope() as session:
        parent: Category | None = None
        if parent_slug is not None:
            parent = _category_by_slug(session, parent_slug)
            if parent is None:
                raise ToolError("parent_not_found")
        payload: dict[str, Any] = {
            "submitter_id": str(auth.user.id),
            "kind": "category",
            "slug": slug,
            "parent_slug": parent_slug,
            "justification": _sanitize_text(justification),
        }
        if parent is not None:
            payload["parent_id"] = str(parent.id)
        submission = SourceSubmission(
            submitted_by=SubmissionOrigin.HERMES,
            url=f"openint://category/{slug}",
            name=name[:255],
            payload=payload,
            notes=_sanitize_text(justification),
        )
        session.add(submission)
        session.flush()
        record_audit(
            session,
            "submission.create",
            actor=auth,
            entity_type="submission",
            entity_id=str(submission.id),
            details={"url": submission.url, "via": "mcp"},
        )
        return {
            "submission_id": str(submission.id),
            "slug": slug,
            "parent_slug": parent_slug,
            "status": submission.status.value,
        }


def add_public_source_note(source_id: str, note: str) -> dict[str, Any]:
    (
        """Attach a public note to a source; it waits for review like every
    other submission.

    """
        + UNTRUSTED_NOTICE
    )
    note = str(note)
    if not note.strip():
        raise ToolError("'note' is required")
    auth = current_auth()
    with session_scope() as session:
        source = _require_source(session, source_id)
        submission = _create_hermes_submission(
            session,
            _submission_create(url=source.homepage_url, name=source.name, notes=note),
            auth=auth,
            kind="note",
            extra={"source_id": str(source.id), "note": _sanitize_text(note)},
        )
        return {
            "submission_id": str(submission.id),
            "source_id": str(source.id),
            "status": submission.status.value,
        }


def register_write_tools(mcp: FastMCP[Any]) -> None:
    """Attach the eight write-side tools to ``mcp``."""
    mcp.tool(submit_source)
    mcp.tool(submit_sources_batch)
    mcp.tool(suggest_source_update)
    mcp.tool(add_verification_evidence)
    mcp.tool(report_broken_source)
    mcp.tool(request_source_verification)
    mcp.tool(suggest_category)
    mcp.tool(add_public_source_note)
