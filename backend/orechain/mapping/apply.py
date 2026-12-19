"""Apply mapping rules to source rows (``python -m orechain map [--source ime|codal]``).

- ``ime``: re-match every ``ime_trade`` row against the current ``mapping_rule`` rows
  (source='ime'), so rule edits take effect; prints mapped/unmapped counts and the
  top unmapped names.
- ``codal``: delegates to ``orechain.parsers.codal.resolve.remap(session)`` (owned by the
  Codal module), imported lazily.

For the API: ``apply_ime(session) -> dict`` and ``unmapped_ime(session, limit) -> list``.
Neither commits; the caller's session scope does.
"""
from __future__ import annotations

import argparse
import importlib
import sys

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from orechain.mapping.rules import Rule, load_rules, match
from orechain.models import ImeTrade

RIAL = "ریال"


def map_ime_row(rules: list[Rule], goods_name: str | None, category: str | None,
                currency: str | None, producer: str | None = None,
                contract_type: str | None = None, talar: str | None = None
                ) -> tuple[int | None, bool]:
    """(product_id, is_benchmark) for one IME row; non-rial rows are never mapped.

    Non-rial rows (e.g. an export ring quoted in USD) would mix currencies in a rial
    price series, so they stay unmapped and visible in the review list. ``producer``,
    ``contract_type`` and ``talar`` feed the rules' field conditions (see ``rules``).
    """
    if currency is not None and currency.strip() not in ("", RIAL):
        return None, False
    hit = match(rules, name=goods_name, category=category, producer=producer,
                contract_type=contract_type, talar=talar)
    if hit is None:
        return None, False
    return hit[0], bool(hit[1])


def apply_ime(session: Session) -> dict[str, int]:
    """Re-map all IME trades. Returns counts: total, mapped, unmapped, benchmark, changed."""
    rules = load_rules(session, "ime")
    rows = session.execute(select(ImeTrade.id, ImeTrade.goods_name, ImeTrade.category,
                                  ImeTrade.currency, ImeTrade.producer,
                                  ImeTrade.contract_type, ImeTrade.talar,
                                  ImeTrade.product_id, ImeTrade.is_benchmark)).all()
    cache: dict[tuple, tuple[int | None, bool]] = {}
    changes: list[dict] = []
    stats = {"total": len(rows), "mapped": 0, "unmapped": 0, "benchmark": 0, "changed": 0}
    for rid, name, cat, cur, producer, contract, talar, pid, bench in rows:
        key = (name, cat, cur, producer, contract, talar)
        res = cache.get(key)
        if res is None:
            res = cache[key] = map_ime_row(rules, name, cat, cur, producer, contract, talar)
        new_pid, new_bench = res
        if new_pid is None:
            stats["unmapped"] += 1
        else:
            stats["mapped"] += 1
            stats["benchmark"] += int(new_bench)
        if new_pid != pid or bool(new_bench) != bool(bench):
            changes.append({"id": rid, "product_id": new_pid, "is_benchmark": new_bench})
    for i in range(0, len(changes), 5000):
        session.execute(update(ImeTrade), changes[i:i + 5000])
    stats["changed"] = len(changes)
    session.flush()
    return stats


def unmapped_ime(session: Session, limit: int = 50) -> list[dict]:
    """Most frequent unmapped (goods_name, category) pairs, with row count, tons and last date."""
    q = (select(ImeTrade.goods_name, ImeTrade.category, func.count().label("rows"),
                func.coalesce(func.sum(ImeTrade.qty), 0.0).label("qty"),
                func.max(ImeTrade.jdate).label("last_jdate"))
         .where(ImeTrade.product_id.is_(None))
         .group_by(ImeTrade.goods_name, ImeTrade.category)
         .order_by(func.count().desc(), ImeTrade.goods_name)
         .limit(limit))
    return [{"goods_name": n, "category": c, "rows": r, "qty": float(q_ or 0), "last_jdate": d}
            for n, c, r, q_, d in session.execute(q)]


def _per_product(session: Session) -> list[tuple[str, int, int, float]]:
    from orechain.models import Product
    q = (select(Product.code, func.count(ImeTrade.id),
                func.coalesce(func.sum(ImeTrade.qty), 0.0))
         .join(ImeTrade, ImeTrade.product_id == Product.id)
         .group_by(Product.code, Product.sort_order).order_by(Product.sort_order))
    bench = dict(session.execute(
        select(Product.code, func.count(ImeTrade.id))
        .join(ImeTrade, ImeTrade.product_id == Product.id)
        .where(ImeTrade.is_benchmark.is_(True)).group_by(Product.code)).all())
    return [(code, n, bench.get(code, 0), float(qty)) for code, n, qty in session.execute(q)]


def _run_ime() -> int:
    from orechain.core.db import session_scope
    with session_scope() as s:
        stats = apply_ime(s)
        per = _per_product(s)
        top = unmapped_ime(s, 25)
    print(f"ime: {stats['total']} rows, mapped {stats['mapped']} "
          f"(benchmark {stats['benchmark']}), unmapped {stats['unmapped']}, "
          f"changed {stats['changed']}")
    for code, n, b, qty in per:
        print(f"  {code:<12} rows {n:>7}  benchmark {b:>7}  tons {qty:,.0f}")
    if top:
        print("top unmapped (rows, category, name):")
        for t in top:
            print(f"  {t['rows']:>6}  {t['category'] or '-':<12} {t['goods_name']}")
    return 0


def _run_codal() -> int:
    try:
        mod = importlib.import_module("orechain.parsers.codal.resolve")
    except ModuleNotFoundError as exc:
        if exc.name and "orechain.parsers.codal.resolve".startswith(exc.name):
            print("codal: orechain.parsers.codal.resolve is not available yet; "
                  "nothing remapped.", file=sys.stderr)
            return 2
        raise
    remap = getattr(mod, "remap", None)
    if remap is None:
        print("codal: orechain.parsers.codal.resolve has no remap(session); nothing remapped.",
              file=sys.stderr)
        return 2
    from orechain.core.db import session_scope
    with session_scope() as s:
        result = remap(s)
    print(f"codal: {result}")
    return 0


def run(args: argparse.Namespace) -> int:
    source = getattr(args, "source", None)
    rc = 0
    if source in (None, "ime"):
        rc |= _run_ime()
    if source in (None, "codal"):
        rc_codal = _run_codal()
        # With no --source, a missing Codal module is reported but is not a failure of 'ime'.
        if source == "codal":
            rc |= rc_codal
    return rc
