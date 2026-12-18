"""Rule engine: map a source row (name, category, company, ...) to a product.

    rules = load_rules(session, "ime")
    hit = match(rules, name=row.goods_name, category=row.category, producer=row.producer,
                contract_type=row.contract_type, talar=row.talar)
    if hit:
        product_id, is_benchmark, market = hit

A rule matches when every condition it sets holds:
- ``company_id``: equals the row's company (rules without a company apply to all);
- ``category``: exact, or a prefix if it ends with ``*`` (``"1-1-*"``);
- ``pattern``: ``re.search`` on ``normalize_fa(name)``, case-insensitive
  (the pattern itself is normalised too, so ي/ك and digits need not be exact);
- field conditions written after the name pattern (IME rows only):
  ``;producer=<regex>``, ``;contract=<regex>``, ``;talar=<regex>``, each ``re.search``
  on the normalised producer, contract type («نقدی», «سلف (مچینگ)», ...) or hall. A row
  without that field never matches a rule that sets it.
Rules are tried by priority, highest first (ties: lowest id first); first match wins.

The stored ``pattern`` is therefore ``<name regex>[;producer=..][;contract=..][;talar=..]``
(the name regex may be empty). ``compose_pattern`` builds it (seeds write the fields as
separate YAML keys), ``split_pattern`` reads it back. The conditions live in the pattern
text so that rules need no extra columns.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.core.textnorm import normalize_fa
from orechain.models import MappingRule

FIELDS = ("producer", "contract", "talar")
_FIELD_RE = re.compile(r";(producer|contract|talar)=")


def split_pattern(pattern: str | None) -> tuple[str | None, dict[str, str]]:
    """``"name;contract=^نقدی"`` -> ``("name", {"contract": "^نقدی"})``.

    Raises ``ValueError`` when a field is given twice.
    """
    if not pattern:
        return None, {}
    parts = _FIELD_RE.split(pattern)
    name = parts[0] or None
    fields: dict[str, str] = {}
    for key, value in zip(parts[1::2], parts[2::2]):
        if key in fields:
            raise ValueError(f"field {key!r} given twice in pattern {pattern!r}")
        if value:
            fields[key] = value
    return name, fields


def compose_pattern(name: str | None = None, producer: str | None = None,
                    contract: str | None = None, talar: str | None = None) -> str | None:
    """Inverse of ``split_pattern``: the text stored in ``mapping_rule.pattern``."""
    out = name or ""
    for key, value in (("producer", producer), ("contract", contract), ("talar", talar)):
        if value:
            out += f";{key}={value}"
    return out or None


@dataclass(frozen=True)
class Rule:
    id: int | None
    product_id: int
    category: str | None = None
    pattern: re.Pattern[str] | None = None
    company_id: int | None = None
    market: str | None = None
    is_benchmark: bool = False
    priority: int = 0
    producer: re.Pattern[str] | None = None
    contract: re.Pattern[str] | None = None
    talar: re.Pattern[str] | None = None

    @classmethod
    def from_model(cls, r: MappingRule) -> Rule:
        name, fields = split_pattern(r.pattern)
        return cls(id=r.id, product_id=r.product_id, category=r.category or None,
                   pattern=compile_pattern(name), company_id=r.company_id,
                   market=r.market, is_benchmark=bool(r.is_benchmark), priority=r.priority or 0,
                   **{k: compile_pattern(fields.get(k)) for k in FIELDS})

    def matches(self, norm_name: str, category: str | None, company_id: int | None,
                producer: str | None = None, contract: str | None = None,
                talar: str | None = None) -> bool:
        """``norm_name``, ``producer``, ``contract`` and ``talar`` are already normalised."""
        if self.company_id is not None and self.company_id != company_id:
            return False
        if self.category is not None:
            if category is None:
                return False
            if self.category.endswith("*"):
                if not category.startswith(self.category[:-1]):
                    return False
            elif category != self.category:
                return False
        if self.pattern is not None and not self.pattern.search(norm_name):
            return False
        for rx, value in ((self.producer, producer), (self.contract, contract),
                          (self.talar, talar)):
            if rx is not None and (not value or not rx.search(value)):
                return False
        return True


def compile_pattern(pattern: str | None) -> re.Pattern[str] | None:
    if not pattern:
        return None
    return re.compile(normalize_fa(pattern), re.IGNORECASE)


def validate_pattern(pattern: str | None) -> None:
    """Raise ``re.error`` / ``ValueError`` if a stored pattern (with fields) is invalid."""
    name, fields = split_pattern(pattern)
    compile_pattern(name)
    for value in fields.values():
        compile_pattern(value)


def sort_rules(rules: list[Rule]) -> list[Rule]:
    return sorted(rules, key=lambda r: (-r.priority, r.id if r.id is not None else 0))


def load_rules(session: Session, source: str) -> list[Rule]:
    """All rules for ``source`` ('ime' | 'codal' | 'bazaar'), highest priority first."""
    rows = session.scalars(select(MappingRule).where(MappingRule.source == source)).all()
    return sort_rules([Rule.from_model(r) for r in rows])


def _norm(value: str | None) -> str | None:
    return normalize_fa(value) if value is not None else None


def match(rules: list[Rule], *, name: str | None, category: str | None = None,
          company_id: int | None = None, producer: str | None = None,
          contract_type: str | None = None, talar: str | None = None
          ) -> tuple[int, bool, str | None] | None:
    """Return ``(product_id, is_benchmark, market)`` of the first matching rule, or None.

    ``rules`` must already be ordered (``load_rules`` / ``sort_rules`` do that).
    """
    norm = normalize_fa(name)
    cat = str(category).strip() if category is not None else None
    prod, contract, hall = _norm(producer), _norm(contract_type), _norm(talar)
    for rule in rules:
        if rule.matches(norm, cat, company_id, prod, contract, hall):
            return rule.product_id, rule.is_benchmark, rule.market
    return None
