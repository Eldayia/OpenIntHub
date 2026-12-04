"""Shared Pydantic v2 base classes and annotated scalar types."""

from __future__ import annotations

from typing import Annotated
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

_SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


class OrmModel(BaseModel):
    """Schema that can be built from an ORM instance (``from_attributes``)."""

    model_config = ConfigDict(from_attributes=True)


class InputModel(BaseModel):
    """Schema built from a request body: unknown fields are rejected."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")


def check_http_url(value: str) -> str:
    """Require an absolute http(s) URL (plain ``str`` keeps JSON round-trips simple)."""
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        msg = "must be an absolute http:// or https:// URL"
        raise ValueError(msg)
    return value


HttpUrlStr = Annotated[str, AfterValidator(check_http_url)]
SlugStr = Annotated[str, StringConstraints(pattern=_SLUG_PATTERN)]
