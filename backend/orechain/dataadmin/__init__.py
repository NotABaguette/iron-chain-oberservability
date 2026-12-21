"""Data admin: what each source holds, its automatic-collection switch, backup + reset,
re-collect jobs and own-file imports (``/api/admin/data/*``, ``python -m orechain data ...``).

Modules: ``switches`` (``<data>/settings.json``), ``inventory`` (the source rows), ``backup``
(SQLite online backup, the approach of ``scripts/sqlite_backup.py``), ``reset``, ``jobs``
(request files in ``<data>/jobs/``, run by the scheduler process), ``imports`` (IME trade
report, dollar rates, Codal months), ``templates``, ``cli``.
"""
from __future__ import annotations

SOURCES = ("ime", "codal", "fx", "global", "manual")
RESET_SOURCES = SOURCES + ("all",)
RECOLLECT_SOURCES = ("ime", "codal", "fx", "global")
IMPORT_SOURCES = ("ime", "fx", "codal")

NAMES_FA = {"ime": "بورس کالا", "codal": "کدال", "fx": "نرخ دلار (TGJU)",
            "global": "قیمت‌های جهانی", "manual": "ورود دستی"}

# Raw-store sources (``raw_document.source``) that belong to each data source.
RAW_SOURCES = {"ime": ("ime", "import_ime"), "codal": ("codal", "import_codal"),
               "fx": ("tgju", "import_fx"), "global": ("global", "global_evidence"),
               "manual": ()}

# ``collector_run.collector`` names of each source (for ``last_run``).
COLLECTORS = {"ime": ("ime",), "codal": ("codal_search", "codal_report", "codal_parse"),
              "fx": ("fx_tgju",), "global": ("global_worldbank", "global_fred", "global_ecb"),
              "manual": ()}

# Scheduler job → the source whose switch it obeys.
JOB_SOURCE = {"fx": "fx", "ime": "ime", "codal": "codal", "global": "global"}


class DataAdminError(Exception):
    """A refused request; ``message_fa`` is the Persian ``detail``, ``status`` the HTTP code."""

    def __init__(self, message_fa: str, status: int = 422):
        super().__init__(message_fa)
        self.message_fa = message_fa
        self.status = status
