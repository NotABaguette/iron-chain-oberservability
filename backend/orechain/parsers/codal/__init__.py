"""Codal monthly-report parsing.

``python -m orechain parse codal [--ticker T] [--reparse]``

For each fetched letter (``pending``, or all with ``--reparse``):
- no ``var datasource`` on the page → ``deferred`` (older format, PDF/Excel only);
- structural signature (``detect.py``) stored in ``format_sig``; if no parser
  accepts it → ``needs_review`` with a note (never a guess);
- otherwise its facts replace the letter's old ``codal_fact`` rows → ``parsed``.
Each letter is committed on its own. Afterwards the affected companies are
resolved into ``company_month`` / ``company_energy_month`` / ``company_input_month``.

Also exported for other workers: ``remap(session)`` and ``unmapped_codal(session, limit)``.
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from orechain.parsers.codal import monthly_v4
from orechain.parsers.codal.detect import analyze, extract_datasource
from orechain.parsers.codal.resolve import remap, resolve_company, unmapped_codal

__all__ = ["run", "parse_letter", "parse_html", "remap", "resolve_company", "unmapped_codal",
           "PARSERS"]

log = logging.getLogger(__name__)

PARSERS = [monthly_v4]


def parse_html(html: str):
    """Return ``(status, signature, facts, note)`` for one report page (no DB access)."""
    ds = extract_datasource(html)
    from orechain.collectors.codal_report import is_error_page
    if ds is None and is_error_page(html):
        return "failed", None, [], "stored page is Codal's error page; fetch the letter again"
    if ds is None:
        return "deferred", None, [], "page has no embedded datasource (older format or PDF/Excel only)"
    layout = analyze(ds)
    sig = layout.signature
    for parser in PARSERS:
        if parser.accepts(sig):
            facts, notes = parser.parse(layout)
            note = f"{parser.NAME}" + (": " + "; ".join(notes[:5]) if notes else "")
            return "parsed", sig, facts, note
    problems = layout.problems
    note = f"unknown structure ({layout.title or 'no title'})"
    if problems:
        note += ": " + "; ".join(problems[:5])
    return "needs_review", sig, [], note


def parse_letter(session: Session, letter) -> str:
    """Parse one letter from its raw document; replaces its facts. Flushes, no commit."""
    from orechain.core.rawstore import load_raw
    from orechain.models import CodalFact, RawDocument
    doc = session.get(RawDocument, letter.raw_document_id) if letter.raw_document_id else None
    if doc is None:
        return letter.parse_status
    session.execute(delete(CodalFact).where(CodalFact.letter_id == letter.tracing_no))
    try:
        html = load_raw(doc).decode("utf-8", errors="replace")
        status, sig, facts, note = parse_html(html)
    except Exception as exc:  # a broken page must not stop the batch
        log.exception("letter %s failed", letter.tracing_no)
        status, sig, facts, note = "failed", None, [], f"{type(exc).__name__}: {exc}"
    if status == "failed" and note.startswith("stored page is Codal's error page"):
        letter.raw_document_id = None  # the next `collect codal` fetches it again
    letter.format_sig = sig
    letter.parse_status = status
    letter.parse_note = (note or "")[:2000] or None
    for f in facts:
        session.add(CodalFact(letter_id=letter.tracing_no, **f))
    session.flush()
    return status


def run(args: argparse.Namespace) -> int:
    from orechain.core.db import session_scope
    from orechain.models import CodalLetter, CollectorRun, Company
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ticker = getattr(args, "ticker", None)
    reparse = bool(getattr(args, "reparse", False))
    with session_scope() as s:
        cq = select(Company).order_by(Company.id)
        if ticker:
            cq = cq.where(Company.ticker == ticker)
        companies = s.scalars(cq).all()
        if not companies:
            print(f"no company found for ticker {ticker!r}", file=sys.stderr)
            return 1
        run_row = CollectorRun(collector="codal_parse", window=ticker or "all", status="running",
                               rows=0, started_at=datetime.now(UTC))
        s.add(run_row)
        s.commit()
        counts: dict[str, int] = {}
        for company in companies:
            q = select(CodalLetter).where(CodalLetter.company_id == company.id,
                                          CodalLetter.raw_document_id.is_not(None))
            if not reparse:
                q = q.where(CodalLetter.parse_status == "pending")
            letters = s.scalars(q.order_by(CodalLetter.tracing_no)).all()
            for letter in letters:
                status = parse_letter(s, letter)
                s.commit()
                counts[status] = counts.get(status, 0) + 1
            stats = resolve_company(s, company)
            s.commit()
            print(f"{company.ticker}: parsed {len(letters)} letters; resolved "
                  f"{stats.get('months', 0)} months, {stats.get('company_month', 0)} sales rows")
        mapping = remap(s)
        run_row.status = "ok"
        run_row.rows = sum(counts.values())
        run_row.error = None
        run_row.finished_at = datetime.now(UTC)
        s.commit()
        print("letters: " + (", ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "none"))
        print("mapping: " + str(mapping))
    return 0
