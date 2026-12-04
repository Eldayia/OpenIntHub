"""``/api/v1`` router aggregation.

``api_router`` is mounted once by ``app.main.create_app``. A new feature adds
its module under ``app/api/v1`` and appends it to ``MODULES`` here.
"""

from fastapi import APIRouter

from app.api.v1 import (
    admin,
    auth,
    categories,
    changes,
    collections,
    exports,
    favorites,
    health,
    imports,
    notes,
    search,
    sources,
    stats,
    submissions,
    tags,
    tokens,
    verification,
    workflows,
)

MODULES = (
    health,
    auth,
    sources,
    categories,
    tags,
    search,
    stats,
    tokens,
    collections,
    favorites,
    notes,
    workflows,
    submissions,
    verification,
    changes,
    imports,
    exports,
    admin,
)

api_router = APIRouter()
for _module in MODULES:
    api_router.include_router(_module.router)
