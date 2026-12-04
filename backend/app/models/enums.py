"""Enumerations stored as native PostgreSQL ENUM types.

Members are ``str`` subclasses and the database stores the member *values*
(lowercase snake_case, see ``pg_enum`` in ``base.py``), so raw SQL, seeds and
the API all share the same vocabulary.
"""

from enum import StrEnum

__all__ = [
    "AvailabilityStatus",
    "CheckType",
    "Checker",
    "ConfidenceLevel",
    "DifficultyLevel",
    "DiscoveryOrigin",
    "ImportStatus",
    "InteractionType",
    "JobStatus",
    "MaintenanceStatus",
    "PricingModel",
    "PricingStatus",
    "SourceType",
    "SubmissionOrigin",
    "SubmissionStatus",
    "VerificationStatus",
]


class SourceType(StrEnum):
    """Kind of resource a source is."""

    WEB_TOOL = "web_tool"
    CLI = "cli"
    DESKTOP = "desktop"
    MOBILE_APP = "mobile_app"
    BROWSER_EXTENSION = "browser_extension"
    SELF_HOSTABLE = "self_hostable"
    API = "api"
    DATASET = "dataset"
    DOCUMENTATION = "documentation"
    LEARNING = "learning"
    OTHER = "other"


class PricingModel(StrEnum):
    """How a source is paid for."""

    FREE = "free"
    FREE_ACCOUNT = "free_account"
    FREEMIUM = "freemium"
    PAID = "paid"
    UNKNOWN = "unknown"


class DifficultyLevel(StrEnum):
    """Effort needed to use a source or workflow."""

    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"
    UNKNOWN = "unknown"


class InteractionType(StrEnum):
    """Main way a user interacts with a source."""

    WEB_UI = "web_ui"
    API = "api"
    CLI = "cli"
    DESKTOP = "desktop"
    MOBILE = "mobile"
    MIXED = "mixed"


class AvailabilityStatus(StrEnum):
    """Is the source reachable and usable right now?"""

    ACTIVE = "active"
    DEGRADED = "degraded"
    TEMPORARILY_UNAVAILABLE = "temporarily_unavailable"
    MANUAL_CHECK_REQUIRED = "manual_check_required"
    RESTRICTED = "restricted"
    UNKNOWN = "unknown"


class MaintenanceStatus(StrEnum):
    """Is the source still maintained by its publisher?"""

    MAINTAINED = "maintained"
    STALE = "stale"
    ABANDONED = "abandoned"
    ARCHIVED = "archived"
    UNKNOWN = "unknown"


class PricingStatus(StrEnum):
    """Outcome of the last pricing check."""

    FREE_CONFIRMED = "free_confirmed"
    FREE_TIER_CHANGED = "free_tier_changed"
    PAID_ONLY = "paid_only"
    UNKNOWN = "unknown"


class VerificationStatus(StrEnum):
    """Global verification state of a source."""

    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    PENDING = "pending"
    FAILED = "failed"


class DiscoveryOrigin(StrEnum):
    """How a source entered the catalog."""

    MANUAL = "manual"
    SEED = "seed"
    IMPORT = "import"
    HERMES = "hermes"
    EXTENSION = "extension"


class ConfidenceLevel(StrEnum):
    """Trust in the metadata of a source."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class SubmissionOrigin(StrEnum):
    """Where a source submission comes from."""

    MANUAL = "manual"
    HERMES = "hermes"
    EXTENSION = "extension"
    IMPORT = "import"


class SubmissionStatus(StrEnum):
    """Review state of a source submission."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    NEEDS_INFO = "needs_info"


class CheckType(StrEnum):
    """Kind of verification check."""

    HTTP = "http"
    FUNCTIONAL = "functional"
    PRICING = "pricing"
    REPOSITORY = "repository"


class Checker(StrEnum):
    """Who performed a verification check."""

    WORKER = "worker"
    HERMES = "hermes"
    MANUAL = "manual"


class ImportStatus(StrEnum):
    """State of an import job."""

    PENDING = "pending"
    PREVIEW = "preview"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class JobStatus(StrEnum):
    """State of a queued job."""

    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
