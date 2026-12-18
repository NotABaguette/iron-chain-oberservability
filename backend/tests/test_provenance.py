"""Provenance: every value equals the dashboard endpoint that shows it; evidence; 401/404/422."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from test_api_auth import app_db, login  # noqa: F401  (fixture re-export)
from test_metrics_fixtures import FKHZ_DOM_AMT, FKHZ_EXP_AMT, add_trade, pid

from orechain.api.app import create_app
from orechain.core.jalali import to_gregorian
from orechain.metrics import invalidate_cache
from orechain.models import AuditLog, PriceObs

PERSIAN = range(0x0600, 0x0700)
UNITS = {"rial_per_ton", "usd_per_ton", "rial", "ratio", "pct", "ton", "million_rial", "score",
         "z", "percentile", "count"}
EVIDENCE = {"ime_trades", "codal_letter", "fx_days", "manual", "computed"}


def persian(text: str) -> bool:
    return any(ord(ch) in PERSIAN for ch in text)


@pytest.fixture
def api(app_db):  # noqa: F811
    cl = TestClient(create_app(dev_no_auth=False, host="127.0.0.1"))
    assert login(cl, "vi").status_code == 200
    return cl


def prov(api, **params) -> dict:
    r = api.get("/api/provenance", params=params)
    assert r.status_code == 200, (params, r.text)
    body = r.json()
    assert set(body) >= {"kind", "title_fa", "value", "unit", "method_fa", "source", "period",
                         "updated_at", "evidence", "components", "links"}
    assert body["unit"] in UNITS and body["evidence"]["type"] in EVIDENCE
    assert persian(body["title_fa"]) and persian(body["method_fa"])
    assert set(body["period"]) == {"ym", "from", "to", "day"}
    return body


def at(resp: dict, key: str, x: str):
    s = next(s for s in resp["series"] if s["key"] == key)
    return s["data"][resp["x"].index(x)]


def series(api, path, **params) -> dict:
    r = api.get(path, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def follow(api, ref: dict) -> dict:
    """A component's ProvRef, queried again."""
    return prov(api, **{k: v for k, v in ref.items()})


# --- price ---------------------------------------------------------------------------------

def test_ime_month_price_equals_series_and_shows_the_trades(api):
    p = prov(api, kind="price", product="billet", source="ime", ym="1405/08")
    s = series(api, "/api/series/prices", products="billet", source="ime")
    assert p["value"] == at(s, "billet", "1405/08") == 875_000_000
    assert p["unit"] == "rial_per_ton" and p["source"]["code"] == "ime"
    assert p["period"] == {"ym": "1405/08", "from": "1405/08/01", "to": "1405/08/30", "day": None}
    assert "آبان 1405" in p["title_fa"]
    ev = p["evidence"]
    assert ev["type"] == "ime_trades" and ev["count"] == 2 and ev["shown"] == 2  # ignored rows out
    assert ev["qty_total"] == 4000
    assert [r["value_rial"] for r in ev["rows"]] == [2_700_000_000_000, 800_000_000_000]
    assert set(ev["rows"][0]) >= {"date", "symbol", "goods_name", "producer", "contract_type",
                                  "qty", "price", "value_rial"}
    weighted = sum(r["price"] * r["qty"] for r in ev["rows"]) / ev["qty_total"]
    assert weighted == p["value"]
    assert p["components"] == [] and p["ref"] == {"kind": "price", "product": "billet",
                                                  "source": "ime", "ym": "1405/08"}


def test_ime_evidence_shows_the_20_largest(api, app_db):  # noqa: F811
    for i in range(25):
        add_trade(app_db, "rebar", "1405/06/10", 900_000_000 + i * 1_000_000, 100 + i)
    app_db.commit()
    invalidate_cache()
    p = prov(api, kind="price", product="rebar", ym="1405/06")
    ev = p["evidence"]
    assert ev["count"] == 25 and ev["shown"] == 20 and len(ev["rows"]) == 20
    vals = [r["value_rial"] for r in ev["rows"]]
    assert vals == sorted(vals, reverse=True) and vals[0] == (900_000_000 + 24_000_000) * 124
    assert p["value"] == at(series(api, "/api/series/prices", products="rebar"), "rebar", "1405/06")


def test_ime_day_price_equals_daily_series(api):
    p = prov(api, kind="price", product="billet", source="ime", day="1405/08/12")
    s = series(api, "/api/series/prices", products="billet", grain="day", **{"from": "1405/08"})
    assert p["value"] == at(s, "billet", "1405/08/12") == 900_000_000
    assert p["period"]["day"] == "1405/08/12" and p["evidence"]["count"] == 1
    r = api.get("/api/provenance", params={"kind": "price", "product": "billet", "day": "1405/08/13"})
    assert r.status_code == 404 and persian(r.json()["detail"])


def test_codal_price_shows_letters_and_rows(api):
    p = prov(api, kind="price", product="billet", source="codal", ym="1405/08")
    s = series(api, "/api/series/prices", products="billet", source="codal")
    assert p["value"] == at(s, "billet", "1405/08")
    ev = p["evidence"]
    assert ev["type"] == "codal_letter" and ev["tracing_no"] == 1643680
    assert ev["url"] == "https://www.codal.ir/x" and ev["is_amendment"] is False
    assert {(r["ticker"], r["market"]) for r in ev["rows"]} == {("فخوز", "domestic"),
                                                               ("فولاد", "domestic")}
    assert set(ev["rows"][0]) >= {"raw_name", "product", "market", "sales_qty", "amount", "rate",
                                  "check_note"}
    assert {"label_fa": "نامه در کدال", "url": "https://www.codal.ir/x"} in p["links"]


def test_manual_price_shows_observations_and_writes(api, app_db):  # noqa: F811
    s = app_db
    rebar = pid(s, "rebar")
    s.add_all([
        PriceObs(product_id=rebar, source="bazaar", basis="inc_vat", location="تهران",
                 gdate=to_gregorian("1405/08/05"), jyear=1405, jmonth=8, price=1_100_000_000,
                 currency="IRR", note="بنگاه الف"),
        PriceObs(product_id=rebar, source="bazaar", basis="ex_vat", location="اصفهان",
                 gdate=to_gregorian("1405/08/05"), jyear=1405, jmonth=8, price=500,
                 currency="USD"),
        AuditLog(username="ed", action="price.upsert", detail="2 rows",
                 at=datetime(2026, 11, 27, 8, 0, tzinfo=UTC))])
    s.commit()
    invalidate_cache()
    p = prov(api, kind="price", product="rebar", source="bazaar", ym="1405/08")
    s_ = series(api, "/api/series/prices", products="rebar", source="bazaar")
    assert p["value"] == at(s_, "rebar", "1405/08")
    ev = p["evidence"]
    assert ev["type"] == "manual" and len(ev["rows"]) == 2
    usd = next(r for r in ev["rows"] if r["currency"] == "USD")
    assert usd["value"] == 500 * 2_000_000 and usd["price"] == 500  # that day's free rate
    vat = next(r for r in ev["rows"] if r["basis"] == "inc_vat")
    assert vat["value"] < 1_100_000_000 and vat["note"] == "بنگاه الف"
    assert sum(r["value"] for r in ev["rows"]) / 2 == pytest.approx(p["value"], abs=1)
    assert ev["entries"][0]["username"] == "ed" and p["updated_at"] == "2026-11-27T08:00:00Z"
    d = prov(api, kind="price", product="rebar", source="bazaar", day="1405/08/05")
    sd = series(api, "/api/series/prices", products="rebar", source="bazaar", grain="day")
    assert d["value"] == at(sd, "rebar", "1405/08/05")


# --- fx --------------------------------------------------------------------------------

def test_fx_month_and_day_equal_api_fx(api):
    p = prov(api, kind="fx", fx="free", ym="1405/08")
    f = series(api, "/api/fx")
    assert p["value"] == at(f, "free", "1405/08") == 2_100_000 and p["unit"] == "rial"
    assert p["evidence"]["rows"] == [{"date": "1405/08/05", "value": 2_000_000},
                                     {"date": "1405/08/20", "value": 2_200_000}]
    assert p["links"][0]["url"] == "https://www.tgju.org/profile/price_dollar_rl"
    n = prov(api, kind="fx", fx="nima", ym="1405/08")
    assert n["value"] == at(f, "nima", "1405/08") == 1_500_000
    assert "nima_sell_usd" in n["links"][0]["url"]
    d = prov(api, kind="fx", day="1405/08/20")
    fd = series(api, "/api/fx", grain="day")
    assert d["value"] == at(fd, "free", "1405/08/20") and d["evidence"]["rows"][0]["value"] == d["value"]
    r = api.get("/api/provenance", params={"kind": "fx", "day": "1405/08/21"})
    assert r.status_code == 404 and persian(r.json()["detail"])


# --- codal ------------------------------------------------------------------------------

def test_codal_value_equals_billet_table(api):
    b = series(api, "/api/codal/billet")["rows"]
    row = next(r for r in b if r["ym"] == "1405/08")
    for market, key in (("domestic", "domestic_rate"), ("export", "export_rate"),
                        ("blend", "blend_rate")):
        p = prov(api, kind="codal", ticker="فخوز", ym="1405/08", product="billet", market=market)
        assert p["value"] == row[key] and p["unit"] == "rial_per_ton"
        assert p["evidence"]["tracing_no"] == 1643680
    total = prov(api, kind="codal", ticker="فخوز", ym="1405/08")
    assert total["unit"] == "million_rial"
    assert total["value"] == FKHZ_DOM_AMT + FKHZ_EXP_AMT + 120_821_891
    assert len(total["evidence"]["rows"]) == 5
    r = api.get("/api/provenance", params={"kind": "codal", "ticker": "فخوز", "ym": "1405/07",
                                           "product": "billet", "market": "export"})
    assert r.status_code == 404 and persian(r.json()["detail"])


# --- ratio -------------------------------------------------------------------------------

@pytest.mark.parametrize("ref", ["codal_domestic", "codal_export", "codal_blend", "ime_billet"])
def test_ratio_to_reference_equals_api_and_components_resolve(api, ref):
    p = prov(api, kind="ratio", product="rebar", ref=ref, source="ime", ym="1405/08")
    r = series(api, "/api/ratios/ref", ref=ref, source="ime", products="rebar")
    assert p["value"] == at(r, "rebar", "1405/08") and p["unit"] == "ratio"
    assert p["evidence"] == {"type": "computed", "rows": []} and len(p["components"]) == 2
    for c in p["components"]:
        assert c["ref"] is not None and c["unit"] == "rial_per_ton"
        assert follow(api, c["ref"])["value"] == c["value"]
    num, den = (c["value"] for c in p["components"])
    assert round(num / den, 6) == p["value"]


def test_ratio_pair_equals_api(api):
    p = prov(api, kind="ratio", product="rebar", b="billet", source="ime", ym="1405/08")
    r = series(api, "/api/ratios/pair", a="rebar", b="billet")
    assert p["value"] == r["series"][0]["data"][r["x"].index("1405/08")]
    p = prov(api, kind="ratio", product="rebar", b="billet", source="ime", source_b="codal",
             ym="1405/08")
    r = series(api, "/api/ratios/pair", a="rebar", b="billet", source_b="codal")
    assert p["value"] == r["series"][0]["data"][r["x"].index("1405/08")]
    assert p["components"][1]["ref"] == {"kind": "price", "product": "billet", "source": "codal",
                                         "ym": "1405/08"}


# --- margin ------------------------------------------------------------------------------

@pytest.mark.parametrize("method", ["norm", "actual"])
def test_margin_values_equal_api_margins(api, method):
    m = series(api, "/api/margins", method=method, source="ime")
    checked = 0
    for lk in m["links"]:
        for i, ym in enumerate(m["x"]):
            for metric in ("margin", "spread", "energy", "margin_pct"):
                want = lk[metric][i]
                r = api.get("/api/provenance", params={"kind": "margin", "link": lk["code"],
                                                       "method": method, "source": "ime",
                                                       "ym": ym, "metric": metric})
                if want is None:
                    assert r.status_code == 404 and persian(r.json()["detail"])
                    continue
                assert r.status_code == 200, r.text
                p = r.json()
                assert p["value"] == want, (lk["code"], ym, metric)
                assert p["unit"] == ("pct" if metric == "margin_pct" else "rial_per_ton")
                checked += 1
                if metric != "margin":
                    continue
                roles = [c["role"] for c in p["components"]]
                assert roles[0] == "output" and roles[-1] == "energy" and "input" in roles
                for c in p["components"]:
                    if c["ref"] is not None:
                        assert follow(api, c["ref"])["value"] == c["value"]
                spread = p["components"][0]["value"] - sum(
                    c["tons_per_ton"] * c["value"] for c in p["components"] if c["role"] == "input")
                assert spread == pytest.approx(lk["spread"][i], abs=2)
    assert checked > 0


# --- errors --------------------------------------------------------------------------------

def test_provenance_needs_login(app_db):  # noqa: F811
    cl = TestClient(create_app(dev_no_auth=False, host="127.0.0.1"))
    r = cl.get("/api/provenance", params={"kind": "price", "product": "billet", "ym": "1405/08"})
    assert r.status_code == 401 and persian(r.json()["detail"])


@pytest.mark.parametrize("params", [
    {},
    {"kind": "bogus"},
    {"kind": "price", "product": "billet"},                                  # no period
    {"kind": "price", "product": "billet", "ym": "1405/08", "day": "1405/08/12"},
    {"kind": "price", "product": "gold", "ym": "1405/08"},
    {"kind": "price", "product": "billet", "ym": "1405/13"},
    {"kind": "price", "product": "billet", "day": "1405/08/40"},
    {"kind": "price", "product": "billet", "source": "nasdaq", "ym": "1405/08"},
    {"kind": "price", "product": "billet", "source": "codal", "day": "1405/08/12"},
    {"kind": "fx", "fx": "euro", "ym": "1405/08"},
    {"kind": "codal", "ym": "1405/08"},
    {"kind": "codal", "ticker": "فخوز", "ym": "1405/08", "product": "billet", "market": "moon"},
    {"kind": "ratio", "product": "rebar", "ym": "1405/08"},
    {"kind": "ratio", "product": "rebar", "ym": "1405/08", "ref": "codal_domestic", "b": "billet"},
    {"kind": "ratio", "product": "rebar", "ym": "1405/08", "ref": "gold"},
    {"kind": "margin", "ym": "1405/08"},
    {"kind": "margin", "link": "nope", "ym": "1405/08"},
    {"kind": "margin", "link": "billet_to_rebar", "ym": "1405/08", "method": "magic"},
    {"kind": "margin", "link": "billet_to_rebar", "ym": "1405/08", "metric": "profit"},
])
def test_bad_parameters_are_422(api, params):
    r = api.get("/api/provenance", params=params)
    assert r.status_code == 422, (params, r.text)
    assert isinstance(r.json()["detail"], str) and persian(r.json()["detail"])


@pytest.mark.parametrize("params", [
    {"kind": "price", "product": "scrap", "ym": "1405/08"},
    {"kind": "price", "product": "billet", "source": "global", "ym": "1405/08"},
    {"kind": "fx", "fx": "nima", "ym": "1399/01"},
    {"kind": "codal", "ticker": "XYZ", "ym": "1405/08"},
    {"kind": "codal", "ticker": "ذوب", "ym": "1405/08"},
    {"kind": "ratio", "product": "scrap", "ref": "codal_domestic", "ym": "1405/08"},
    {"kind": "ratio", "product": "rebar", "ref": "codal_domestic", "ym": "1404/01"},
    {"kind": "margin", "link": "hrc_to_pipe", "ym": "1405/08"},
])
def test_missing_values_are_404(api, params):
    r = api.get("/api/provenance", params=params)
    assert r.status_code == 404, (params, r.text)
    assert persian(r.json()["detail"])
