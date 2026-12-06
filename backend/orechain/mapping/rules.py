"""Rule engine: map a source row (name, category, company) to a product.

    rules = load_rules(session, "ime")
    hit = match(rules, name=row.goods_name, category=row.category)
    if hit:
        product_id, is_benchmark, market = hit

A rule matches when every condition it sets holds:
- ``company_id``: equals the row's company (rules without a company apply to all);
- ``category``: exact, or a prefix if it ends with ``*`` (``"1-1-*"``);
- ``pattern``: ``re.search`` on ``normalize_fa(name)``, case-insensitive
  (the pattern itself is normalised too, so ي/ك and digits need not be exact).
Rules are tried by priority, highest first (ties: lowest id first); first match wins.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.core.textnorm import normalize_fa
from orechain.models import MappingRule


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

    @classmethod
    def from_model(cls, r: MappingRule) -> Rule:
        return cls(id=r.id, product_id=r.product_id, category=r.category or None,
                   pattern=compile_pattern(r.pattern), company_id=r.company_id,
                   market=r.market, is_benchmark=bool(r.is_benchmark), priority=r.priority or 0)

    def matches(self, norm_name: str, category: str | None, company_id: int | None) -> bool:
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
        return True


def compile_pattern(pattern: str | None) -> re.Pattern[str] | None:
    if not pattern:
        return None
    return re.compile(normalize_fa(pattern), re.IGNORECASE)


def sort_rules(rules: list[Rule]) -> list[Rule]:
    return sorted(rules, key=lambda r: (-r.priority, r.id if r.id is not None else 0))


def load_rules(session: Session, source: str) -> list[Rule]:
    """All rules for ``source`` ('ime' | 'codal' | 'bazaar'), highest priority first."""
    rows = session.scalars(select(MappingRule).where(MappingRule.source == source)).all()
    return sort_rules([Rule.from_model(r) for r in rows])


def match(rules: list[Rule], *, name: str | None, category: str | None = None,
          company_id: int | None = None) -> tuple[int, bool, str | None] | None:
    """Return ``(product_id, is_benchmark, market)`` of the first matching rule, or None.

    ``rules`` must already be ordered (``load_rules`` / ``sort_rules`` do that).
    """
    norm = normalize_fa(name)
    cat = str(category).strip() if category is not None else None
    for rule in rules:
        if rule.matches(norm, cat, company_id):
            return rule.product_id, rule.is_benchmark, rule.market
    return None
