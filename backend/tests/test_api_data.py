"""Every read endpoint answers with the contract's shape (keys, aligned arrays)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_api_auth import app_db, login  # noqa: F401  (fixture re-export)

from orechain.api.app import create_app


@pytest.fixture
def c(app_db):  # noqa: F811
    cl = TestClient(create_app(dev_no_auth=False, host="127.0.0.1"))
    assert login(cl, "vi").status_code == 200
    return cl


def ok(c, path):
    r = c.get(path)
    assert r.status_code == 200, (path, r.text)
    return r.json()


def test_meta(c):
    m = ok(c, "/api/meta")
    assert set(m) == {"products", "links", "companies", "sources", "freshness", "months"}
    assert set(m["products"][0]) == {"code", "name_fa", "stage", "sort_order", "ime_settlement"}
    assert set(m["links"][0]) == {"code", "name_fa", "output", "inputs", "gas_m3", "elec_kwh"}
    assert set(m["links"][0]["inputs"][0]) == {"product", "tons_per_ton"}
    assert set(m["companies"][0]) == {"ticker", "name_fa", "profile"}
    assert [s["code"] for s in m["sources"]] == ["ime", "codal", "bazaar", "global"]
    assert [f["source"] for f in m["freshness"]] == ["ime", "codal", "fx", "bazaar", "global",
                                                     "national"]
    assert all(f["status"] in ("ok", "stale", "empty") for f in m["freshness"])
    assert m["months"]["min"] <= m["months"]["max"]


@pytest.mark.parametrize("q", ["", "?source=codal&ref=codal_blend&method=actual&unit=usd",
                               "?source=bazaar&ref=ime_billet"])
def test_overview(c, q):
    o = ok(c, "/api/overview" + q)
    assert set(o) == {"ym", "unit", "ref", "fx", "nodes", "links"}
    assert set(o["ref"]) == {"code", "name_fa", "value", "ym"}
    assert set(o["fx"]) == {"free", "nima", "date"}
    assert set(o["nodes"][0]) == {"product", "name_fa", "stage", "price", "price_ym",
                                  "change_pct", "ratio_to_ref", "official", "last_week_price",
                                  "last_week_date", "volume"}
    assert set(o["links"][0]) == {"code", "name_fa", "output", "inputs", "spread",
                                  "energy_cost", "margin", "margin_pct", "ym", "fallback",
                                  "missing"}
    assert all(isinstance(lk["fallback"], list) and isinstance(lk["missing"], list)
               for lk in o["links"])


@pytest.mark.parametrize("q", ["?products=billet,rebar&source=ime&unit=rial&grain=month",
                               "?source=ime&unit=usd&grain=day&from=1405/08",
                               "?products=billet&source=codal",
                               "?products=rebar&source=bazaar"])
def test_series_prices(c, q):
    r = ok(c, "/api/series/prices" + q)
    ime = "source=ime" in q
    assert set(r) == {"x", "unit", "grain", "series"} | ({"breaks"} if ime else set())
    for s in r["series"]:
        assert set(s) >= {"key", "name_fa", "data"}
        assert len(s["data"]) == len(r["x"]) == len(s["volume"])
        if ime:
            assert s["settlement"] in ("cash", "credit") and s["headline"] is True
            assert s["settlement_fa"] and isinstance(s["breaks"], list)


def test_fx(c):
    for g in ("month", "day"):
        r = ok(c, f"/api/fx?grain={g}")
        assert [s["key"] for s in r["series"]] == ["free", "nima", "gap_pct"]
        assert all(len(s["data"]) == len(r["x"]) for s in r["series"])
    m = ok(c, "/api/fx?grain=month&from=1405/08&to=1405/08")
    assert m["series"][2]["data"] == [pytest.approx(40.0)]


def test_ratios(c):
    r = ok(c, "/api/ratios/ref?source=ime&ref=codal_domestic&products=")
    assert set(r) == {"x", "ref", "series", "bands"}
    assert all(len(s["data"]) == len(r["x"]) for s in r["series"])
    assert set(r["bands"][0]) == {"product", "ref_product", "min_pct", "max_pct", "from", "to",
                                  "note"}
    m = ok(c, "/api/ratios/matrix?ym=1405/08&source=ime")
    assert set(m) == {"ym", "products", "matrix"}
    assert len(m["matrix"]) == len(m["products"])
    p = ok(c, "/api/ratios/pair?a=rebar&b=billet&source_a=ime&source_b=codal")
    assert p["series"][0]["key"] == "ratio" and len(p["series"][0]["data"]) == len(p["x"])


@pytest.mark.parametrize("method", ["norm", "actual"])
def test_margins(c, method):
    r = ok(c, f"/api/margins?method={method}&unit=usd&source=ime")
    assert set(r) == {"x", "unit", "method", "links", "calibration", "caveats"}
    for lk in r["links"]:
        assert set(lk) == {"code", "name_fa", "output", "spread", "energy", "margin",
                           "margin_pct", "fallback"}
        assert lk["fallback"] == []
        assert all(len(lk[k]) == len(r["x"]) for k in ("spread", "energy", "margin",
                                                       "margin_pct"))
    if method == "actual":
        assert set(r["calibration"][0]) == {"ticker", "name_fa", "ym", "k", "flag"}


def test_balance(c):
    b = ok(c, "/api/balance?product=billet")
    assert set(b) == {"product", "name_fa", "years", "measures", "monthly", "cumulative",
                      "codal", "has_national"}
    assert set(b["codal"]) == {"production", "sales", "share_pct", "companies"}
    assert all(len(v) == 12 for v in b["codal"]["production"].values())


def test_codal(c):
    b = ok(c, "/api/codal/billet")
    row = b["rows"][-1]
    assert b["x"] == [r["ym"] for r in b["rows"]]
    assert set(row) == {"ym", "domestic_rate", "domestic_qty", "export_rate", "export_qty",
                        "blend_rate", "usd_free", "domestic_rate_usd", "export_rate_usd",
                        "blend_rate_usd", "prod_qty", "tracing_no", "url", "is_amendment"}
    assert row["domestic_rate"] == 821_402_507 and row["tracing_no"] == 1643680
    co = ok(c, "/api/codal/company?ticker=فخوز")
    assert set(co) == {"ticker", "name_fa", "x", "products", "energy", "inputs"}
    for p in co["products"]:
        assert set(p) == {"raw_name", "product", "market", "rate", "sales_qty", "prod_qty",
                          "amount"}
        assert all(len(p[k]) == len(co["x"]) for k in ("rate", "sales_qty", "prod_qty",
                                                       "amount"))
    assert {e["carrier"] for e in co["energy"]} == {"gas", "elec", "water"}
    letters = ok(c, "/api/codal/letters?ticker=فخوز&status=parsed")
    assert set(letters[0]) == {"tracing_no", "ticker", "title", "period_end", "publish_dt",
                               "is_amendment", "parse_status", "url"}
    assert c.get("/api/codal/company?ticker=XYZ").status_code == 404
    for u in [row["url"], *(lt["url"] for lt in letters)]:
        assert u is None or u.startswith("https://"), u


def test_codal_urls_are_absolute():
    from orechain.metrics.codal import codal_url
    rel = "/Reports/Decision.aspx?LetterSerial=abc%3d&rt=0&let=58"
    assert codal_url(rel) == "https://www.codal.ir" + rel
    assert codal_url("https://www.codal.ir/x") == "https://www.codal.ir/x"
    assert codal_url(None) is None and codal_url("") is None


@pytest.mark.parametrize("path", ["/api/series/prices?products=gold",
                                  "/api/series/prices?from=1405/13",
                                  "/api/overview?source=nasdaq",
                                  "/api/ratios/matrix?ym=abc",
                                  "/api/balance",
                                  "/api/margins?from=1405/08&to=1405/01"])
def test_validation_is_persian_422(c, path):
    r = c.get(path)
    assert r.status_code == 422
    assert isinstance(r.json()["detail"], str) and r.json()["detail"]


def test_spa_fallback(app_db, tmp_path):  # noqa: F811
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>app</html>", encoding="utf-8")
    (dist / "assets" / "a.js").write_text("x=1", encoding="utf-8")
    cl = TestClient(create_app(dev_no_auth=False, host="127.0.0.1", dist_dir=dist))
    assert cl.get("/").text == "<html>app</html>"
    assert cl.get("/prices/deep/link").text == "<html>app</html>"
    assert cl.get("/assets/a.js").text == "x=1"
    assert cl.get("/api/nope").status_code == 404
    missing = TestClient(create_app(dev_no_auth=False, host="127.0.0.1",
                                    dist_dir=tmp_path / "none"))
    r = missing.get("/")
    assert r.status_code == 503 and "build" in r.text
