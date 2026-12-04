"""Source submissions: the suggestion form and the review decisions.

The submission row itself only stores the URL, the name and a free-form
``payload``; the create endpoint folds ``category_slug``, ``tags``, the
submitter id and the duplicate flag into that payload.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import HttpUrlStr, InputModel
from app.schemas.source import SubmissionRead


class SubmissionCreate(InputModel):
    """Payload of ``POST /submissions``: one suggested source."""

    url: HttpUrlStr
    name: str | None = Field(default=None, max_length=255)
    category_slug: str | None = Field(default=None, max_length=120)
    tags: list[str] = []
    notes: str = ""


class SubmissionReject(InputModel):
    """Payload of ``POST /submissions/{id}/reject``."""

    reason: str | None = None


class SubmissionReviewAction(InputModel):
    """Payload of ``POST /submissions/{id}/review``: approve or reject."""

    action: Literal["approve", "reject"] = Field(description="'approve' or 'reject'")
    reason: str | None = None


class SubmissionPage(BaseModel):
    """One page of submissions."""

    items: list[SubmissionRead]
    total: int
    page: int
    per_page: int
