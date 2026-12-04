"""Export payloads; the export itself is a file download, not JSON."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

ExportFormat = Literal["json", "yaml", "markdown"]


class ExportCounts(BaseModel):
    """Row counts embedded in every export (JSON/YAML top level, zip README)."""

    sources: int
    categories: int
    workflows: int
    collections: int
    notes: int
