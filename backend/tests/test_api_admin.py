"""Admin endpoints: CRUD shapes, uploads, audit log and cache invalidation."""
from __future__ import annotations

import io

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_api_auth import app_db, login  # noqa: F401

from orechain.api.app import create_app
from orechain.metrics import CACHE
from orechain.models import AuditLog, CollectorRun, ImeTrade, NationalStat, PriceObs


@pytest.fixture
def c(app_db):  # noqa: F811
    cl = TestClient(create_app(dev_no_auth=False, host="127.0.0.1"))
    assert login(cl, "ed").status_code == 200
    return cl


def audits(s) -> int:
    s.expire_all()
    return s.scalar(select(func.count()).select_from(AuditLog))


def test_links(c, app_db):  # noqa: F811
    rows = c.get("/api/admin/links").json()
    assert set(rows[0]) == {"id", "code", "name_fa", "output", "inputs", "gas_m3", "elec_kwh",
                            "note"}
    body = {"inputs": [{"product": "billet", "tons_per_ton": 1.05}], "gas_m3": 40,
            "elec_kwh": 100, "note": "x"}
    r = c.put("/api/admin/links/billet_to_rebar", json=body)
    assert r.status_code == 200 and r.json()["inputs"] == body["inputs"]
    assert c.put("/api/admin/links/nope", json=body).status_code == 404
    bad = {**body, "inputs": [{"product": "rebar", "tons_per_ton": 1}]}
    assert c.put("/api/admin/links/billet_to_rebar", json=bad).status_code == 422
    assert audits(app_db) == 1


def test_tariff_write_invalidates_cache(c, app_db):  # noqa: F811
    def energy():
        m = c.get("/api/margins?method=norm&source=ime").json()
        lk = next(x for x in m["links"] if x["code"] == "billet_to_rebar")
        return lk["energy"][m["x"].index("1405/08")]
    before = energy()
    assert len(CACHE) > 0
    r = c.post("/api/admin/tariffs", json={"carrier": "gas", "ym": "1405/08",
                                           "rial_per_unit": 200_000, "note": "t"})
    assert r.status_code == 200
    t = r.json()
    assert set(t) == {"id", "carrier", "ym", "rial_per_unit", "note"} and t["ym"] == "1405/08"
    after = energy()
    assert after == pytest.approx(before + 35 * (200_000 - 131_870))
    # upsert on carrier + ym
    r2 = c.post("/api/admin/tariffs", json={"carrier": "gas", "ym": "1405/8",
                                            "rial_per_unit": 1, "note": None})
    assert r2.json()["id"] == t["id"]
    assert c.post("/api/admin/tariffs", json={"carrier": "oil", "ym": "1405/08",
                                              "rial_per_unit": 1}).status_code == 422
    assert c.delete(f"/api/admin/tariffs/{t['id']}").json() == {"ok": True}
    assert energy() == pytest.approx(before)
    assert audits(app_db) == 3


def test_official_ratios(c):
    body = {"product": "hrc", "ref_product": "slab", "min_pct": 110, "max_pct": 125,
            "from": "1405/06", "to": None, "note": "n"}
    r = c.post("/api/admin/official-ratios", json=body)
    assert r.status_code == 200, r.text
    row = r.json()
    assert {k: row[k] for k in body} == body
    assert any(x["id"] == row["id"] for x in c.get("/api/admin/official-ratios").json())
    bands = c.get("/api/ratios/ref?products=hrc").json()["bands"]
    assert bands and bands[0]["ref_product"] == "slab"
    assert c.post("/api/admin/official-ratios",
                  json={**body, "min_pct": 130}).status_code == 422
    assert c.delete(f"/api/admin/official-ratios/{row['id']}").json() == {"ok": True}


def test_mapping(c, app_db):  # noqa: F811
    app_db.add(ImeTrade(report_pk=99, gdate=__import__("datetime").date(2026, 11, 1),
                        jdate="1405/08/10", jyear=1405, jmonth=8, goods_name="ورق رنگی خاص",
                        category="9-9-9", price_avg=1.0, qty=1.0, currency="ریال"))
    app_db.commit()
    un = c.get("/api/admin/mapping/unmapped?source=ime").json()
    mine = [u for u in un if u["raw_name"] == "ورق رنگی خاص"]
    assert mine and set(mine[0]) == {"source", "raw_name", "category", "company", "count",
                                     "last_seen"}
    r = c.post("/api/admin/mapping/rules", json={
        "source": "ime", "category": "9-9-*", "pattern": "رنگی", "company": None,
        "product": "galvanized", "market": None, "is_benchmark": False, "priority": 50,
        "note": "t"})
    assert r.status_code == 200, r.text
    assert r.json()["mapped_rows"] >= 1
    rid = r.json()["id"]
    rules = c.get("/api/admin/mapping/rules?source=ime").json()
    assert set(rules[0]) == {"id", "source", "category", "pattern", "company", "product",
                             "market", "is_benchmark", "priority", "note"}
    assert c.post("/api/admin/mapping/rules", json={"source": "ime", "pattern": "([",
                                                    "product": "rebar"}).status_code == 422
    # field conditions (producer / contract / hall) are validated too
    assert c.post("/api/admin/mapping/rules", json={"source": "ime", "pattern": "x;contract=(",
                                                    "product": "rebar"}).status_code == 422
    r = c.post("/api/admin/mapping/rules", json={
        "source": "ime", "category": "9-9-*", "pattern": "رنگی;contract=^نقدی",
        "product": "galvanized", "is_benchmark": True, "priority": 60})
    assert r.status_code == 200 and r.json()["mapped_rows"] == 0  # the trade has no contract type
    assert c.delete(f"/api/admin/mapping/rules/{r.json()['id']}").status_code == 200
    assert c.delete(f"/api/admin/mapping/rules/{rid}").json()["mapped_rows"] >= 1
    assert isinstance(c.get("/api/admin/mapping/unmapped?source=codal").json(), list)


def _csv(text: str) -> dict:
    return {"file": ("data.csv", io.BytesIO(("﻿" + text).encode("utf-8")), "text/csv")}


def _xlsx(rows: list[list]) -> dict:
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return {"file": ("data.xlsx", buf,
                     "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}


def test_national_stats_flow(c, app_db):  # noqa: F811
    good = ("product,year,month,measure,cumulative_value,source_note\n"
            "billet,1404,1,production,100,a\nbillet,1404,2,production,250,a\n")
    r = c.post("/api/admin/national-stats/upload", files=_csv(good))
    assert r.json() == {"rows": 2, "errors": []}
    assert c.get("/api/balance?product=billet").json()["has_national"] is False  # draft only
    rows = c.get("/api/admin/national-stats?product=billet&year=1404").json()
    assert set(rows[0]) == {"id", "product", "year", "month", "measure", "cumulative_value",
                            "status", "source_note"}
    ids = [x["id"] for x in rows]
    assert c.post("/api/admin/national-stats/approve", json={"ids": ids}).json()["ok"] is True
    b = c.get("/api/balance?product=billet").json()  # cache dropped by the approval
    assert b["has_national"] is True and b["monthly"]["production"]["1404"][:2] == [100, 150]
    c.post("/api/admin/national-stats/unapprove", json={"ids": ids[:1]})
    assert c.get("/api/admin/national-stats").json()[0]["status"] == "draft"
    # JSON upsert resets to draft
    r = c.post("/api/admin/national-stats", json=[{"product": "billet", "year": 1404,
                                                   "month": 2, "measure": "production",
                                                   "cumulative_value": 260,
                                                   "source_note": None}])
    assert r.status_code == 200
    assert c.post("/api/admin/national-stats", json=[{"product": "x", "year": 1404, "month": 2,
                                                      "measure": "production",
                                                      "cumulative_value": 1}]).status_code == 422
    assert c.delete(f"/api/admin/national-stats/{ids[0]}").json() == {"ok": True}


def test_upload_rule_rejects_files_with_many_bad_rows(c, app_db):  # noqa: F811
    lines = ["product,year,month,measure,cumulative_value"]
    lines += [f"billet,1404,{m},production,{m * 10}" for m in range(1, 5)]
    lines += [f"billet,1404,13,production,{i}" for i in range(6)]  # 6 bad rows
    r = c.post("/api/admin/national-stats/upload", files=_csv("\n".join(lines))).json()
    assert r["rows"] == 0 and len(r["errors"]) == 7
    app_db.expire_all()
    assert app_db.scalar(select(func.count()).select_from(NationalStat)) == 0
    # up to 5 bad rows: good rows imported, bad rows reported
    lines = lines[:5] + ["billet,1404,13,production,1", "gold,1404,1,production,1"]
    r = c.post("/api/admin/national-stats/upload", files=_csv("\n".join(lines))).json()
    assert r["rows"] == 4 and len(r["errors"]) == 3 and "سطر 6" in r["errors"][1]
    bad = c.post("/api/admin/national-stats/upload",
                 files={"file": ("a.txt", io.BytesIO(b"x"), "text/plain")})
    assert bad.status_code == 400
    missing = c.post("/api/admin/national-stats/upload", files=_csv("product,year\nbillet,1"))
    assert missing.status_code == 400 and "measure" in missing.json()["detail"]


def test_prices_upload_xlsx_and_crud(c, app_db):  # noqa: F811
    rows = [["product", "source", "date", "price", "currency", "basis", "location", "note"],
            ["rebar", "bazaar", "1405/08/06", 1_100_000_000, "IRR", "inc_vat", "تهران", None],
            ["rebar", "global", "۱۴۰۵/۰۸/۰۶", 500, "USD", "ex_vat", None, "fob"]]
    r = c.post("/api/admin/prices/upload", files=_xlsx(rows))
    assert r.json() == {"rows": 2, "errors": []}
    lst = c.get("/api/admin/prices?source=bazaar").json()
    assert len(lst) == 1
    assert set(lst[0]) == {"id", "product", "source", "date", "price", "currency", "basis",
                           "location", "note"}
    assert lst[0]["date"] == "1405/08/06" and lst[0]["location"] == "تهران"
    s = c.get("/api/series/prices?products=rebar&source=bazaar").json()
    assert s["series"][0]["data"][-1] == pytest.approx(1_000_000_000)
    up = c.post("/api/admin/prices", json=[{**{k: lst[0][k] for k in (
        "product", "source", "date", "currency", "basis", "location")}, "price": 1_210_000_000}])
    assert up.status_code == 200
    app_db.expire_all()
    assert app_db.scalar(select(func.count()).select_from(PriceObs)) == 2  # upserted
    assert c.post("/api/admin/prices", json=[{"product": "rebar", "source": "bazaar",
                                              "date": "1405/13/01", "price": 1}]
                  ).status_code == 422
    assert c.delete(f"/api/admin/prices/{lst[0]['id']}").json() == {"ok": True}
    fr = {f["source"]: f for f in c.get("/api/meta").json()["freshness"]}
    assert fr["global"]["last_date"] == "1405/08/06"


def test_collector_runs_and_users(c, app_db):  # noqa: F811
    from datetime import UTC, datetime
    app_db.add(CollectorRun(collector="ime", window="1405/09/01-1405/09/14", status="ok", rows=3,
                            started_at=datetime(2026, 12, 5, tzinfo=UTC)))
    app_db.commit()
    runs = c.get("/api/admin/collector-runs?limit=5").json()
    assert set(runs[0]) >= {"collector", "window", "status", "rows", "error", "started_at",
                            "finished_at"}
    users = c.get("/api/admin/users").json()
    assert set(users[0]) == {"id", "username", "role", "active"}
    r = c.post("/api/admin/users", json={"username": "new.user", "password": "long-enough",
                                         "role": "viewer"})
    assert r.status_code == 200 and r.json()["role"] == "viewer"
    assert c.post("/api/admin/users", json={"username": "new.user", "password": "long-enough",
                                            "role": "viewer"}).status_code == 409
    assert c.post("/api/admin/users", json={"username": "x2", "password": "short",
                                            "role": "viewer"}).status_code == 422
    uid = r.json()["id"]
    u = c.put(f"/api/admin/users/{uid}", json={"role": "editor", "active": False})
    assert u.json() == {"id": uid, "username": "new.user", "role": "editor", "active": False}
    me = next(x for x in users if x["username"] == "ed")
    assert c.put(f"/api/admin/users/{me['id']}", json={"role": "viewer", "active": True}
                 ).status_code == 400
    app_db.expire_all()
    details = " ".join(a.detail or "" for a in app_db.scalars(select(AuditLog)))
    assert "long-enough" not in details
