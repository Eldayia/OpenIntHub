"""SQLAlchemy 2 ORM models.

Importing ``app.models`` registers every mapped class on ``Base.metadata`` so
Alembic autogenerate and ``Base.metadata.create_all`` see the full schema.
"""

from app.models.audit import AuditLog, Notification
from app.models.base import Base
from app.models.category import Category, Tag
from app.models.collection import Collection, CollectionItem, Favorite
from app.models.enums import (
    AvailabilityStatus,
    Checker,
    CheckType,
    ConfidenceLevel,
    DifficultyLevel,
    DiscoveryOrigin,
    ImportStatus,
    InteractionType,
    JobStatus,
    MaintenanceStatus,
    PricingModel,
    PricingStatus,
    SourceType,
    SubmissionOrigin,
    SubmissionStatus,
    VerificationStatus,
)
from app.models.jobs import ImportJob, JobQueue, ScheduledJob
from app.models.note import PersonalNote
from app.models.settings import AppSetting
from app.models.source import (
    Source,
    SourceRevision,
    SourceSubmission,
    SourceVerification,
    source_categories,
    source_tags,
)
from app.models.user import ApiToken, User, UserSettings
from app.models.workflow import Workflow, WorkflowStep

__all__ = [
    "ApiToken",
    "AppSetting",
    "AuditLog",
    "AvailabilityStatus",
    "Base",
    "Category",
    "CheckType",
    "Checker",
    "Collection",
    "CollectionItem",
    "ConfidenceLevel",
    "DifficultyLevel",
    "DiscoveryOrigin",
    "Favorite",
    "ImportJob",
    "ImportStatus",
    "InteractionType",
    "JobQueue",
    "JobStatus",
    "MaintenanceStatus",
    "Notification",
    "PersonalNote",
    "PricingModel",
    "PricingStatus",
    "ScheduledJob",
    "Source",
    "SourceRevision",
    "SourceSubmission",
    "SourceType",
    "SourceVerification",
    "SubmissionOrigin",
    "SubmissionStatus",
    "Tag",
    "User",
    "UserSettings",
    "VerificationStatus",
    "Workflow",
    "WorkflowStep",
    "source_categories",
    "source_tags",
]
