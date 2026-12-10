"""Excel templates for the national-stats and prices uploads."""
from __future__ import annotations

import io

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_api_auth import app_db, login  # noqa: F401

from orechain.api import uploads
from orechain.api.app import create_app
from orechain.models import NationalStat, PriceObs, Product
from orechain.models.facts import CURRENCIES, NATIONAL_MEASURES, PRICE_BASES, PRICE_SOURCES

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CASES = [("national-stats", uploads.STAT_COLUMNS, "national-stats-template.xlsx",
          NATIONAL_MEASURES),
         ("prices", uploads.PRICE_COLUMNS, "prices-template.xlsx",
          PRICE_SOURCES + CURRENCIES + PRICE_BASES)]


def client(user: str) -> TestClient:
    c = TestClient(create_app(dev_no_auth=False, host="127.0.0.1"))
    assert login(c, user).status_code == 200
    return c


@pytest.mark.parametrize("kind,columns,filename,values", CASES)
def test_template(app_db, kind, columns, filename, values):  # noqa: F811
    c = client("ed")
    r = c.get(f"/api/admin/{kind}/template")
    assert r.status_code == 200
    assert r.headers["content-type"] == XLSX
    assert r.headers["content-disposition"] == f'attachment; filename="{filename}"'
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    data, guide = wb.worksheets
    rows = list(data.iter_rows(values_only=True))
    assert rows == [tuple(columns)]  # header only, exactly the parser's columns
    assert guide.sheet_view.rightToLeft is True
    text = [v for row in guide.iter_rows(values_only=True) for v in row if v is not None]
    for col in columns:
        assert col in text
    for v in values:
        assert v in text
    for code, name in app_db.execute(select(Product.code, Product.name_fa)):
        assert code in text and name in text

    up = c.post(f"/api/admin/{kind}/upload",
                files={"file": (filename, io.BytesIO(r.content), XLSX)})
    assert up.status_code == 200 and up.json() == {"rows": 0, "errors": []}
    app_db.expire_all()
    assert app_db.scalar(select(func.count()).select_from(NationalStat)) == 0
    assert app_db.scalar(select(func.count()).select_from(PriceObs)) == 0


def test_filled_template_imports(app_db):  # noqa: F811
    c = client("ed")
    wb = openpyxl.load_workbook(io.BytesIO(c.get("/api/admin/prices/template").content))
    wb["data"].append(["rebar", "bazaar", "1405/08/06", 1_100_000_000, "IRR", "inc_vat",
                       "تهران", None])
    buf = io.BytesIO()
    wb.save(buf)
    up = c.post("/api/admin/prices/upload", files={"file": ("p.xlsx", buf.getvalue(), XLSX)})
    assert up.json() == {"rows": 1, "errors": []}


@pytest.mark.parametrize("kind", ["national-stats", "prices"])
def test_template_needs_editor(app_db, kind):  # noqa: F811
    assert client("vi").get(f"/api/admin/{kind}/template").status_code == 403
    anon = TestClient(create_app(dev_no_auth=False, host="127.0.0.1"))
    assert anon.get(f"/api/admin/{kind}/template").status_code == 401


def test_header_only_csv_and_missing_columns(app_db):  # noqa: F811
    c = client("ed")
    head = ",".join(uploads.STAT_COLUMNS)
    r = c.post("/api/admin/national-stats/upload",
               files={"file": ("a.csv", io.BytesIO(head.encode()), "text/csv")})
    assert r.json() == {"rows": 0, "errors": []}
    r = c.post("/api/admin/national-stats/upload",
               files={"file": ("a.csv", io.BytesIO(b"product,year\n"), "text/csv")})
    assert r.status_code == 400 and "measure" in r.json()["detail"]
