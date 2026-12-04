"""Application-wide key/value settings (JSONB values, admin-editable)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AppSetting(Base):
    """One settings namespace stored as a JSON object. Written only through
    ``PATCH /admin/settings``; the defaults live in ``app.services.admin``."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
