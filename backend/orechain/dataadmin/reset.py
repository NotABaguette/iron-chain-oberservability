"""Wipe a source, always after a full backup: ``POST /api/admin/data/reset``,
``python -m orechain data reset``.

Order: refuse while a re-collect job of the source is queued or running (or one of its
collectors has been ``running`` for less than ``BUSY_HOURS``) → full backup
(``backup.make_backup``; on failure nothing is deleted) → one transaction deleting the
source's rows and its raw-store index rows, with the audit entry → move the source's raw
folders (``<raw>/<raw source>/``) into ``<backup>/raw/`` → invalidate the metrics cache.

Deleted per source (``inventory.TABLES``; plus ``data_import`` rows of the source and
``raw_document`` rows of its raw sources):

- ``ime``: ime_trade. Before deleting, the symbol code → category lookup is written to
  ``<data>/ime_symbol_category.yaml`` (``imecodes.snapshot``) so own-file imports still
  know every code that was collected.
- ``codal``: company_month, company_energy_month, company_input_month, codal_fact,
  codal_letter; ``codal_state.json`` forgets which tickers were fully listed (its
  cool-down is kept).
- ``fx``: fx_rate. ``global``: mkt_obs, mkt_import (the catalog stays).
- ``manual``: price_obs, national_stat.
- ``all``: all of the above.

Never touched: users, api_token, audit_log, product, company, mapping_rule, chain_link,
chain_link_input, energy_tariff, official_ratio, mkt_series, mkt_instrument,
mkt_spec_version, collector_run, settings.json.

Undo: stop the services, copy ``<backup>/app.db`` over the database and move
``<backup>/raw/*`` back into the raw folder.
"""
from __future__ import annotations

import logging
import shutil
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select

from orechain.core import clock
from orechain.core.config import get_settings
from orechain.core.db import session_scope
from orechain.dataadmin import (COLLECTORS, NAMES_FA, RAW_SOURCES, RESET_SOURCES, SOURCES,
                                DataAdminError, jobs)
from orechain.dataadmin.backup import BackupFailed, display_path, make_backup
from orechain.dataadmin.inventory import TABLES
from orechain.models import AuditLog, CollectorRun, DataImport, RawDocument

log = logging.getLogger(__name__)
BUSY_HOURS = 2
KEPT = ("users", "api_token", "audit_log", "product", "company", "mapping_rule", "chain_link",
        "chain_link_input", "energy_tariff", "official_ratio", "mkt_series", "mkt_instrument",
        "mkt_spec_version", "collector_run")


def _targets(source: str) -> tuple[str, ...]:
    return SOURCES if source == "all" else (source,)


def check(source: str, confirm: str | None) -> tuple[str, ...]:
    if source not in RESET_SOURCES:
        raise DataAdminError(f"منبع نامعتبر است: «{source}»؛ مقدارهای مجاز: "
                             f"{', '.join(RESET_SOURCES)}.")
    if (confirm or "").strip() != source:
        raise DataAdminError(f"برای تأیید، نام منبع («{source}») را دقیقاً در «confirm» بنویسید.")
    targets = _targets(source)
    for src in targets:
        job = jobs.active(src)
        if job is not None:
            raise DataAdminError(f"کار جمع‌آوری دوبارهٔ «{job['id']}» برای {NAMES_FA[src]} در "
                                 f"صف یا در حال اجراست؛ اول آن را لغو کنید یا تا پایانش صبر "
                                 f"کنید.", 409)
    since = datetime.now(UTC) - timedelta(hours=BUSY_HOURS)
    names = [c for src in targets for c in COLLECTORS[src]]
    if names:
        with session_scope() as s:
            busy = s.scalar(select(CollectorRun).where(
                CollectorRun.collector.in_(names), CollectorRun.status == "running",
                CollectorRun.started_at >= since).limit(1))
            if busy is not None:
                raise DataAdminError(f"جمع‌آورِ «{busy.collector}» همین حالا در حال اجراست "
                                     f"(از {busy.started_at:%H:%M} UTC)؛ چند دقیقه بعد دوباره "
                                     f"امتحان کنید.", 409)
    return targets


def reset(source: str, confirm: str | None, username: str) -> dict:
    targets = check(source, confirm)
    if "ime" in targets:
        from orechain.dataadmin import imecodes
        with session_scope() as s:
            imecodes.snapshot(s)
    try:
        target = make_backup(source)
    except BackupFailed as exc:
        log.error("reset %s refused: backup failed: %s", source, exc)
        raise DataAdminError(f"پشتیبان‌گیری انجام نشد، پس هیچ داده‌ای پاک نشد: {exc}", 500
                             ) from None
    deleted: dict[str, int] = {}
    raw_sources = [rs for src in targets for rs in RAW_SOURCES[src]]
    with session_scope() as s:
        for src in targets:
            for model in TABLES[src]:
                n = s.execute(delete(model)).rowcount or 0
                deleted[model.__tablename__] = deleted.get(model.__tablename__, 0) + int(n)
        imp = [src for src in targets if src in ("ime", "fx", "codal")]
        if imp:
            deleted["data_import"] = int(s.execute(
                delete(DataImport).where(DataImport.source.in_(imp))).rowcount or 0)
        if raw_sources:
            deleted["raw_document"] = int(s.execute(
                delete(RawDocument).where(RawDocument.source.in_(raw_sources))).rowcount or 0)
        detail = (f"source={source} backup={display_path(target)} deleted="
                  + ",".join(f"{k}:{v}" for k, v in deleted.items()))
        s.add(AuditLog(username=username, action="data.reset", detail=detail[:4000],
                       at=datetime.now(UTC)))
    moved = _move_raw(raw_sources, target)
    if "codal" in targets:
        _forget_listing()
    from orechain.metrics.common import invalidate_cache
    invalidate_cache()
    log.info("reset %s by %s: %s; %d raw files moved to %s", source, username, deleted, moved,
             target)
    return {"ok": True, "backup": display_path(target), "deleted": deleted,
            "raw_files_moved": moved, "at": clock.iso(clock.now())}


def _move_raw(raw_sources: list[str], target) -> int:
    raw_dir = get_settings().raw_dir
    moved = 0
    for rs in raw_sources:
        src = raw_dir / rs
        if not src.is_dir():
            continue
        moved += sum(1 for p in src.rglob("*") if p.is_file())
        dst = target / "raw" / rs
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
    return moved


def _forget_listing() -> None:
    from orechain.collectors import codal_report as cr
    state = cr.load_state()
    if state.pop("fully_listed", None) is not None:
        cr.save_state(state)


def counts() -> dict[str, int]:
    """Row counts of the kept tables (for tests and the CLI's summary)."""
    from orechain.models import Base
    with session_scope() as s:
        return {t: int(s.scalar(select(func.count()).select_from(Base.metadata.tables[t])) or 0)
                for t in KEPT}
