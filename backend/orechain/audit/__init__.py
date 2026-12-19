"""Data audit: ``python -m orechain audit [--source ime|codal|fx] [--refetch N]``.

Checks every number against what its source itself publishes (see ``audit.ime``,
``audit.codal``, ``audit.fx`` for each check and its thresholds) and writes the result to
``<data dir>/audit/latest.json`` plus a dated copy ``audit/YYYY-MM-DD.json`` (Tehran date;
the newest ``KEEP_DATED`` (30) dated copies are kept). That JSON is what
``GET /api/quality`` returns under ``audit``. Nothing in the database is changed and no
re-fetched response is stored.

``--refetch N`` (default 5) re-fetches up to N recent IME windows and the last 30 days of
the TGJU dollar, one request each, at least 1 s apart, with the collectors' honest
User-Agent; the first refusal, error status or captcha stops that check (``skipped`` with
the reason) and nothing is retried. ``--refetch 0`` sends no request at all. With
``--source`` only that source is audited; the other sources' checks are carried over
from the previous ``latest.json`` (each check keeps its own ``run_at``).

Exit code 0 even when checks warn or fail; 1 when a check itself crashed (its entry then
has status ``fail`` and an ``error``), 2 on bad arguments.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import traceback
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from orechain.audit import codal as a_codal
from orechain.audit import fx as a_fx
from orechain.audit import ime as a_ime
from orechain.audit.base import SOURCES, iso_z, result
from orechain.core import clock

KEEP_DATED = 30
DEFAULT_REFETCH = 5
_DATED_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")

CHECK_ORDER = {
    "ime": ("reparse", "refetch", "outliers", "unmapped", "thin"),
    "codal": ("rate", "identity", "amendments", "letters"),
    "fx": ("fx_refetch", "fx_columns", "fx_gap"),
}


def audit_dir(data_dir: Path | None = None) -> Path:
    if data_dir is None:
        from orechain.core.config import get_settings
        data_dir = get_settings().data_dir
    return Path(data_dir) / "audit"


def load_latest(data_dir: Path | None = None) -> dict | None:
    """The latest audit result, or None if the audit never ran (or the file is unreadable)."""
    p = audit_dir(data_dir) / "latest.json"
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _write(path: Path, text: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_report(report: dict, data_dir: Path | None = None, day: date | None = None) -> Path:
    """Write ``latest.json`` and the dated copy; prune old dated copies. Returns latest's path."""
    d = audit_dir(data_dir)
    d.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, ensure_ascii=False, indent=1, allow_nan=False, default=str)
    day = day or _tehran_today()
    _write(d / f"{day.isoformat()}.json", text)
    latest = d / "latest.json"
    _write(latest, text)
    dated = sorted(p for p in d.iterdir() if _DATED_RE.match(p.name))
    for old in dated[:-KEEP_DATED]:
        try:
            old.unlink()
        except OSError:
            pass
    return latest


def _tehran_today(now: datetime | None = None) -> date:
    return clock.tehran_date(now or clock.now())


def _checks(source: str, session: Session, refetch: int, today: date, transport
            ) -> list[tuple[str, Callable[[], dict]]]:
    if source == "ime":
        return [("reparse", lambda: a_ime.check_reparse(session)),
                ("refetch", lambda: a_ime.check_refetch(session, refetch, transport)),
                ("outliers", lambda: a_ime.check_outliers(session, today)),
                ("unmapped", lambda: a_ime.check_unmapped(session, today)),
                ("thin", lambda: a_ime.check_thin(session, today))]
    if source == "codal":
        return [("rate", lambda: a_codal.check_rate(session)),
                ("identity", lambda: a_codal.check_identity(session)),
                ("amendments", lambda: a_codal.check_amendments(session)),
                ("letters", lambda: a_codal.check_letters(session))]
    return [("fx_refetch", lambda: a_fx.check_refetch(session, refetch > 0, today, transport)),
            ("fx_columns", lambda: a_fx.check_columns(session)),
            ("fx_gap", lambda: a_fx.check_gap(session))]


def run_audit(session: Session, sources: tuple[str, ...] = SOURCES, refetch: int = DEFAULT_REFETCH,
              now: datetime | None = None, transport=None, previous: dict | None = None) -> dict:
    """Run the checks of ``sources``; never writes to the database.

    ``previous`` (an earlier report) supplies the checks of the sources not audited now.
    ``transport`` is an ``httpx`` transport for tests.
    """
    now = now or clock.now()  # the app clock, so ORECHAIN_NOW applies
    today = _tehran_today(now)
    run_at = iso_z(now)
    checks: list[dict] = []
    for source in SOURCES:
        if source not in sources:
            if previous:
                checks.extend(c for c in previous.get("checks") or []
                              if c.get("source") == source)
            continue
        for code, fn in _checks(source, session, refetch, today, transport):
            try:
                c = fn()
            except Exception as exc:  # a broken check must not hide the others
                session.rollback()
                c = result(source, code, "fail",
                           f"این بررسی با خطای داخلی متوقف شد: {type(exc).__name__}: {exc}"[:500],
                           error=traceback.format_exc(limit=5)[-2000:])
            c["run_at"] = run_at
            checks.append(c)
    session.rollback()  # read-only: never leave anything behind
    return {"run_at": run_at, "refetch": refetch, "sources": list(sources), "checks": checks}


def summary_lines(report: dict) -> list[str]:
    lines = [f"audit {report['run_at']} refetch={report['refetch']} "
             f"sources={','.join(report['sources'])}"]
    for c in report["checks"]:
        mark = "" if c["source"] in report["sources"] else " (carried over)"
        lines.append(f"  {c['source']:5} {c['check']:11} {c['status']:7} {c['message_fa']}{mark}")
    st = Counter(c["status"] for c in report["checks"])
    lines.append("  " + ", ".join(f"{k} {st[k]}" for k in ("ok", "warn", "fail", "skipped")))
    return lines


def run(args: argparse.Namespace) -> int:
    from orechain.core.db import get_sessionmaker
    refetch = getattr(args, "refetch", None)
    refetch = DEFAULT_REFETCH if refetch is None else int(refetch)
    if refetch < 0:
        print("--refetch must be 0 or more", file=sys.stderr)
        return 2
    source = getattr(args, "source", None)
    sources = (source,) if source else SOURCES
    previous = load_latest() if source else None
    session = get_sessionmaker()()
    try:
        report = run_audit(session, sources, refetch, previous=previous)
    finally:
        session.rollback()
        session.close()
    path = write_report(report)
    for line in summary_lines(report):
        print(line)
    print(f"written: {path}")
    crashed = [c for c in report["checks"] if c.get("error") and c["source"] in sources]
    return 1 if crashed else 0


__all__ = ["run", "run_audit", "write_report", "load_latest", "audit_dir", "summary_lines",
           "CHECK_ORDER", "KEEP_DATED", "DEFAULT_REFETCH"]
