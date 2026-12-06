"""Spreads, both energy methods, calibration, balance and freshness."""
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import delete, select
from test_metrics_fixtures import TODAY, add_cm, add_energy, build_world, pid

from orechain.metrics import balance, freshness, invalidate_cache, margins, overview
from orechain.models import Company, EnergyTariff, NationalStat

GAS_T, ELEC_T = 131_870, 9_982  # seeded tariffs in force in 1405/08


@pytest.fixture
def world(seeded_session):
    invalidate_cache()
    build_world(seeded_session)
    yield seeded_session
    invalidate_cache()


def _link(resp, code):
    return next(lk for lk in resp["links"] if lk["code"] == code)


def test_spread_and_norm_margin(world):
    r = margins.margins(world, "norm", "rial", "ime", None, None)
    assert r["x"] == ["1405/07", "1405/08"]
    lk = _link(r, "billet_to_rebar")
    i = r["x"].index("1405/08")
    spread = 1_000_000_000 - 1.03 * 875_000_000
    energy = 35 * GAS_T + 110 * ELEC_T
    assert lk["spread"][i] == pytest.approx(spread, abs=1)
    assert lk["energy"][i] == pytest.approx(energy, abs=1)
    assert lk["margin"][i] == pytest.approx(spread - energy, abs=1)
    assert lk["margin_pct"][i] == pytest.approx((spread - energy) / 1e9 * 100, abs=0.01)
    for key in ("spread", "energy", "margin", "margin_pct"):
        assert len(lk[key]) == len(r["x"])
    # inputs missing that month -> null (scrap never priced; dri only in 1405/08)
    assert _link(r, "dri_to_billet")["spread"] == [None, None]
    assert _link(r, "pellet_to_dri")["spread"][0] is None
    assert _link(r, "pellet_to_dri")["spread"][1] == pytest.approx(500e6 - 1.45 * 200e6)
    assert r["calibration"] == []


def test_norm_energy_null_without_tariff(world):
    world.execute(delete(EnergyTariff).where(EnergyTariff.carrier == "gas"))
    world.commit()
    invalidate_cache()
    r = margins.margins(world, "norm", "rial", "ime", None, None)
    lk = _link(r, "billet_to_rebar")
    assert lk["spread"][1] is not None
    assert lk["energy"] == [None, None] and lk["margin"] == [None, None]
    assert any("گاز" in c and "1405/07 تا 1405/08" in c for c in r["caveats"])
    # a link that uses no gas still gets its electricity cost
    assert _link(r, "ore_to_concentrate")["energy"] == [85 * ELEC_T, 85 * ELEC_T]


def test_actual_energy_rates_and_calibration(world):
    r = margins.margins(world, "actual", "rial", "ime", None, None)
    gas_rate = 24_083_079e6 / 98_568_288
    elec_kwh = 12_647_618e6 / (412_434 * 1000)
    lk = _link(r, "billet_to_rebar")
    assert lk["energy"][1] == pytest.approx(35 * gas_rate + 110 * elec_kwh, rel=1e-6)
    assert lk["energy"][0] is None  # no Codal energy for 1405/07
    assert any("خریداری" in c for c in r["caveats"])
    assert any("نرخ واقعی" in c for c in r["caveats"])
    cal = [c for c in r["calibration"] if c["ticker"] == "فخوز" and c["ym"] == "1405/08"]
    assert len(cal) == 1

    def cost(g, e):
        return g * gas_rate + e * elec_kwh
    implied = (260_280 * cost(12, 35) + 267_863 * cost(300, 110)
               + 176_818 * cost(10, 650) + 119_599 * cost(10, 650))
    k = (24_083_079 + 12_647_618) * 1e6 / implied  # water excluded
    assert cal[0]["k"] == pytest.approx(k, abs=0.001)
    assert cal[0]["flag"] is False


def test_calibration_flag_and_single_step(world):
    # gas-only energy in 1405/07 (thousand m³ unit) and a single-step DRI maker
    add_energy(world, "فخوز", "gas", "هزار مترمکعب", "1405/07", 1_000, 1_000)
    co = world.scalar(select(Company).where(Company.ticker == "کگل"))
    co.profile, co.main_link_code = "single_step", "pellet_to_dri"
    add_cm(world, "کگل", "dri", "آهن اسفنجی", "domestic", "1405/08", prod=10_000)
    add_energy(world, "کگل", "gas", "مترمکعب", "1405/08", 3_000_000, 600_000)  # 600e9 rial
    add_energy(world, "کگل", "elec", "مگاوات ساعت", "1405/08", 1_000, 50_000)   # 50e9 rial
    world.commit()
    invalidate_cache()
    r = margins.margins(world, "actual", "rial", "ime", None, None)
    lk = _link(r, "pellet_to_dri")
    assert lk["energy"][1] == pytest.approx(650e9 / 10_000)
    assert any("تک‌مرحله‌ای" in c and "احیا مستقیم" in c for c in r["caveats"])
    jul = [c for c in r["calibration"] if c["ticker"] == "فخوز" and c["ym"] == "1405/07"]
    # 1405/07: energy but only billet production 86,342 and no electricity rate -> k null
    assert jul and jul[0]["k"] is None and jul[0]["flag"] is False
    assert all(c["ticker"] != "کگل" for c in r["calibration"])  # single-step not calibrated


def test_calibration_flag_true(world):
    add_energy(world, "فولاد", "gas", "مترمکعب", "1405/08", 1_000_000, 100_000)
    add_energy(world, "فولاد", "elec", "مگاوات ساعت", "1405/08", 100, 1_000)
    world.commit()
    invalidate_cache()
    r = margins.margins(world, "actual", "rial", "ime", None, None)
    c = [c for c in r["calibration"] if c["ticker"] == "فولاد"][0]
    assert c["k"] > 1.4 and c["flag"] is True


def _stat(s, code, y, m, meas, v, status="approved"):
    s.add(NationalStat(product_id=pid(s, code), jyear=y, jmonth=m, measure=meas,
                       cumulative_value=v, status=status))


def test_balance_from_cumulative(world):
    for m, v in ((1, 100), (2, 250), (3, 400)):
        _stat(world, "billet", 1404, m, "production", v)
    for m, v in ((1, 10), (2, 20)):
        _stat(world, "billet", 1404, m, "import", v)
    for m, v in ((1, 5), (2, 15)):
        _stat(world, "billet", 1404, m, "export", v)
    _stat(world, "billet", 1404, 3, "consumption", 390)
    _stat(world, "billet", 1404, 4, "production", 999, status="draft")  # not approved
    _stat(world, "billet", 1405, 7, "production", 1_000_000)
    _stat(world, "billet", 1405, 8, "production", 1_500_000)
    world.commit()
    invalidate_cache()
    b = balance.balance(world, "billet")
    assert b["has_national"] is True and b["years"] == [1404, 1405]
    assert b["monthly"]["production"]["1404"][:4] == [100, 150, 150, None]
    assert b["cumulative"]["production"]["1404"][3] is None
    assert b["monthly"]["consumption"]["1404"][:3] == [105, 150, 135]
    assert all(len(v) == 12 for d in b["monthly"].values() for v in d.values())
    # Codal panel: production counted once per company row, sales domestic + export
    assert b["codal"]["production"]["1405"][7] == 176_818 + 1000
    assert b["codal"]["sales"]["1405"][7] == 126_117 + 17_145 + 500 + 300
    assert b["codal"]["share_pct"]["1405"][7] == pytest.approx(177_818 / 500_000 * 100, abs=0.01)
    assert set(b["codal"]["companies"]) == {"فخوز", "فولاد"}


def test_freshness_states(world):
    _stat(world, "billet", 1405, 8, "production", 1)
    world.commit()
    f = {r["source"]: r for r in freshness.freshness(world, TODAY)}
    assert [r for r in f] == ["ime", "codal", "fx", "bazaar", "global", "national"]
    assert f["ime"]["status"] == "stale" and f["ime"]["last_date"] == "1405/08/12"
    assert f["fx"]["status"] == "stale"
    assert f["codal"]["status"] == "ok" and f["codal"]["last_date"] == "1405/08/30"
    assert f["national"]["status"] == "ok"
    assert f["bazaar"]["status"] == "empty" and f["bazaar"]["last_date"] is None
    fresh = {r["source"]: r for r in freshness.freshness(world, date(2026, 11, 5))}
    assert fresh["ime"]["status"] == "ok"


def test_overview(world):
    o = overview.overview(world, "ime", "codal_domestic", "norm", "rial", TODAY)
    assert o["ym"] == "1405/08"
    assert o["ref"]["ym"] == "1405/08" and round(o["ref"]["value"]) == 821_402_507
    nodes = {n["product"]: n for n in o["nodes"]}
    b = nodes["billet"]
    assert b["price"] == 875_000_000 and b["price_ym"] == "1405/08"
    assert b["change_pct"] == pytest.approx(25.0)
    assert b["ratio_to_ref"] == pytest.approx(875_000_000 / 821_402_507.2, rel=1e-5)
    assert b["volume"] == 4000
    assert nodes["pellet"]["official"] == {"min_pct": None, "max_pct": 23.5,
                                           "ref_product": "billet"}
    assert nodes["scrap"]["price"] is None and nodes["scrap"]["price_ym"] is None
    assert b["last_week_price"] is None  # no trade in the 7 days before TODAY
    lk = {x["code"]: x for x in o["links"]}
    assert lk["billet_to_rebar"]["ym"] == "1405/08"
    assert lk["billet_to_rebar"]["margin"] is not None
    assert lk["dri_to_billet"]["spread"] is None and lk["dri_to_billet"]["ym"] is None
    assert o["fx"]["free"] == 2_200_000 and o["fx"]["nima"] == 1_500_000
