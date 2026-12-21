"""Fill ``ime_trade.settlement`` («نوع تسویه») on stored rows from the raw store, without network.

Rows saved before the column existed have it NULL. Every API answer the collector stored is
re-read (``collectors.ime`` parse path: ``decode_response`` / ``assign_report_keys`` /
``convert_row``), and every own-file import is re-read through the importer's own parser; a
row's IME text is written only where the column is still NULL. Running it again changes nothing.

Rows that stay NULL are counted by reason: ``no_raw`` (no stored answer holds the row, e.g. the
raw file is gone) and ``empty_at_ime`` (IME left the field empty; most trades before 1398).

    python -m orechain.collectors.ime_settlement [--dry-run]
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from orechain.collectors import ime
from orechain.core.rawstore import load_raw
from orechain.models import DataImport, ImeTrade, Product, RawDocument


def _api_index(session: Session, stats: Counter) -> tuple[dict, dict]:
    """report_pk -> [(jdate, symbol, settlement)] in fetch order, and the collision re-keys."""
    by_key: dict[int, list[tuple]] = {}
    rekey: dict[int, tuple] = {}
    docs = session.scalars(select(RawDocument).where(RawDocument.source == "ime")
                           .order_by(RawDocument.fetched_at, RawDocument.id))
    for doc in docs:
        try:
            rows = ime.decode_response(load_raw(doc))
        except (OSError, ValueError) as exc:
            stats["docs_unreadable"] += 1
            print(f"  raw document {doc.id} ({doc.natural_key}) unreadable: "
                  f"{type(exc).__name__}", file=sys.stderr)
            continue
        stats["docs"] += 1
        for raw, key in zip(rows, ime.assign_report_keys(rows)):
            v = ime.convert_row(raw)
            if v is None:
                continue
            stats["raw_rows"] += 1
            entry = (v["jdate"], v["symbol"], v["settlement"])
            by_key.setdefault(key, []).append(entry)
            if key > 0:  # upsert_trades re-keys a reused IME PK this way
                rekey[ime.synthetic_key(raw, -1)] = entry
    return by_key, rekey


def _file_index(session: Session, stats: Counter) -> dict[tuple[int, str], str | None]:
    """(import_id, row_ref) -> settlement for every stored own-file IME import."""
    from orechain.dataadmin import imports
    out: dict[tuple[int, str], str | None] = {}
    aliases, required, need, any_of, _ = imports.SPEC["ime"]
    for imp, doc in session.execute(
            select(DataImport, RawDocument).join(RawDocument,
                                                 RawDocument.id == DataImport.raw_document_id)
            .where(DataImport.source == "ime")):
        try:
            parsed = imports._parse("ime", imports._book(load_raw(doc), imp.file_name),
                                    aliases, required, need, any_of)
        except Exception as exc:  # noqa: BLE001 - one bad stored file must not stop the rest
            stats["files_unreadable"] += 1
            print(f"  import {imp.id} ({imp.file_name}) unreadable: {exc}", file=sys.stderr)
            continue
        stats["files"] += 1
        for _row, ref, cells in parsed.rows:
            text = cells.get("Tasvieh")
            out[(imp.id, ref)] = ime._text(text, 32) if isinstance(text, str) else None
    return out


def backfill(session: Session, dry_run: bool = False) -> dict:
    """Fill NULL settlements; returns counts (see module docstring)."""
    stats: Counter = Counter()
    by_key, rekey = _api_index(session, stats)
    files = _file_index(session, stats)
    fills: list[dict] = []
    left: Counter = Counter()
    bench_left: Counter = Counter()
    code = dict(session.execute(select(Product.id, Product.code)).all())
    q = select(ImeTrade.id, ImeTrade.report_pk, ImeTrade.jdate, ImeTrade.symbol,
               ImeTrade.settlement, ImeTrade.import_id, ImeTrade.row_ref, ImeTrade.product_id,
               ImeTrade.is_benchmark, ImeTrade.jyear)
    for tid, pk, jd, sym, cur, imp, ref, pid, bench, jy in session.execute(q):
        stats["rows"] += 1
        if cur is not None:
            stats["already_labelled"] += 1
            continue
        found, text = False, None
        if imp is not None:
            if (imp, ref) in files:
                found, text = True, files[(imp, ref)]
        else:
            for e in reversed(by_key.get(pk, ())):
                if e[0] == jd and e[1] == sym:
                    found, text = True, e[2]
                    break
            else:
                e = rekey.get(pk)
                if e is not None and e[0] == jd and e[1] == sym:
                    found, text = True, e[2]
        if text:
            fills.append({"id": tid, "settlement": text})
            continue
        reason = "empty_at_ime" if found else "no_raw"
        left[reason] += 1
        if bench and pid is not None:
            bench_left[(code.get(pid), reason, "since_1400" if jy >= 1400 else "before_1400")] += 1
    if fills and not dry_run:
        for i in range(0, len(fills), 5000):
            session.execute(update(ImeTrade), fills[i:i + 5000])
        session.flush()
    stats["filled"] = len(fills)
    keys = ("rows", "already_labelled", "filled", "docs", "raw_rows", "files", "docs_unreadable",
            "files_unreadable")
    return {**{k: stats[k] for k in keys}, "left_no_raw": left["no_raw"],
            "left_empty_at_ime": left["empty_at_ime"],
            "benchmark_left": {f"{p}:{r}:{w}": n for (p, r, w), n in sorted(
                bench_left.items(), key=lambda kv: tuple(str(x) for x in kv[0]))}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m orechain.collectors.ime_settlement",
                                 description="Fill IME settlement («نوع تسویه») on stored rows "
                                             "from the raw store (no network).")
    ap.add_argument("--dry-run", action="store_true", help="count only, write nothing")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    from orechain.core.db import session_scope
    from orechain.metrics.common import invalidate_cache
    with session_scope() as s:
        rep = backfill(s, dry_run=args.dry_run)
        if args.dry_run:
            s.rollback()
    invalidate_cache()
    head = "would fill" if args.dry_run else "filled"
    print(f"ime settlement: {head} {rep['filled']} rows; {rep['already_labelled']} already "
          f"labelled; {rep['rows']} rows in all; read {rep['docs']} API answers "
          f"({rep['raw_rows']} rows) and {rep['files']} imported files")
    print(f"  left empty: {rep['left_empty_at_ime']} empty at IME, {rep['left_no_raw']} with no "
          f"stored raw row")
    for k in ("docs_unreadable", "files_unreadable"):
        if rep.get(k):
            print(f"  {k}: {rep[k]}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
