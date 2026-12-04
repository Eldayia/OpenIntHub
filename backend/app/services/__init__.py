"""Domain services.

- ``seeding``: idempotent YAML seed loader (CLI).
- ``jobs``: job-queue helpers used by the worker.
- ``users``: accounts, authentication, first-admin bootstrap, API tokens, CLI.
- ``sources``, ``categories``, ``tags``: catalog operations.
- ``search``: full-text and trigram search.
- ``stats``: dashboard statistics.

All functions take a sync ``Session``; the API runs them through
``AsyncSession.run_sync`` so the CLI and the worker can share them.
"""

from app.services.categories import (
    archive_category,
    category_tree,
    create_category,
    list_categories,
    update_category,
)
from app.services.jobs import backoff, claim_next, complete_job, enqueue, fail_job
from app.services.search import search
from app.services.sources import (
    archive_source,
    create_source,
    get_source,
    list_sources,
    revert_source,
    update_source,
)
from app.services.stats import compute_stats
from app.services.tags import create_tag, list_tags
from app.services.users import authenticate_user, create_user, ensure_first_admin

__all__ = [
    "archive_category",
    "archive_source",
    "authenticate_user",
    "backoff",
    "category_tree",
    "claim_next",
    "complete_job",
    "compute_stats",
    "create_category",
    "create_source",
    "create_tag",
    "create_user",
    "ensure_first_admin",
    "enqueue",
    "fail_job",
    "get_source",
    "list_categories",
    "list_sources",
    "list_tags",
    "revert_source",
    "search",
    "update_category",
    "update_source",
]
