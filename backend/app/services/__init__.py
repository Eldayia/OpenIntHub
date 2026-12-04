"""Domain services.

- ``seeding``: idempotent YAML seed loader (CLI).
- ``jobs``: job-queue helpers used by the worker.
- ``users``: accounts, authentication, first-admin bootstrap, API tokens, CLI.
- ``sources``, ``categories``, ``tags``: catalog operations.
- ``search``: full-text and trigram search.
- ``stats``: dashboard statistics.

All functions take a sync ``Session``; the API runs them through
``AsyncSession.run_sync`` so the CLI and the worker can share them.

Nothing is imported eagerly: the public names below resolve lazily
(PEP 562), so ``python -m app.services.seeding`` and
``python -m app.services.users`` execute their module exactly once.
"""

from importlib import import_module
from typing import Any

_EXPORTS = {
    "archive_category": "app.services.categories",
    "archive_source": "app.services.sources",
    "authenticate_user": "app.services.users",
    "backoff": "app.services.jobs",
    "category_tree": "app.services.categories",
    "claim_next": "app.services.jobs",
    "complete_job": "app.services.jobs",
    "compute_stats": "app.services.stats",
    "create_category": "app.services.categories",
    "create_source": "app.services.sources",
    "create_tag": "app.services.tags",
    "create_user": "app.services.users",
    "ensure_first_admin": "app.services.users",
    "enqueue": "app.services.jobs",
    "fail_job": "app.services.jobs",
    "get_source": "app.services.sources",
    "list_categories": "app.services.categories",
    "list_sources": "app.services.sources",
    "list_tags": "app.services.tags",
    "revert_source": "app.services.sources",
    "search": "app.services.search",
    "update_category": "app.services.categories",
    "update_source": "app.services.sources",
}


def __getattr__(name: str) -> Any:
    """Resolve a public service name on first use (PEP 562)."""
    module_name = _EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(module_name), name)
    globals()[name] = value
    return value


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
