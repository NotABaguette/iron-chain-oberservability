"""Prices, reference billet, ratios and the cross matrix on a synthetic database."""
from __future__ import annotations

import pytest
from test_metrics_fixtures import (FKHZ_DOM_AMT, FKHZ_DOM_QTY, FKHZ_EXP_AMT, FKHZ_EXP_QTY,
                                   build_world, pid)

from orechain.metrics import invalidate_cache
from orechain.metrics import prices, ratios
from orechain.metrics.common import vat_rate
from orechain.models import PriceObs
from orechain.core.jalali import to_gregorian


@pytest.fixture
def world(seeded_session):
    invalidate_cache()
    build_world(seeded_session)
    yield seeded_session
    invalidate_cache()


def test_ime_weighted_monthly_price_ignores_bad_rows(world):
    p = prices.monthly_prices(world, "ime")
    assert p["billet"]["1405/08"] == pytest.approx(875_000_000)
    assert prices.monthly_volumes(world, "ime")["billet"]["1405/08"] == 4000
    assert p["billet"]["1405/07"] == pytest.approx(700_000_000)


def test_price_series_month_and_day_usd(world):
    r = prices.price_series(world, ("billet", "rebar"), "ime", "usd", "month", None, None)
    assert r["x"] == ["1405/07", "1405/08"] and r["grain"] == "month"
    b = r["series"][0]
    assert b["key"] == "billet" and len(b["data"]) == len(r["x"]) == len(b["volume"])
    assert b["data"][1] == pytest.approx(875_000_000 / 2_100_000, abs=0.01)
    d = prices.price_series(world, ("billet",), "ime", "rial", "day", "1405/08", None)
    assert d["x"] == ["1405/08/10", "1405/08/12"]
    assert d["series"][0]["data"] == [800_000_000, 900_000_000]
    # day grain in USD uses that day's rate, carried forward from 1405/08/05 (2.0M)
    du = prices.price_series(world, ("billet",), "ime", "usd", "day", "1405/08", None)
    assert du["series"][0]["data"][0] == pytest.approx(400.0)


def test_codal_price_is_amount_over_quantity(world):
    p = prices.monthly_prices(world, "codal")["billet"]["1405/08"]
    expected = (FKHZ_DOM_AMT + 400_000) * 1e6 / (FKHZ_DOM_QTY + 500)
    assert p == pytest.approx(expected)
    assert "dri" not in prices.monthly_prices(world, "codal")  # zero sales -> no price


def test_reference_billet_variants(world):
    dom = prices.ref_billet(world, "codal_domestic")["1405/08"]
    exp = prices.ref_billet(world, "codal_export")["1405/08"]
    blend = prices.ref_billet(world, "codal_blend")["1405/08"]
    assert round(dom) == 821_402_507
    assert round(exp) == 753_318_460
    assert blend == pytest.approx((FKHZ_DOM_AMT + FKHZ_EXP_AMT) * 1e6
                                  / (FKHZ_DOM_QTY + FKHZ_EXP_QTY))
    assert prices.ref_billet(world, "ime_billet")["1405/08"] == pytest.approx(875_000_000)
    rows = prices.khuzestan_billet(world)
    aban = [r for r in rows if r["ym"] == "1405/08"][0]
    assert aban["prod_qty"] == 176_818 and aban["letter_id"] == 1643680


def test_ratios_ref_and_bands(world):
    r = ratios.ratios_ref(world, "ime", "ime_billet", ("rebar", "pellet"), None, None)
    assert r["x"] == ["1405/07", "1405/08"]
    reb = r["series"][0]
    assert reb["data"][1] == pytest.approx(1_000 / 875, rel=1e-5)
    assert len(reb["data"]) == len(r["x"])
    assert any(b["product"] == "pellet" and b["ref_product"] == "billet" and b["max_pct"] == 23.5
               for b in r["bands"])
    assert all(b["product"] in ("rebar", "pellet") for b in r["bands"])


def test_ratio_pair_mixed_sources(world):
    r = ratios.ratio_pair(world, "billet", "billet", "ime", "codal", None, None)
    assert r["x"] == ["1405/07", "1405/08"]
    codal = (FKHZ_DOM_AMT + 400_000) * 1e6 / (FKHZ_DOM_QTY + 500)
    assert r["series"][0]["data"][1] ==pytest.approx(875_000_000 / codal, rel=1e-5)


def test_matrix(world):
    m = ratios.ratio_matrix(world, "1405/08", "ime")
    codes = [p["code"] for p in m["products"]]
    n = len(codes)
    assert len(m["matrix"]) == n and all(len(row) == n for row in m["matrix"])
    i, j = codes.index("rebar"), codes.index("billet")
    assert m["matrix"][i][j] == pytest.approx(1000 / 875, rel=1e-5)
    assert m["matrix"][j][j] == 1
    k = codes.index("scrap")
    assert m["matrix"][k][j] is None and m["matrix"][j][k] is None


def test_bazaar_vat_and_usd_conversion(world):
    jd = "1405/08/06"
    g = to_gregorian(jd)
    world.add(PriceObs(product_id=pid(world, "rebar"), source="bazaar", basis="inc_vat",
                       location="تهران", gdate=g, jyear=1405, jmonth=8, price=1_100_000_000,
                       currency="IRR"))
    world.add(PriceObs(product_id=pid(world, "rebar"), source="global", basis="ex_vat",
                       location="", gdate=g, jyear=1405, jmonth=8, price=500, currency="USD"))
    world.commit()
    invalidate_cache()
    assert vat_rate(1402) == 0.09 and vat_rate(1405) == 0.10
    baz = prices.monthly_prices(world, "bazaar")["rebar"]["1405/08"]
    assert baz == pytest.approx(1_000_000_000)
    glob_rial = prices.monthly_prices(world, "global")["rebar"]["1405/08"]
    assert glob_rial == pytest.approx(500 * 2_000_000)  # day rate carried from 1405/08/05
    usd = prices.price_series(world, ("rebar",), "global", "usd", "month", None, None)
    assert usd["series"][0]["data"][-1] == pytest.approx(500)
