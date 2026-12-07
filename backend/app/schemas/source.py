"""Source, verification, revision and submission schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.models.enums import (
    AvailabilityStatus,
    Checker,
    CheckType,
    ConfidenceLevel,
    DifficultyLevel,
    DiscoveryOrigin,
    InteractionType,
    MaintenanceStatus,
    PricingModel,
    PricingStatus,
    SourceType,
    SubmissionOrigin,
    SubmissionStatus,
    VerificationStatus,
)
from app.schemas.category import CategoryRead, TagRead
from app.schemas.common import HttpUrlStr, InputModel, OrmModel


class CategoryCompact(OrmModel):
    """Minimal category reference used in list payloads."""

    id: UUID
    slug: str
    name: str


class SourceRead(OrmModel):
    """Complete source, as returned by ``GET /sources/{id}``."""

    id: UUID
    slug: str
    name: str
    description: str
    detailed_description: str
    homepage_url: str
    canonical_url: str | None
    documentation_url: str | None
    repository_url: str | None
    pricing_url: str | None
    api_documentation_url: str | None
    source_type: SourceType
    publisher: str | None
    license: str | None
    pricing_model: PricingModel
    free_access_details: str | None
    free_tier_limits: str | None
    account_required: bool | None
    open_source: bool | None
    self_hostable: bool | None
    api_available: bool | None
    free_api_available: bool | None
    supported_platforms: list[str]
    supported_languages: list[str]
    geographical_coverage: str | None
    difficulty_level: DifficultyLevel
    use_cases: list[str]
    usage_instructions: str | None
    limitations: str | None
    privacy_notes: str | None
    legal_notes: str | None
    interaction_type: InteractionType
    availability_status: AvailabilityStatus
    maintenance_status: MaintenanceStatus
    pricing_status: PricingStatus
    verification_status: VerificationStatus
    last_http_check_at: datetime | None
    last_functional_check_at: datetime | None
    last_pricing_check_at: datetime | None
    last_verified_at: datetime | None
    last_repository_activity_at: datetime | None
    verification_evidence: dict[str, Any]
    added_by: UUID | None
    discovery_origin: DiscoveryOrigin
    confidence_level: ConfidenceLevel
    popularity_score: int
    is_archived: bool
    user_modified: bool
    created_at: datetime
    updated_at: datetime
    categories: list[CategoryRead]
    tags: list[TagRead]


class SourceListItem(OrmModel):
    """Compact source for list and search results."""

    id: UUID
    slug: str
    name: str
    description: str
    homepage_url: str
    source_type: SourceType
    pricing_model: PricingModel
    difficulty_level: DifficultyLevel
    verification_status: VerificationStatus
    availability_status: AvailabilityStatus
    popularity_score: int
    is_archived: bool
    updated_at: datetime
    categories: list[CategoryCompact]


class _SourceFields(InputModel):
    """Descriptive fields a user may set. Worker-managed status fields,
    check timestamps, evidence and provenance are not part of payloads."""

    name: str = Field(min_length=1, max_length=255)
    homepage_url: HttpUrlStr
    description: str = ""
    detailed_description: str = ""
    canonical_url: HttpUrlStr | None = None
    documentation_url: HttpUrlStr | None = None
    repository_url: HttpUrlStr | None = None
    pricing_url: HttpUrlStr | None = None
    api_documentation_url: HttpUrlStr | None = None
    source_type: SourceType = SourceType.OTHER
    publisher: str | None = Field(default=None, max_length=255)
    license: str | None = Field(default=None, max_length=100)
    pricing_model: PricingModel = PricingModel.UNKNOWN
    free_access_details: str | None = None
    free_tier_limits: str | None = None
    account_required: bool | None = None
    open_source: bool | None = None
    self_hostable: bool | None = None
    api_available: bool | None = None
    free_api_available: bool | None = None
    supported_platforms: list[str] = []
    supported_languages: list[str] = []
    geographical_coverage: str | None = Field(default=None, max_length=255)
    difficulty_level: DifficultyLevel = DifficultyLevel.UNKNOWN
    use_cases: list[str] = []
    usage_instructions: str | None = None
    limitations: str | None = None
    privacy_notes: str | None = None
    legal_notes: str | None = None
    interaction_type: InteractionType = InteractionType.WEB_UI
    confidence_level: ConfidenceLevel = ConfidenceLevel.MEDIUM
    category_ids: list[UUID] = []
    tag_ids: list[UUID] = []


class SourceCreate(_SourceFields):
    """Payload of ``POST /sources``."""


class SourceUpdate(InputModel):
    """Payload of ``PATCH /sources/{id}``: every field is optional."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    homepage_url: HttpUrlStr | None = None
    description: str | None = None
    detailed_description: str | None = None
    canonical_url: HttpUrlStr | None = None
    documentation_url: HttpUrlStr | None = None
    repository_url: HttpUrlStr | None = None
    pricing_url: HttpUrlStr | None = None
    api_documentation_url: HttpUrlStr | None = None
    source_type: SourceType | None = None
    publisher: str | None = Field(default=None, max_length=255)
    license: str | None = Field(default=None, max_length=100)
    pricing_model: PricingModel | None = None
    free_access_details: str | None = None
    free_tier_limits: str | None = None
    account_required: bool | None = None
    open_source: bool | None = None
    self_hostable: bool | None = None
    api_available: bool | None = None
    free_api_available: bool | None = None
    supported_platforms: list[str] | None = None
    supported_languages: list[str] | None = None
    geographical_coverage: str | None = Field(default=None, max_length=255)
    difficulty_level: DifficultyLevel | None = None
    use_cases: list[str] | None = None
    usage_instructions: str | None = None
    limitations: str | None = None
    privacy_notes: str | None = None
    legal_notes: str | None = None
    interaction_type: InteractionType | None = None
    confidence_level: ConfidenceLevel | None = None
    # Status axes the worker refreshes; an administrator may also set them by hand.
    availability_status: AvailabilityStatus | None = None
    maintenance_status: MaintenanceStatus | None = None
    verification_status: VerificationStatus | None = None
    pricing_status: PricingStatus | None = None
    is_archived: bool | None = None
    category_ids: list[UUID] | None = None
    tag_ids: list[UUID] | None = None


SourceSort = Literal[
    "name",
    "created_at",
    "updated_at",
    "popularity_score",
    "last_verified_at",
    "maintenance_status",
]
SortDirection = Literal["asc", "desc"]


class SourceFilters(BaseModel):
    """Query parameters narrowing ``GET /sources``."""

    model_config = ConfigDict(extra="ignore")

    q: str | None = Field(
        default=None, max_length=200, description="Substring of name, description or URL"
    )
    category_slug: str | None = Field(
        default=None, max_length=120, description="Matches the category and its descendants"
    )
    tag: str | None = Field(default=None, max_length=120, description="Tag slug")
    pricing_model: PricingModel | None = None
    availability_status: AvailabilityStatus | None = None
    maintenance_status: MaintenanceStatus | None = None
    verification_status: VerificationStatus | None = None
    pricing_status: PricingStatus | None = None
    difficulty_level: DifficultyLevel | None = None
    open_source: bool | None = None
    self_hostable: bool | None = None
    account_required: bool | None = None
    api_available: bool | None = None
    free_api_available: bool | None = None
    source_type: SourceType | None = None
    discovery_origin: DiscoveryOrigin | None = None
    is_archived: bool | None = Field(
        default=None, description="unset: live sources only; true: archived only"
    )
    include_paid: bool = Field(
        default=False, description="Also return sources whose pricing_status is paid_only"
    )


class SourcePage(BaseModel):
    """One page of sources."""

    items: list[SourceListItem]
    total: int
    page: int
    per_page: int


class SourceSearchItem(SourceListItem):
    """List item with its relevance score (0..1, higher is better)."""

    rank: float


class VerificationQueued(BaseModel):
    """``POST /sources/{id}/verify``: the worker job that was enqueued."""

    job_id: UUID
    source_id: UUID
    status: Literal["queued"] = "queued"


class VerificationRead(OrmModel):
    """One verification check."""

    id: UUID
    source_id: UUID
    check_type: CheckType
    status: str
    http_status: int | None
    response_time_ms: int | None
    final_url: str | None
    redirect_chain: list[str]
    tls_info: dict[str, Any]
    evidence: dict[str, Any]
    error: str | None
    checker: Checker
    checked_at: datetime


class RevisionRead(OrmModel):
    """One snapshot of a source."""

    id: UUID
    source_id: UUID
    revision: int
    data: dict[str, Any]
    changed_by: str | None
    change_reason: str | None
    created_at: datetime


class SubmissionRead(OrmModel):
    """A source submission and its review state."""

    id: UUID
    submitted_by: SubmissionOrigin
    url: str
    name: str | None
    payload: dict[str, Any]
    status: SubmissionStatus
    reviewer_id: UUID | None
    reviewed_at: datetime | None
    rejection_reason: str | None
    source_id: UUID | None
    notes: str
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def kind(self) -> str:
        """What approving the submission will do, from the ``kind`` tag the
        MCP write tools set (``source`` when the intake set none)."""
        kind = self.payload.get("kind")
        return kind if isinstance(kind, str) else "source"


class SubmissionReview(InputModel):
    """Decision of ``POST /submissions/{id}/review``."""

    status: SubmissionStatus = Field(description="approved, rejected or needs_info")
    rejection_reason: str | None = None
    notes: str = ""
    source_id: UUID | None = Field(default=None, description="set when approving as a source")
