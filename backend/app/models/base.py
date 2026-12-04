"""Declarative base and shared column helpers.

Column types are derived from the ``Mapped[...]`` annotations through
``type_annotation_map``: ``datetime`` columns are ``TIMESTAMPTZ``, ``UUID``
columns are ``UUID``, ``dict`` and ``list`` columns are ``JSONB``.
"""

import enum
import re
from datetime import datetime
from typing import Any, ClassVar
from uuid import UUID, uuid4

from sqlalchemy import DateTime, MetaData, Uuid, func
from sqlalchemy import Enum as SaEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedColumn, mapped_column

# Stable constraint names so Alembic can reference them in later migrations.
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def _member_values(cls: type[enum.Enum]) -> list[str]:
    return [member.value for member in cls]


def _snake_case(name: str) -> str:
    """``PricingModel`` -> ``pricing_model`` (PostgreSQL type name)."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def pg_enum[EnumT: enum.Enum](enum_cls: type[EnumT], name: str | None = None) -> SaEnum:
    """Map a ``str`` enum to a native PostgreSQL ENUM storing member values."""
    return SaEnum(
        enum_cls,
        name=name or _snake_case(enum_cls.__name__),
        native_enum=True,
        values_callable=_member_values,
        validate_strings=True,
    )


def uuid_pk() -> MappedColumn[UUID]:
    """Primary key column with a client-side ``uuid4`` default."""
    return mapped_column(Uuid, primary_key=True, default=uuid4)


class Base(DeclarativeBase):
    """Declarative base shared by every model."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    type_annotation_map: ClassVar[dict[type[Any], Any]] = {
        datetime: DateTime(timezone=True),
        UUID: Uuid,
        dict[str, Any]: JSONB,
        list[str]: JSONB,
        list[Any]: JSONB,
    }


class TimestampMixin:
    """``created_at`` / ``updated_at`` managed by the database clock."""

    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class CreatedAtMixin:
    """Append-only tables only get ``created_at``."""

    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
