"""Fallback prices for chain links (docs/api-contract.md, "Fallback prices for chain links").

On top of ``build_world`` (IME 1405/07–08: billet 700M/875M, dri 500M in 1405/08 only,
slab 950M, hrc 1.2B, rebar 800M/1B; no scrap and no pipe anywhere).
"""
from __future__ import annotations

import pytest
from test_api_auth import app_db, login  # noqa: F401
from test_metrics_fixtures import TODAY, add_cm, add_trade, build_world, pid

from orechain.core.jalali import to_gregorian
from orechain.metrics import invalidate_cache, margins, overview
from orechain.metrics.prices import monthly_prices
from orechain.models import PriceObs

GAS_T, ELEC_T = 131_870, 9_982  # seeded tariffs in force in 1405/08
E_STEEL = 10 * GAS_T + 650 * ELEC_T  # dri_to_billet / dri_to_slab norm energy
E_PIPE = 40 * ELEC_T


@pytest.fixture
def world(seeded_session):
    invalidate_cache()
    build_world(seeded_session)
    yield seeded_session
    invalidate_cache()


def obs(s, code, source, jday, price, currency="IRR", basis="ex_vat"):
    s.add(PriceObs(product_id=pid(s, code), source=source, basis=basis, location="",
                   gdate=to_gregorian(jday), jyear=int(jday[:4]), jmonth=int(jday[5:7]),
                   price=price, currency=currency))


def commit(s):
    s.commit()
    invalidate_cache()


def link(resp, code):
    return next(lk for lk in resp["links"] if lk["code"] == code)


def at(resp, code, key, month):
    return link(resp, code)[key][resp["x"].index(month)]


def test_absent_product_taken_from_bazaar_and_reported(world):
    obs(world, "scrap", "bazaar", "1405/08/06", 400_000_000)
    commit(world)
    r = margins.margins(world, "norm", "rial", "ime", None, None)
    assert r["x"] == ["1405/07", "1405/08"]
    spread = 875e6 - (1.02 * 500e6 + 0.15 * 400e6)  # 305M
    assert at(r, "dri_to_billet", "spread", "1405/08") == pytest.approx(spread, abs=1)
    assert at(r, "dri_to_billet", "margin_pct", "1405/08") == pytest.approx(
        (spread - E_STEEL) / 875e6 * 100, abs=0.01)
    assert at(r, "dri_to_slab", "spread", "1405/08") == pytest.approx(
        950e6 - (1.02 * 500e6 + 0.15 * 400e6), abs=1)
    assert link(r, "dri_to_billet")["spread"][0] is None  # no dri in 1405/07
    assert link(r, "dri_to_billet")["fallback"] == [
        {"product": "scrap", "source": "bazaar", "months": 1}]
    assert link(r, "billet_to_rebar")["fallback"] == []

    o = overview.overview(world, "ime", "codal_domestic", "norm", "rial", TODAY)
    lk = link(o, "dri_to_billet")
    assert lk["ym"] == "1405/08" and lk["spread"] == pytest.approx(spread, abs=1)
    assert lk["fallback"] == [{"product": "scrap", "source": "bazaar"}]
    assert lk["missing"] == []
    # the node itself is never substituted
    nodes = {n["product"]: n for n in o["nodes"]}
    assert nodes["scrap"]["price"] is None


def test_margin_pct_uses_fallback_output_price(world):
    obs(world, "pipe", "bazaar", "1405/08/06", 1_650_000_000, basis="inc_vat")  # 1.5B ex-VAT
    commit(world)
    r = margins.margins(world, "norm", "rial", "ime", None, None)
    spread = 1.5e9 - 1.03 * 1.2e9  # 264M
    assert at(r, "hrc_to_pipe", "spread", "1405/08") == pytest.approx(spread, abs=1)
    assert at(r, "hrc_to_pipe", "margin_pct", "1405/08") == pytest.approx(
        (spread - E_PIPE) / 1.5e9 * 100, abs=0.01)
    assert link(r, "hrc_to_pipe")["fallback"] == [
        {"product": "pipe", "source": "bazaar", "months": 1}]
    o = overview.overview(world, "ime", "codal_domestic", "norm", "rial", TODAY)
    lk = link(o, "hrc_to_pipe")
    assert lk["margin_pct"] == pytest.approx((spread - E_PIPE) / 1.5e9 * 100, abs=0.01)
    assert lk["fallback"] == [{"product": "pipe", "source": "bazaar"}]


def test_covered_product_gap_is_not_patched(world):
    # IME has rebar in 1405/07-08 but not 1405/09; bazaar has rebar in 1405/09.
    add_trade(world, "billet", "1405/09/02", 1_000_000_000, 100)
    add_trade(world, "dri", "1405/09/02", 600_000_000, 100)
    obs(world, "rebar", "bazaar", "1405/09/03", 1_300_000_000)
    obs(world, "scrap", "bazaar", "1405/09/03", 400_000_000)
    commit(world)
    r = margins.margins(world, "norm", "rial", "ime", None, None)
    assert r["x"][-1] == "1405/09"
    assert at(r, "billet_to_rebar", "spread", "1405/09") is None
    assert link(r, "billet_to_rebar")["fallback"] == []
    # scrap (never in IME) is still taken from bazaar in the same month
    assert at(r, "dri_to_billet", "spread", "1405/09") == pytest.approx(
        1e9 - (1.02 * 600e6 + 0.15 * 400e6), abs=1)


def test_window_is_twelve_months_ending_at_the_month(world):
    # IME scrap in 1404/09: covers 1404/09..1405/08, so 1405/08 keeps its gap; 1405/09 does not.
    add_trade(world, "scrap", "1404/09/10", 100_000_000, 10)
    add_trade(world, "billet", "1405/09/02", 1_000_000_000, 100)
    add_trade(world, "dri", "1405/09/02", 600_000_000, 100)
    obs(world, "scrap", "bazaar", "1405/08/06", 400_000_000)
    obs(world, "scrap", "bazaar", "1405/09/03", 400_000_000)
    commit(world)
    r = margins.margins(world, "norm", "rial", "ime", "1405/07", "1405/09")
    assert at(r, "dri_to_billet", "spread", "1405/08") is None
    assert at(r, "dri_to_billet", "spread", "1405/09") is not None
    assert link(r, "dri_to_billet")["fallback"] == [
        {"product": "scrap", "source": "bazaar", "months": 1}]


CODAL_SCRAP, BAZAAR_SCRAP, GLOBAL_SCRAP = 300e6, 400e6, 100 * 2_000_000  # global: 100 USD


@pytest.mark.parametrize("present,expected", [
    (("codal", "bazaar", "global"), "codal"),
    (("bazaar", "global"), "bazaar"),
    (("global",), "global"),
])
def test_source_order(world, present, expected):
    if "codal" in present:
        add_cm(world, "فولاد", "scrap", "قراضه", "domestic", "1405/08", qty=100, amount=30_000)
    if "bazaar" in present:
        obs(world, "scrap", "bazaar", "1405/08/06", BAZAAR_SCRAP)
    if "global" in present:
        obs(world, "scrap", "global", "1405/08/06", 100, currency="USD")
    commit(world)
    price = {"codal": CODAL_SCRAP, "bazaar": BAZAAR_SCRAP, "global": GLOBAL_SCRAP}[expected]
    r = margins.margins(world, "norm", "rial", "ime", None, None)
    assert at(r, "dri_to_billet", "spread", "1405/08") == pytest.approx(
        875e6 - (1.02 * 500e6 + 0.15 * price), abs=1)
    assert link(r, "dri_to_billet")["fallback"] == [
        {"product": "scrap", "source": expected, "months": 1}]


def test_chosen_source_is_skipped_and_ime_comes_first(world):
    # source=bazaar: scrap is its own; dri and billet are absent from bazaar and come from
    # IME (before Codal, which also has billet in 1405/08).
    obs(world, "scrap", "bazaar", "1405/08/06", BAZAAR_SCRAP)
    commit(world)
    assert "billet" in monthly_prices(world, "codal")
    r = margins.margins(world, "norm", "rial", "bazaar", None, None)
    assert at(r, "dri_to_billet", "spread", "1405/08") == pytest.approx(
        875e6 - (1.02 * 500e6 + 0.15 * BAZAAR_SCRAP), abs=1)
    assert link(r, "dri_to_billet")["fallback"] == [
        {"product": "dri", "source": "ime", "months": 1},
        {"product": "billet", "source": "ime", "months": 1}]


def _old_spreads(prices: dict, lks: list[dict]) -> dict[str, dict[str, float]]:
    """The single-source algorithm used before fallback prices existed."""
    out = {}
    for lk in lks:
        res = {}
        for m, po in prices.get(lk["output"], {}).items():
            cost = 0.0
            for i in lk["inputs"]:
                pi = prices.get(i["product"], {}).get(m)
                if pi is None:
                    cost = None
                    break
                cost += i["tons_per_ton"] * pi
            if cost is not None and lk["inputs"]:
                res[m] = po - cost
        out[lk["code"]] = res
    return out


def test_no_fallback_in_play_is_unchanged(world):
    from orechain.metrics.common import links
    prices = monthly_prices(world, "ime")
    old = _old_spreads(prices, links(world))
    assert margins.link_spreads(world, "ime") == old
    r = margins.margins(world, "norm", "rial", "ime", None, None)
    for lk in r["links"]:
        assert lk["fallback"] == []
        for i, m in enumerate(r["x"]):
            s = old[lk["code"]].get(m)
            assert lk["spread"][i] == (round(s) if s is not None else None)
            po = prices.get(lk["output"], {}).get(m)
            if lk["margin"][i] is not None:
                assert lk["margin_pct"][i] == pytest.approx(lk["margin"][i] / po * 100,
                                                            abs=0.01)
    o = overview.overview(world, "ime", "codal_domestic", "norm", "rial", TODAY)
    assert all(lk["fallback"] == [] for lk in o["links"])


def test_missing(world):
    o = overview.overview(world, "ime", "codal_domestic", "norm", "rial", TODAY)
    lk = {x["code"]: x for x in o["links"]}
    assert lk["dri_to_billet"]["ym"] is None and lk["dri_to_billet"]["missing"] == ["scrap"]
    assert lk["dri_to_slab"]["missing"] == ["scrap"]
    assert lk["hrc_to_pipe"]["missing"] == ["pipe"]
    assert lk["ore_to_concentrate"]["missing"] == ["ore", "concentrate"]
    assert lk["concentrate_to_pellet"]["missing"] == ["concentrate"]
    assert lk["billet_to_beam"]["missing"] == ["beam"]
    # a link with a spread reports nothing missing
    assert lk["billet_to_rebar"]["ym"] == "1405/08" and lk["billet_to_rebar"]["missing"] == []
    assert lk["pellet_to_dri"]["ym"] == "1405/08" and lk["pellet_to_dri"]["missing"] == []
    # a fallback that exists only in an older month: ym is set, missing stays empty
    obs(world, "scrap", "bazaar", "1405/08/06", BAZAAR_SCRAP)
    commit(world)
    o = overview.overview(world, "ime", "codal_domestic", "norm", "rial", TODAY)
    lk = {x["code"]: x for x in o["links"]}
    assert lk["dri_to_billet"]["missing"] == [] and lk["dri_to_billet"]["ym"] == "1405/08"


def test_usd_unit_keeps_fallback(world):
    obs(world, "scrap", "bazaar", "1405/08/06", BAZAAR_SCRAP)
    commit(world)
    r = margins.margins(world, "norm", "usd", "ime", None, None)
    spread = 875e6 - (1.02 * 500e6 + 0.15 * BAZAAR_SCRAP)
    assert at(r, "dri_to_billet", "spread", "1405/08") == pytest.approx(spread / 2.1e6, abs=0.01)
    assert link(r, "dri_to_billet")["fallback"][0]["source"] == "bazaar"


def test_manual_price_write_invalidates_fallback(app_db, monkeypatch):  # noqa: F811
    # the overview shows the last ended month, so pin the day the fixture is written for
    monkeypatch.setenv("ORECHAIN_NOW", f"{TODAY.isoformat()}T12:00:00+03:30")
    from fastapi.testclient import TestClient

    from orechain.api.app import create_app
    cl = TestClient(create_app(dev_no_auth=False, host="127.0.0.1"))
    assert login(cl, "ed").status_code == 200

    def steel():
        o = cl.get("/api/overview?source=ime").json()
        return link(o, "dri_to_billet")
    assert steel()["missing"] == ["scrap"]  # now cached
    r = cl.post("/api/admin/prices", json=[{"product": "scrap", "source": "bazaar",
                                            "date": "1405/08/06", "price": 400_000_000,
                                            "currency": "IRR", "basis": "ex_vat",
                                            "location": "", "note": None}])
    assert r.status_code == 200
    lk = steel()
    assert lk["ym"] == "1405/08" and lk["missing"] == []
    assert lk["fallback"] == [{"product": "scrap", "source": "bazaar"}]
    m = cl.get("/api/margins?source=ime").json()
    assert link(m, "dri_to_billet")["fallback"] == [
        {"product": "scrap", "source": "bazaar", "months": 1}]


def test_link_entirely_from_other_sources_gets_no_spread(world):
    # source=bazaar with no bazaar data: every price would be a fallback -> no spread anywhere
    r = margins.margins(world, "norm", "rial", "bazaar", None, None)
    assert r["x"] == []
    assert all(lk["spread"] == [] and lk["fallback"] == [] for lk in r["links"])
    o = overview.overview(world, "bazaar", "codal_domestic", "norm", "rial", TODAY)
    lk = {x["code"]: x for x in o["links"]}
    assert lk["billet_to_rebar"]["ym"] is None
    # every price usable (from IME) but none from bazaar: all products listed
    assert lk["billet_to_rebar"]["missing"] == ["billet", "rebar"]
    assert lk["pellet_to_dri"]["missing"] == ["pellet", "dri"]
    # none priced by bazaar (scrap has no price at all): still all products
    assert lk["dri_to_billet"]["missing"] == ["dri", "scrap", "billet"]
    # source=ime: dri and billet come from IME, so only the unpriced scrap is missing
    o = overview.overview(world, "ime", "codal_domestic", "norm", "rial", TODAY)
    assert link(o, "dri_to_billet")["missing"] == ["scrap"]


def test_one_own_price_is_enough(world):
    # bazaar rebar in 1405/08 only: billet_to_rebar gets a spread in 1405/08 (billet from IME)
    # but not in 1405/07, where IME has both prices and bazaar has none.
    obs(world, "rebar", "bazaar", "1405/08/06", 1_100_000_000)
    commit(world)
    r = margins.margins(world, "norm", "rial", "bazaar", "1405/07", "1405/08")
    assert link(r, "billet_to_rebar")["spread"][0] is None
    assert at(r, "billet_to_rebar", "spread", "1405/08") == pytest.approx(
        1.1e9 - 1.03 * 875e6, abs=1)
    assert link(r, "billet_to_rebar")["fallback"] == [
        {"product": "billet", "source": "ime", "months": 1}]
    assert all(link(r, c)["spread"] == [None, None] for c in ("slab_to_hrc", "pellet_to_dri"))
    o = overview.overview(world, "bazaar", "codal_domestic", "norm", "rial", TODAY)
    lk = link(o, "billet_to_rebar")
    assert lk["ym"] == "1405/08" and lk["missing"] == []
    assert lk["fallback"] == [{"product": "billet", "source": "ime"}]
