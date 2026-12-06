"""Price ratios: product ÷ reference billet, any pair, and the cross matrix for a month.

Ratios are plain fractions (0.22 = 22%); official band values stay in percent.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from orechain.metrics.common import cached, div, grid_for, num, official_ratios, product_maps
from orechain.metrics.prices import REF_NAMES, SOURCE_NAMES, monthly_prices, ref_billet


def _r(v: float | None) -> float | None:
    return num(v, 6)


@cached
def ratios_ref(session: Session, source: str, ref: str, products: tuple[str, ...],
               frm: str | None, to: str | None) -> dict:
    _, by_code = product_maps(session)
    codes = list(products) or list(by_code)
    prices = monthly_prices(session, source)
    refv = ref_billet(session, ref)
    months = [m for c in codes for m in prices.get(c, {}) if m in refv]
    x = grid_for(months, frm, to)
    series = [{"key": c, "name_fa": by_code[c]["name_fa"],
               "data": [_r(div(prices.get(c, {}).get(m), refv.get(m))) for m in x]}
              for c in codes]
    bands = [{k: b[k] for k in ("product", "ref_product", "min_pct", "max_pct", "from", "to",
                                "note")}
             for b in official_ratios(session) if b["product"] in codes]
    return {"x": x, "ref": {"code": ref, "name_fa": REF_NAMES[ref]}, "series": series,
            "bands": bands}


@cached
def ratio_matrix(session: Session, month: str, source: str) -> dict:
    _, by_code = product_maps(session)
    prices = monthly_prices(session, source)
    codes = list(by_code)
    vals = [prices.get(c, {}).get(month) for c in codes]
    matrix = [[_r(div(a, b)) for b in vals] for a in vals]
    return {"ym": month, "products": [{"code": c, "name_fa": by_code[c]["name_fa"]}
                                      for c in codes], "matrix": matrix}


@cached
def ratio_pair(session: Session, a: str, b: str, source_a: str, source_b: str,
               frm: str | None, to: str | None) -> dict:
    _, by_code = product_maps(session)
    pa = monthly_prices(session, source_a).get(a, {})
    pb = monthly_prices(session, source_b).get(b, {})
    x = grid_for([m for m in pa if m in pb], frm, to)
    name = (f"{by_code[a]['name_fa']} ({SOURCE_NAMES[source_a]}) ÷ "
            f"{by_code[b]['name_fa']} ({SOURCE_NAMES[source_b]})")
    return {"x": x, "series": [{"key": "ratio", "name_fa": name,
                                "data": [_r(div(pa.get(m), pb.get(m))) for m in x]}]}
