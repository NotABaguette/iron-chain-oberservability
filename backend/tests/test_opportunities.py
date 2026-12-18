"""Opportunities ("deals"): ``GET /api/opportunities`` and the MCP tool, on a three-year
synthetic market (``tests/game_world.py``), on thin data and with stale sources."""
from __future__ import annotations

import pytest
from game_world import NOW, client, frozen, game_db  # noqa: F401  (fixtures)
from sqlalchemy import delete
from test_api_auth import app_db, login  # noqa: F401  (fixture)

from orechain.core import clock
from orechain.mcp import tools
from orechain.metrics import invalidate_cache
from orechain.metrics import opportunities as m_opp
from orechain.models import CompanyMonth

ITEM_KEYS = {"id", "family", "family_fa", "direction", "score", "ym", "title_fa", "summary_fa",
             "why_fa", "subject", "metrics", "spark", "provenance"}
PROV_KINDS = {"price", "fx", "codal", "ratio", "margin"}


@pytest.fixture
def api(game_db):  # noqa: F811
    c = client()
    assert login(c, "vi").status_code == 200
    return c


def get(c, query: str = "") -> dict:
    r = c.get("/api/opportunities" + query)
    assert r.status_code == 200, r.text
    return r.json()


def by_id(d: dict) -> dict[str, dict]:
    return {it["id"]: it for it in d["items"]}


def test_shape_and_order(api):
    d = get(api, "?limit=100")
    assert d["as_of"] == "1405/09" and d["generated_at"] == NOW and d["warnings"] == []
    items = d["items"]
    assert len(items) >= 8
    assert [it["score"] for it in items] == sorted((it["score"] for it in items), reverse=True)
    for it in items:
        assert set(it) == ITEM_KEYS, it["id"]
        assert it["family"] in m_opp.FAMILIES and it["direction"] in m_opp.DIRECTIONS
        assert 0 <= it["score"] <= 100 and isinstance(it["score"], int)
        assert it["ym"] == "1405/08" and it["id"].endswith(":1405/08")
        assert it["title_fa"] and it["summary_fa"] and it["why_fa"]
        assert it["why_fa"].count(".") <= 3  # one or two plain sentences
        assert it["subject"]["type"] in ("product", "link", "company")
        assert it["provenance"] and all(p["kind"] in PROV_KINDS for p in it["provenance"])
        if it["spark"] is not None:
            assert len(it["spark"]["x"]) == len(it["spark"]["data"]) <= 24
            assert it["spark"]["x"][-1] == "1405/08"
    assert get(api, "?limit=2")["items"] == items[:2]
    assert len(get(api)["items"]) == min(20, len(items))


def test_cheap_vs_chain_extremes(api):
    d = get(api, "?family=cheap_vs_chain&limit=100")
    assert {it["family"] for it in d["items"]} == {"cheap_vs_chain"}
    items = by_id(d)
    rebar = items["cheap_vs_chain:rebar:1405/08"]
    assert rebar["direction"] == "expensive" and rebar["score"] >= 90
    assert d["items"][0] is not None and d["items"][0]["id"] == rebar["id"]
    m = {x["key"]: x for x in rebar["metrics"]}
    # 1.30 × IME billet ÷ (≈0.95 × IME billet), the top of its history, above the 120% cap
    assert m["ratio"]["unit"] == "ratio" and 1.33 < m["ratio"]["value"] < 1.42
    assert m["percentile"]["value"] >= 95
    assert "سقف رسمی ۱۲۰٪" in rebar["summary_fa"]
    assert {"kind": "ratio", "product": "rebar", "ref": "codal_domestic", "source": "ime",
            "ym": "1405/08"} in rebar["provenance"]
    conc = items["cheap_vs_chain:concentrate:1405/08"]
    assert conc["direction"] == "cheap" and conc["score"] >= 80
    assert "ارزان‌ترین" in conc["title_fa"]
    # an ordinary month for hrc (its ratio wiggles around its mean): not listed
    assert "cheap_vs_chain:hrc:1405/08" not in items


def test_margin_swing(api):
    items = by_id(get(api, "?family=margin_swing"))
    up = items["margin_swing:billet_to_rebar:1405/08"]
    down = items["margin_swing:ore_to_concentrate:1405/08"]
    assert up["direction"] == "improving" and down["direction"] == "worsening"
    assert up["subject"] == {"type": "link", "code": "billet_to_rebar",
                             "name_fa": up["subject"]["name_fa"]}
    assert all(p["kind"] == "margin" for p in up["provenance"])
    zs = {x["key"]: x["value"] for x in up["metrics"]}
    assert zs.get("z", 0) > 1.5


def test_company_items(api):
    items = by_id(get(api, "?family=company&limit=100"))
    vol = items["company:فخوز:billet:domestic:volume:1405/08"]
    assert vol["direction"] == "growth"
    yoy = next(x for x in vol["metrics"] if x["key"] == "yoy")
    assert 40 < yoy["value"] < 70 and yoy["unit"] == "pct"
    assert vol["subject"]["code"] == "فخوز" and vol["subject"]["product"] == "billet"
    rate = items["company:فخوز:billet:domestic:rate:1405/08"]
    assert rate["direction"] == "discount"
    kinds = {p["kind"] for p in rate["provenance"]}
    assert kinds == {"codal", "price"}
    assert {"kind": "codal", "ticker": "فخوز", "ym": "1405/08", "product": "billet"} in \
        rate["provenance"]


def test_validation_and_login(api):
    for q in ("?limit=0", "?limit=101", "?family=bogus", "?limit=x"):
        r = api.get("/api/opportunities" + q)
        assert r.status_code == 422, q
        assert any("\u0600" <= ch <= "\u06ff" for ch in r.json()["detail"]), q
    assert client().get("/api/opportunities").status_code == 401


def test_stale_ime_gives_warnings_not_items(api, frozen):  # noqa: F811
    frozen("2026-12-20T09:00:00Z")  # last IME trade 2026-12-06: 14 days
    d = get(api, "?limit=100")
    assert [w["source"] for w in d["warnings"]] == ["ime"]
    assert "۱۴ روز" in d["warnings"][0]["message_fa"]
    assert {it["family"] for it in d["items"]} <= {"company"}
    assert all(":volume:" in it["id"] for it in d["items"])  # rates need a fresh IME price


def test_stale_codal_uses_ime_billet(api, game_db):  # noqa: F811
    game_db.execute(delete(CompanyMonth).where(CompanyMonth.jyear * 100 + CompanyMonth.jmonth
                                               >= 140505))
    game_db.commit()
    invalidate_cache()
    d = get(api, "?limit=100")
    assert [w["source"] for w in d["warnings"]] == ["codal"]
    assert "شمش بورس" in d["warnings"][0]["message_fa"]
    assert not [it for it in d["items"] if it["family"] == "company"]
    rebar = by_id(d)["cheap_vs_chain:rebar:1405/08"]
    assert rebar["provenance"][0]["ref"] == "ime_billet"
    # billet is the reference itself now: no billet item
    assert "cheap_vs_chain:billet:1405/08" not in by_id(d)


def test_thin_and_empty_data(app_db, seeded_session, frozen):  # noqa: F811
    c = client()
    assert login(c, "vi").status_code == 200
    frozen("2026-11-05T09:00:00Z")  # 1405/08/14, two days after the last IME trade
    d = get(c, "?limit=100")  # two months of data: no history to rank against
    assert d["warnings"] == []
    assert not [it for it in d["items"] if it["family"] == "margin_swing"]
    for it in d["items"]:  # only the official band speaks without history
        if it["family"] == "cheap_vs_chain":
            assert "percentile" not in {m["key"] for m in it["metrics"]}
            assert "رسمی" in it["title_fa"] + it["summary_fa"]
    frozen("2027-06-01T09:00:00Z")
    d = get(c)
    assert {w["source"] for w in d["warnings"]} == {"ime", "codal"} and d["items"] == []


def test_mcp_tool_equals_api(api):
    for args, q in (({}, ""), ({"family": "margin_swing", "limit": 2},
                               "?family=margin_swing&limit=2")):
        res = tools.TOOLS["get_opportunities"].call(args)
        assert res == get(api, q)
    with pytest.raises(Exception) as exc:
        tools.TOOLS["get_opportunities"].call({"limit": 0})
    assert "limit" in str(getattr(exc.value, "detail", exc.value))
    assert clock.iso(clock.now()) == NOW
