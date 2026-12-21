"""Bring an existing database's mapping rules in line with ``seeds/mapping_*.yaml``.

``db seed`` only inserts rules that are missing. A rule whose pattern (or field condition)
changed in the YAML is a new rule to it, so it is inserted next to the old one and the old
one keeps matching. This makes the rules of one source equal to the YAML:

- a YAML rule already in the database (same source, category, pattern with its fields,
  company, product, market) keeps its id; ``is_benchmark``, ``priority`` and ``note`` are
  set from the YAML;
- a YAML rule not in the database is inserted;
- a database rule that is not in the YAML is deleted, unless it was added in the app
  (audit log ``mapping_rule.create``): those are kept and listed;
- then the source's rows are mapped again with the new rules (``apply_ime`` for IME);
- for IME, each product's ``benchmark_spec`` label is set from ``products.yaml`` when the
  database still holds an empty label or one shipped before (``previous_specs``); a label
  changed by hand is kept and listed.

The setup scripts run it after ``db init`` and ``db seed``; on a fresh install it changes
nothing. By hand, with the web server and the scheduler stopped::

    python -m orechain.mapping.sync --source ime --dry-run   # show what would change
    python -m orechain.mapping.sync --source ime

It also reports trades that two rules of the same priority match with different results:
the older rule wins those, so after a sync the winner could differ from a fresh install.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.mapping.rules import Rule, sort_rules
from orechain.models import AuditLog, ImeTrade, MappingRule, Product

KEY = ("source", "category", "pattern", "company_id", "product_id", "market")
VALUES = ("is_benchmark", "priority", "note")


@dataclass
class Plan:
    source: str
    insert: list[dict[str, Any]] = field(default_factory=list)
    update: list[tuple[MappingRule, dict[str, Any]]] = field(default_factory=list)
    delete: list[MappingRule] = field(default_factory=list)
    keep_app: list[MappingRule] = field(default_factory=list)
    unchanged: int = 0

    @property
    def changes(self) -> int:
        return len(self.insert) + len(self.update) + len(self.delete)


def app_rule_ids(session: Session) -> set[int]:
    """Ids of rules added in the app (their audit detail starts with the new rule's id)."""
    ids = set()
    for detail in session.scalars(select(AuditLog.detail).where(
            AuditLog.action == "mapping_rule.create")):
        head = (detail or "").split(" ", 1)[0]
        if head.isdigit():
            ids.add(int(head))
    return ids


def _key(obj: MappingRule | dict) -> tuple:
    get = obj.get if isinstance(obj, dict) else lambda k: getattr(obj, k)
    return tuple(get(k) for k in KEY)


def _seeds_dir(seeds_dir: Path | None) -> Path:
    if seeds_dir is None:
        from orechain.core.config import get_settings
        seeds_dir = get_settings().seeds_dir
    return Path(seeds_dir)


def plan(session: Session, source: str, seeds_dir: Path | None = None) -> Plan:
    from orechain.seeding import _Loader
    seeds_dir = _seeds_dir(seeds_dir)
    wanted: dict[tuple, dict[str, Any]] = {}
    for _name, key, values in _Loader(session, Path(seeds_dir), False).mapping_items(source):
        wanted.setdefault(_key(key), values)  # a repeated YAML rule: the first one counts
    have: dict[tuple, list[MappingRule]] = {}
    for r in session.scalars(select(MappingRule).where(MappingRule.source == source)
                             .order_by(MappingRule.id)):
        have.setdefault(_key(r), []).append(r)
    made_in_app = app_rule_ids(session)
    out = Plan(source)
    for key, values in wanted.items():
        rows = have.pop(key, [])
        if not rows:
            out.insert.append(values)
            continue
        first, extra = rows[0], rows[1:]
        diff = {k: values[k] for k in VALUES if getattr(first, k) != values[k]}
        if diff:
            out.update.append((first, diff))
        else:
            out.unchanged += 1
        for r in extra:  # duplicates of a YAML rule
            (out.keep_app if r.id in made_in_app else out.delete).append(r)
    for rows in have.values():
        for r in rows:
            (out.keep_app if r.id in made_in_app else out.delete).append(r)
    return out


def spec_labels(session: Session, seeds_dir: Path | None = None
                ) -> tuple[list[str], list[str]]:
    """Set ``product.benchmark_spec`` from products.yaml where it is unchanged by hand.

    A label is replaced when it is empty or equals one of the item's ``previous_specs``
    (labels shipped before); any other label was edited by hand and is kept. Returns
    (updated, kept) as readable lines.
    """
    from orechain.seeding import _read
    updated, kept = [], []
    for it in _read(_seeds_dir(seeds_dir) / "products.yaml", "products"):
        want = it.get("benchmark_spec")
        p = session.scalar(select(Product).where(Product.code == it["code"]))
        if p is None or not want or p.benchmark_spec == want:
            continue
        if not p.benchmark_spec or p.benchmark_spec in (it.get("previous_specs") or []):
            updated.append(f"{p.code}: {p.benchmark_spec or '-'} -> {want}")
            p.benchmark_spec = want
        else:
            kept.append(f"{p.code}: {p.benchmark_spec} (changed by hand; seeds: {want})")
    session.flush()
    return updated, kept


def settlement_groups(session: Session, seeds_dir: Path | None = None) -> list[str]:
    """Set ``product.ime_settlement`` (headline IME settlement group) from products.yaml.

    The group is fixed in the seeds and has no edit path in the app, so the seeds always win.
    Returns the changes as readable lines.
    """
    from orechain.seeding import _read, settlement_of
    changed = []
    for it in _read(_seeds_dir(seeds_dir) / "products.yaml", "products"):
        want = settlement_of(it)
        p = session.scalar(select(Product).where(Product.code == it["code"]))
        if p is not None and p.ime_settlement != want:
            changed.append(f"{p.code}: {p.ime_settlement or '-'} -> {want}")
            p.ime_settlement = want
    session.flush()
    return changed


def execute(session: Session, p: Plan) -> None:
    for r in p.delete:
        session.delete(r)
    for r, diff in p.update:
        for k, v in diff.items():
            setattr(r, k, v)
    session.flush()
    for values in p.insert:
        session.add(MappingRule(**values))
    session.flush()


def ime_ties(session: Session, limit: int = 10) -> tuple[int, list[str]]:
    """IME trade keys that two rules of the top matching priority map differently."""
    from orechain.core.textnorm import normalize_fa
    rules = sort_rules([Rule.from_model(r) for r in session.scalars(
        select(MappingRule).where(MappingRule.source == "ime"))])
    keys = session.execute(select(ImeTrade.goods_name, ImeTrade.category, ImeTrade.producer,
                                  ImeTrade.contract_type, ImeTrade.talar).distinct()).all()
    n, examples = 0, []
    for name, cat, producer, contract, talar in keys:
        args = (normalize_fa(name), str(cat).strip() if cat is not None else None, None,
                *(normalize_fa(v) if v is not None else None for v in (producer, contract, talar)))
        first = None
        for rule in rules:
            if first is not None and rule.priority != first.priority:
                break
            if not rule.matches(*args):
                continue
            if first is None:
                first = rule
            elif (rule.product_id, rule.is_benchmark, rule.market) != \
                    (first.product_id, first.is_benchmark, first.market):
                n += 1
                if len(examples) < limit:
                    examples.append(f"{cat} {name} | {producer} | {contract}: rules "
                                    f"{first.id} and {rule.id} (priority {rule.priority})")
                break
    return n, examples


def sync(session: Session, source: str = "ime", seeds_dir: Path | None = None,
         dry_run: bool = False) -> dict[str, Any]:
    """Plan, apply and re-map; with ``dry_run`` nothing is written (the caller rolls back)."""
    p = plan(session, source, seeds_dir)
    codes = dict(session.execute(select(Product.id, Product.code)).all())
    report: dict[str, Any] = {
        "source": source, "inserted": len(p.insert), "updated": len(p.update),
        "deleted": len(p.delete), "unchanged": p.unchanged,
        "kept_app_rules": [_describe(r, codes) for r in p.keep_app],
        "insert": [_describe(v, codes) for v in p.insert],
        "update": [f"{_describe(r, codes)}: {d}" for r, d in p.update],
        "delete": [_describe(r, codes) for r in p.delete],
    }
    execute(session, p)
    if source == "ime":
        from orechain.mapping.apply import apply_ime
        report["mapping"] = apply_ime(session)
        report["ties"], report["tie_examples"] = ime_ties(session)
        report["labels_updated"], report["labels_kept"] = spec_labels(session, seeds_dir)
        report["settlement_updated"] = settlement_groups(session, seeds_dir)
    elif source == "codal":
        import importlib
        try:
            mod = importlib.import_module("orechain.parsers.codal.resolve")
            report["mapping"] = mod.remap(session)
        except (ModuleNotFoundError, AttributeError):
            report["mapping"] = "codal remap not available; run `python -m orechain map`"
    if dry_run:
        session.rollback()
    return report


def _describe(r: MappingRule | dict, codes: dict[int, str]) -> str:
    get = r.get if isinstance(r, dict) else lambda k: getattr(r, k)
    rid = "" if isinstance(r, dict) else f"#{r.id} "
    return (f"{rid}{get('category') or '-'} {get('pattern') or ''} -> "
            f"{codes.get(get('product_id'), get('product_id'))}"
            f"{' benchmark' if get('is_benchmark') else ''} p{get('priority')}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m orechain.mapping.sync",
                                 description="Make the database's mapping rules equal the seeds.")
    ap.add_argument("--source", choices=("ime", "codal", "bazaar"), default="ime")
    ap.add_argument("--seeds-dir", type=Path, default=None)
    ap.add_argument("--dry-run", action="store_true", help="show the changes, write nothing")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # Persian names, also when output is redirected
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    from orechain.core.db import session_scope
    with session_scope() as s:
        rep = sync(s, args.source, args.seeds_dir, dry_run=args.dry_run)
    head = "would change" if args.dry_run else "changed"
    print(f"{rep['source']}: {head} rules: {rep['inserted']} inserted, {rep['updated']} updated, "
          f"{rep['deleted']} deleted, {rep['unchanged']} unchanged")
    for what in ("delete", "insert", "update"):
        for line in rep[what]:
            print(f"  {what:<6} {line}")
    for line in rep["kept_app_rules"]:
        print(f"  kept   {line} (added in the app)")
    for line in rep.get("labels_updated", []):
        print(f"  label  {line}")
    for line in rep.get("labels_kept", []):
        print(f"  label  kept {line}")
    for line in rep.get("settlement_updated", []):
        print(f"  settlement headline {line}")
    m = rep.get("mapping")
    if isinstance(m, dict) and "total" in m:
        print(f"  trades: {m['total']} rows, mapped {m['mapped']} (benchmark {m['benchmark']}), "
              f"unmapped {m['unmapped']}, {'would change' if args.dry_run else 'changed'} "
              f"{m['changed']}")
    elif m is not None:
        print(f"  mapping: {m}")
    if rep.get("ties"):
        print(f"  note: {rep['ties']} trade names match two rules of the same priority with "
              f"different results (the older rule wins):", file=sys.stderr)
        for line in rep["tie_examples"]:
            print(f"    {line}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
