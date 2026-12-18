"""Global market series: the fixed catalog (``seeds/global_series.yaml``), file imports with
revisions, manual entries with evidence, free-source collectors (World Bank Pink Sheet, FRED,
ECB), the read API's data and the chain's ``global`` price source.

Modules: ``reader`` (xlsx/csv to cells), ``dates``, ``catalog`` (symbol lookups), ``detect``
(presets and column auto-detection), ``importer`` (dry run / apply / revisions / manual),
``read`` (series list, one series, provenance), ``chain`` (prices for the chain),
``template`` (the generic-preset workbook), ``collectors`` (honest downloads).
"""
from __future__ import annotations

from datetime import UTC, datetime

PARSER_VERSION = "1"
PRESETS = ("platts_excel", "fastmarkets_excel", "generic", "world_bank_pink_sheet", "fred_csv",
           "ecb_csv")
RAW_SOURCE = "global"
EVIDENCE_SOURCE = "global_evidence"


class GlobalImportError(ValueError):
    """A refused import; ``message_fa`` is the Persian ``detail``, ``status`` the HTTP code."""

    def __init__(self, message_fa: str, status: int = 422, code: str | None = None):
        super().__init__(message_fa)
        self.message_fa = message_fa
        self.status = status
        self.code = code  # duplicate | empty | layout | None


def iso_utc(dt: datetime | None) -> str | None:
    """``2026-12-18T10:00:00Z``; a naive time (as SQLite returns it) is UTC."""
    if dt is None:
        return None
    dt = dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
