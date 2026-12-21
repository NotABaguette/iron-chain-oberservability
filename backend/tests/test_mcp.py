"""MCP server: JSON-RPC dispatcher, tools (equal to the /api responses), read-only SQL,
HTTP transport with API tokens, stdio transport, token CLI and the api_token migration."""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_api_auth import app_db, login  # noqa: F401  (fixture re-export)

import orechain
from orechain.api.app import create_app
from orechain.api.deps import CurrentUser
from orechain.api.routes_data import GRAINS, METHODS, REFS, SOURCES, UNITS
from orechain.cli import build_parser, main
from orechain.core import db
from orechain.core.db import session_scope
from orechain.mcp import protocol, tools
from orechain.mcp import sql as mcp_sql
from orechain.mcp.tokens import create_token, hash_token, verify_token
from orechain.models import ApiToken, AuditLog, Base, ImeTrade, Product, User

USER = CurrentUser(1, "ed", "editor")
PERSIAN = range(0x0600, 0x0700)
TOOL_NAMES = {"get_catalog", "get_overview", "get_price_series", "get_fx", "get_margins",
              "get_ratios_to_billet", "get_ratio_matrix", "get_ratio_pair", "get_balance",
              "get_codal_billet", "get_codal_company", "list_codal_letters",
              "get_opportunities", "describe_database", "query_database"}
TOOL_NAMES |= {"get_data_quality", "get_provenance", "get_global_series"}


def rpc(method: str, params: dict | None = None, id_: int | str = 1) -> dict:
    msg: dict = {"jsonrpc": "2.0", "id": id_, "method": method}
    if params is not None:
        msg["params"] = params
    return protocol.handle(msg, USER)


def call(name: str, args: dict | None = None) -> dict:
    r = rpc("tools/call", {"name": name, "arguments": args or {}})
    assert "result" in r, r
    res = r["result"]
    assert isinstance(res["isError"], bool) and res["content"][0]["type"] == "text"
    if not res["isError"]:
        assert json.loads(res["content"][0]["text"]) == res["structuredContent"]
        assert isinstance(res["structuredContent"], dict)
    return res


def err_text(res: dict) -> str:
    assert res["isError"] is True, res
    return res["content"][0]["text"]


def has_persian(text: str) -> bool:
    return any(ord(ch) in PERSIAN for ch in text)


# --- protocol ----------------------------------------------------------------------------

@pytest.mark.parametrize("version", protocol.SUPPORTED_VERSIONS)
def test_initialize_echoes_supported_version(version):
    r = rpc("initialize", {"protocolVersion": version, "capabilities": {},
                           "clientInfo": {"name": "t", "version": "1"}}, 7)
    assert r["id"] == 7 and r["jsonrpc"] == "2.0"
    res = r["result"]
    assert res["protocolVersion"] == version
    assert res["capabilities"] == {"tools": {"listChanged": False}}
    assert res["serverInfo"] == {"name": "orechain", "version": orechain.__version__}
    for word in ("get_catalog", "codal_domestic", "query_database", "Jalali", "rial per ton"):
        assert word in res["instructions"]


@pytest.mark.parametrize("params", [{"protocolVersion": "2099-01-01"}, {"protocolVersion": 5},
                                    {}, None])
def test_initialize_unknown_version_gets_newest(params):
    assert rpc("initialize", params)["result"]["protocolVersion"] == "2025-11-25"


@pytest.mark.parametrize("method", ["server/discover", "resources/list", "prompts/list",
                                    "logging/setLevel", "nope"])
def test_unknown_method(method):
    r = rpc(method, {}, "abc")
    assert r["id"] == "abc" and r["error"]["code"] == -32601 and "result" not in r


def test_notifications_and_ping():
    assert protocol.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}, USER) is None
    assert protocol.handle({"jsonrpc": "2.0", "method": "notifications/cancelled",
                            "params": {"requestId": 1}}, USER) is None
    # a response sent by the client is not answered either
    assert protocol.handle({"jsonrpc": "2.0", "id": 4, "result": {}}, USER) is None
    assert rpc("ping") == {"jsonrpc": "2.0", "id": 1, "result": {}}


@pytest.mark.parametrize("msg,expected_id", [
    ({"jsonrpc": "1.0", "id": 5, "method": "ping"}, 5),
    ({"id": 5, "method": "ping"}, 5),
    ({"jsonrpc": "2.0", "id": 5}, 5),
    ({"jsonrpc": "2.0", "id": 5, "method": 3}, 5),
    ({"jsonrpc": "2.0", "id": None, "method": "ping"}, None),
    ({"jsonrpc": "2.0", "id": True, "method": "ping"}, None),
    ({"jsonrpc": "2.0", "id": {"a": 1}, "method": "ping"}, None),
    ({"method": "notifications/initialized"}, None),
])
def test_invalid_request(msg, expected_id):
    r = protocol.handle(msg, USER)
    assert r["error"]["code"] == -32600 and r["id"] == expected_id


def test_batches_and_non_objects_are_invalid():
    batch = [{"jsonrpc": "2.0", "id": 1, "method": "ping"}]
    for body in (batch, [], "ping", 3, None):
        r = protocol.handle_parsed(body, USER)
        assert r["error"]["code"] == -32600 and r["id"] is None
    assert protocol.handle_parsed({"jsonrpc": "2.0", "id": 2, "method": "ping"},
                                  USER)["result"] == {}


def test_bad_params_and_unknown_tool():
    assert protocol.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                            "params": [1]}, USER)["error"]["code"] == -32602
    assert rpc("tools/call", {"name": "drop_everything"})["error"]["code"] == -32602
    assert rpc("tools/call", {})["error"]["code"] == -32602
    assert rpc("tools/call", {"name": 3})["error"]["code"] == -32602


def test_tools_list():
    tl = rpc("tools/list")["result"]["tools"]
    assert {t["name"] for t in tl} == TOOL_NAMES and len(tl) == len(TOOL_NAMES)
    for t in tl:
        assert t["name"] and t["title"] and len(t["description"]) > 40
        schema = t["inputSchema"]
        assert schema["type"] == "object" and schema["additionalProperties"] is False
        assert isinstance(schema["properties"], dict)
        assert set(schema.get("required", [])) <= set(schema["properties"])
        assert t["annotations"] == {"readOnlyHint": True, "openWorldHint": False}
    props = {t["name"]: t["inputSchema"]["properties"] for t in tl}
    assert props["get_overview"]["source"]["enum"] == list(SOURCES)
    assert props["get_overview"]["ref"]["enum"] == list(REFS)
    assert props["get_margins"]["method"]["enum"] == list(METHODS)
    assert props["get_margins"]["unit"]["enum"] == list(UNITS)
    assert props["get_fx"]["grain"]["enum"] == list(GRAINS)
    assert set(props["get_price_series"]) == {"products", "source", "unit", "grain",
                                              "from_month", "to_month", "settlement"}
    assert props["get_price_series"]["settlement"]["enum"] == [
        "headline", "cash", "credit", "split"]
    json.dumps(tl, allow_nan=False)


# --- tools vs /api -----------------------------------------------------------------------

@pytest.fixture
def api(app_db):  # noqa: F811
    cl = TestClient(create_app(dev_no_auth=False, host="127.0.0.1"))
    assert login(cl, "vi").status_code == 200
    return cl


API_CASES = [
    ("get_catalog", {}, "/api/meta"),
    ("get_overview", {}, "/api/overview"),
    ("get_overview", {"source": "codal", "ref": "codal_blend", "method": "actual",
                      "unit": "usd"},
     "/api/overview?source=codal&ref=codal_blend&method=actual&unit=usd"),
    ("get_overview", {"source": "bazaar", "ref": "ime_billet"},
     "/api/overview?source=bazaar&ref=ime_billet"),
    ("get_price_series", {}, "/api/series/prices"),
    ("get_price_series", {"products": ["billet", "rebar"], "unit": "usd"},
     "/api/series/prices?products=billet,rebar&unit=usd"),
    ("get_price_series", {"products": "billet,rebar", "source": "ime", "grain": "day",
                          "from_month": "1405/08"},
     "/api/series/prices?products=billet,rebar&source=ime&grain=day&from=1405/08"),
    ("get_price_series", {"products": ["billet"], "source": "codal", "to_month": "1405/08"},
     "/api/series/prices?products=billet&source=codal&to=1405/08"),
    ("get_fx", {}, "/api/fx"),
    ("get_fx", {"grain": "day", "from_month": "1405/08", "to_month": "1405/08"},
     "/api/fx?grain=day&from=1405/08&to=1405/08"),
    ("get_margins", {}, "/api/margins"),
    ("get_margins", {"method": "actual", "unit": "usd", "source": "ime",
                     "from_month": "1405/07"},
     "/api/margins?method=actual&unit=usd&source=ime&from=1405/07"),
    ("get_ratios_to_billet", {}, "/api/ratios/ref"),
    ("get_ratios_to_billet", {"source": "ime", "ref": "codal_export",
                              "products": ["pellet", "billet"]},
     "/api/ratios/ref?source=ime&ref=codal_export&products=pellet,billet"),
    ("get_ratio_matrix", {}, "/api/ratios/matrix"),
    ("get_ratio_matrix", {"month": "1405/08", "source": "ime"},
     "/api/ratios/matrix?ym=1405/08&source=ime"),
    ("get_ratio_pair", {"a": "rebar", "b": "billet", "source_b": "codal"},
     "/api/ratios/pair?a=rebar&b=billet&source_b=codal"),
    ("get_balance", {"product": "billet"}, "/api/balance?product=billet"),
    ("get_codal_billet", {}, "/api/codal/billet"),
    ("get_codal_billet", {"from_month": "1405/08", "to_month": "1405/08"},
     "/api/codal/billet?from=1405/08&to=1405/08"),
    ("get_codal_company", {"ticker": "فخوز"}, "/api/codal/company?ticker=فخوز"),
    ("list_codal_letters", {}, "/api/codal/letters"),
    ("list_codal_letters", {"ticker": "فخوز", "status": "parsed"},
     "/api/codal/letters?ticker=فخوز&status=parsed"),
    ("get_provenance", {"kind": "price", "product": "billet", "ym": "1405/08"},
     "/api/provenance?kind=price&product=billet&ym=1405/08"),
    ("get_provenance", {"kind": "fx", "fx": "free", "day": "1405/08/05"},
     "/api/provenance?kind=fx&fx=free&day=1405/08/05"),
    ("get_provenance", {"kind": "codal", "ticker": "فخوز", "ym": "1405/08", "product": "billet",
                        "market": "blend"},
     "/api/provenance?kind=codal&ticker=فخوز&ym=1405/08&product=billet&market=blend"),
    ("get_provenance", {"kind": "ratio", "product": "rebar", "ref": "codal_domestic",
                        "ym": "1405/08"},
     "/api/provenance?kind=ratio&product=rebar&ref=codal_domestic&ym=1405/08"),
    ("get_provenance", {"kind": "margin", "link": "billet_to_rebar", "ym": "1405/08",
                        "metric": "spread"},
     "/api/provenance?kind=margin&link=billet_to_rebar&ym=1405/08&metric=spread"),
]


@pytest.mark.parametrize("name,args,path", API_CASES)
def test_tool_equals_api(api, name, args, path):
    r = api.get(path)
    assert r.status_code == 200, r.text
    expected = r.json()
    if isinstance(expected, list):
        expected = {"items": expected}
    res = call(name, args)
    assert res["isError"] is False
    assert res["structuredContent"] == expected


def test_data_quality_tool_equals_api(api, monkeypatch):
    from orechain.metrics import quality
    monkeypatch.setattr(quality, "_now", lambda: datetime(2026, 12, 6, 15, 0, tzinfo=UTC))
    r = api.get("/api/quality")
    assert r.status_code == 200, r.text
    res = call("get_data_quality")
    assert res["isError"] is False and res["structuredContent"] == r.json()
    assert err_text(call("get_data_quality", {"x": 1}))
    assert err_text(call("get_provenance", {}))  # kind is required


def test_tools_see_the_data(app_db):  # noqa: F811
    rows = call("get_codal_billet", {"from_month": "1405/08"})["structuredContent"]["rows"]
    assert rows[-1]["domestic_rate"] == 821_402_507
    series = call("get_price_series", {"products": ["billet"], "from_month": "1405/08",
                                       "to_month": "1405/08"})["structuredContent"]["series"]
    assert series[0]["data"] == [875_000_000]
    assert call("list_codal_letters", {"ticker": "فخوز"})["structuredContent"]["items"]


ERROR_CASES = [
    ("get_price_series", {"products": ["gold"]}, "/api/series/prices?products=gold"),
    ("get_price_series", {"from_month": "1405/13"}, "/api/series/prices?from=1405/13"),
    ("get_overview", {"source": "nasdaq"}, "/api/overview?source=nasdaq"),
    ("get_overview", {"unit": "eur"}, "/api/overview?unit=eur"),
    ("get_ratio_matrix", {"month": "abc"}, "/api/ratios/matrix?ym=abc"),
    ("get_balance", {}, "/api/balance"),
    ("get_balance", {"product": "gold"}, "/api/balance?product=gold"),
    ("get_margins", {"from_month": "1405/08", "to_month": "1405/01"},
     "/api/margins?from=1405/08&to=1405/01"),
    ("get_margins", {"method": "magic"}, "/api/margins?method=magic"),
    ("get_ratio_pair", {"a": "rebar"}, "/api/ratios/pair?a=rebar"),
    ("get_ratios_to_billet", {"ref": "gold"}, "/api/ratios/ref?ref=gold"),
    ("get_fx", {"grain": "week"}, "/api/fx?grain=week"),
    ("get_codal_company", {"ticker": "XYZ"}, "/api/codal/company?ticker=XYZ"),
    ("get_codal_company", {}, "/api/codal/company"),
    ("list_codal_letters", {"status": "done"}, "/api/codal/letters?status=done"),
    ("get_provenance", {"kind": "price", "product": "billet"},
     "/api/provenance?kind=price&product=billet"),
    ("get_provenance", {"kind": "price", "product": "scrap", "ym": "1405/08"},
     "/api/provenance?kind=price&product=scrap&ym=1405/08"),
    ("get_provenance", {"kind": "ratio", "product": "rebar", "ym": "1405/08"},
     "/api/provenance?kind=ratio&product=rebar&ym=1405/08"),
    ("get_provenance", {"kind": "codal", "ticker": "XYZ", "ym": "1405/08"},
     "/api/provenance?kind=codal&ticker=XYZ&ym=1405/08"),
]


@pytest.mark.parametrize("name,args,path", ERROR_CASES)
def test_validation_errors_are_the_api_messages(api, name, args, path):
    r = api.get(path)
    assert r.status_code in (404, 422), r.text
    text = err_text(call(name, args))
    assert text == r.json()["detail"] and has_persian(text)


@pytest.mark.parametrize("name,args", [
    ("get_fx", {"bogus": 1}),
    ("get_catalog", {"x": 1}),
    ("get_price_series", {"products": 5}),
    ("get_price_series", {"products": ["billet", 3]}),
    ("get_overview", {"source": 1}),
    ("get_codal_company", {"ticker": ["فخوز"]}),
    ("query_database", {}),
    ("query_database", {"sql": 1}),
    ("query_database", {"sql": "SELECT 1", "max_rows": "10"}),
    ("query_database", {"sql": "SELECT 1", "max_rows": True}),
    ("query_database", {"sql": "SELECT 1", "max_rows": 0}),
])
def test_argument_errors_are_tool_errors(app_db, name, args):  # noqa: F811
    text = err_text(call(name, args))
    assert text


def test_arguments_must_be_an_object(app_db):  # noqa: F811
    r = rpc("tools/call", {"name": "get_fx", "arguments": [1]})
    assert r["result"]["isError"] is True


def test_null_arguments_mean_defaults(app_db):  # noqa: F811
    a = call("get_overview", {"source": None, "unit": None})
    assert a["structuredContent"]["unit"] == "rial"


def test_unexpected_exception_is_logged_not_leaked(app_db, monkeypatch, caplog):  # noqa: F811
    def boom(*a, **k):
        raise RuntimeError("secret-detail-123")
    monkeypatch.setattr(tools.fx, "fx_series", boom)
    with caplog.at_level("ERROR", logger="orechain.mcp"):
        text = err_text(call("get_fx"))
    assert "secret-detail-123" not in text and "get_fx" in text
    assert "secret-detail-123" in caplog.text and "Traceback" in caplog.text


def test_values_are_valid_json(monkeypatch):
    weird = {"x": ["1405/08"], "nan": float("nan"), "inf": np.float64("inf"),
             "np": [np.int64(3), np.float64(2.5), np.bool_(True)], "day": date(2026, 12, 11),
             "tuple": (1, 2), "keys": {1: "a"}}
    monkeypatch.setattr(tools.fx, "fx_series", lambda *a, **k: weird)
    res = call("get_fx")
    text = res["content"][0]["text"]
    assert "NaN" not in text and "Infinity" not in text and "\n" not in text
    assert res["structuredContent"] == {"x": ["1405/08"], "nan": None, "inf": None,
                                        "np": [3, 2.5, True], "day": "2026-12-11",
                                        "tuple": [1, 2], "keys": {"1": "a"}}
    line = protocol.encode(protocol.jsonable(rpc("tools/call", {"name": "get_fx"})))
    assert "\n" not in line and json.loads(line)["result"]["structuredContent"]["nan"] is None


def test_large_results(app_db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(protocol, "MAX_TEXT_CHARS", 500)
    # a dict of series cannot be cut: error telling Claude to narrow the request
    text = err_text(call("get_price_series", {"grain": "day"}))
    assert "too large" in text and "from_month" in text
    # lists are cut to fit, with a note
    monkeypatch.setattr(protocol, "MAX_TEXT_CHARS", 3000)
    letters = [{"tracing_no": i, "title": "گزارش " * 5} for i in range(300)]
    monkeypatch.setattr(tools.m_codal, "letters", lambda *a, **k: letters)
    res = call("list_codal_letters")
    sc = res["structuredContent"]
    assert sc["truncated"] is True and 0 < len(sc["items"]) < 300 and "300" in sc["note"]
    assert sc["items"] == letters[:len(sc["items"])]
    assert len(res["content"][0]["text"]) <= 3000
    # SQL rows too
    q = ("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 1000) "
         "SELECT x, 'abcdefghij' AS pad FROM c")
    res = call("query_database", {"sql": q, "max_rows": 2000})
    sc = res["structuredContent"]
    assert sc["truncated"] is True and sc["row_count"] == len(sc["rows"]) < 1000
    assert sc["rows"][0] == [1, "abcdefghij"] and "note" in sc
    assert len(res["content"][0]["text"]) <= 3000


def test_describe_database(app_db):  # noqa: F811
    d = call("describe_database")["structuredContent"]
    names = {t["name"] for t in d["tables"]}
    assert names == {t.name for t in Base.metadata.sorted_tables} - {"users", "audit_log",
                                                                       "api_token"}
    assert set(d["not_accessible"]) == {"users", "audit_log", "api_token"}
    assert all(t["note"] for t in d["tables"]), [t["name"] for t in d["tables"] if not t["note"]]
    ime = next(t for t in d["tables"] if t["name"] == "ime_trade")
    cols = {c["name"]: c for c in ime["columns"]}
    assert cols["price_avg"]["type"] == "FLOAT" and cols["price_avg"]["nullable"] is True
    assert cols["product_id"]["foreign_key"] == "product.id"
    assert cols["id"]["primary_key"] is True and "rial per ton" in ime["note"]
    assert ["report_pk"] in ime["unique"]
    letter = next(t for t in d["tables"] if t["name"] == "codal_letter")
    assert any("parse_status IN" in c for c in letter["checks"])
    assert "password" not in json.dumps(d)


# --- query_database ----------------------------------------------------------------------

def sql_ok(q: str, **kw) -> dict:
    res = call("query_database", {"sql": q, **kw})
    assert res["isError"] is False, res["content"][0]["text"]
    return res["structuredContent"]


def test_query_select(app_db):  # noqa: F811
    r = sql_ok("SELECT code, name_fa FROM product WHERE code = 'billet'")
    assert r == {"columns": ["code", "name_fa"], "rows": [["billet", "شمش (بیلت/بلوم)"]],
                 "row_count": 1, "truncated": False}
    n = app_db.scalar(select(func.count()).select_from(Product))
    assert sql_ok("SELECT count(*) AS n FROM product")["rows"] == [[n]]
    r = sql_ok("SELECT p.code, count(t.id) FROM ime_trade t JOIN product p ON p.id = t.product_id "
               "WHERE t.is_benchmark = 1 GROUP BY p.code ORDER BY p.code")
    expected = app_db.execute(
        select(Product.code, func.count(ImeTrade.id))
        .join(Product, Product.id == ImeTrade.product_id).where(ImeTrade.is_benchmark.is_(True))
        .group_by(Product.code).order_by(Product.code)).all()
    assert r["rows"] == [list(e) for e in expected] and ["billet", 6] in r["rows"]


def test_query_max_rows(app_db, monkeypatch):  # noqa: F811
    n = app_db.scalar(select(func.count()).select_from(Product))
    r = sql_ok("SELECT code FROM product ORDER BY sort_order", max_rows=3)
    assert r["row_count"] == 3 and len(r["rows"]) == 3 and r["truncated"] is True
    r = sql_ok("SELECT code FROM product", max_rows=n)
    assert r["row_count"] == n and r["truncated"] is False
    assert sql_ok("SELECT code FROM product")["row_count"] == n  # default 500
    monkeypatch.setattr(mcp_sql, "MAX_ROWS_CAP", 5)
    r = sql_ok("SELECT code FROM product", max_rows=100)
    assert r["row_count"] == 5 and r["truncated"] is True


def test_query_comments_and_literals(app_db):  # noqa: F811
    assert sql_ok("SELECT 1; -- done")["rows"] == [[1]]
    assert sql_ok("/* lead */ SELECT 1 /* c */;  /* trailing */\n-- x\n")["rows"] == [[1]]
    assert sql_ok("SELECT ';' AS semi, 'it''s; fine' AS q")["rows"] == [[";", "it's; fine"]]
    assert sql_ok('SELECT "code" FROM product WHERE code = \'billet\' -- no semicolon'
                  )["rows"] == [["billet"]]
    assert sql_ok("VALUES (1, 2)")["rows"] == [[1, 2]]
    r = sql_ok("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 5) "
               "SELECT x FROM c")
    assert r["rows"] == [[1], [2], [3], [4], [5]]
    assert sql_ok("SELECT max(id) OVER () FROM product LIMIT 1")["row_count"] == 1
    assert sql_ok("SELECT value FROM json_each('[1,2]')")["rows"] == [[1], [2]]
    assert sql_ok("SELECT x'00ff' AS b, randomblob(100) AS big")["rows"] == [
        ["00ff", "<blob, 100 bytes>"]]


@pytest.mark.parametrize("q", [
    "SELECT * FROM users",
    "SELECT * FROM main.users",
    'SELECT * FROM "USERS"',
    "SELECT count(*) FROM users",
    "SELECT 1 FROM audit_log",
    "SELECT rowid FROM users",
    "SELECT (SELECT username FROM users LIMIT 1)",
    "SELECT EXISTS (SELECT 1 FROM api_token)",
    "SELECT code FROM product WHERE id IN (SELECT user_id FROM api_token)",
    "WITH x AS (SELECT * FROM audit_log) SELECT * FROM x",
    "SELECT code FROM product UNION SELECT username FROM users",
    "SELECT p.code FROM product p JOIN users u ON u.id = p.id",
])
def test_query_hidden_tables_refused(app_db, q):  # noqa: F811
    text = err_text(call("query_database", {"sql": q}))
    assert "not authorized" in text or "prohibited" in text


@pytest.mark.parametrize("q", [
    "INSERT INTO product (code, name_fa, stage, sort_order, unit) VALUES ('x', 'x', 'ore', 1, 't')",
    "UPDATE product SET name_fa = 'x'",
    "DELETE FROM product",
    "REPLACE INTO product (id, code) VALUES (1, 'x')",
    "ATTACH DATABASE ':memory:' AS x",
    "DETACH DATABASE main",
    "PRAGMA table_info(product)",
    "PRAGMA query_only=OFF",
    "CREATE TABLE x (a)",
    "CREATE TEMP VIEW v AS SELECT 1",
    "DROP TABLE product",
    "ALTER TABLE product ADD COLUMN x",
    "BEGIN",
    "VACUUM",
    "REINDEX",
    "ANALYZE",
    "EXPLAIN SELECT 1",
    "WITH x AS (SELECT 1) INSERT INTO product (code) SELECT 'y' FROM x",
    "WITH x AS (SELECT 1) DELETE FROM product",
    "SELECT * FROM pragma_table_info('product')",
    "SELECT load_extension('x')",
    "",
    "   -- only a comment",
])
def test_query_writes_and_other_statements_refused(app_db, q):  # noqa: F811
    before = app_db.scalar(select(func.count()).select_from(Product))
    err_text(call("query_database", {"sql": q}))
    app_db.expire_all()
    assert app_db.scalar(select(func.count()).select_from(Product)) == before
    assert app_db.scalar(select(func.count()).select_from(User)) == 3


@pytest.mark.parametrize("q", ["SELECT 1; SELECT 2", "SELECT 1; DROP TABLE x",
                               "SELECT 1;;", "SELECT 1; -- c\nSELECT 2",
                               "SELECT ';'; DELETE FROM product"])
def test_query_one_statement_only(app_db, q):  # noqa: F811
    assert "one SQL statement" in err_text(call("query_database", {"sql": q}))


def test_query_reads_only_app_tables(app_db):  # noqa: F811
    # allowlist: tables outside the app's models (alembic's, SQLite's virtual tables such as
    # dbstat or sqlite_dbpage when a build has them) cannot be read, only counted
    import sqlite3
    probe = sqlite3.connect(":memory:")
    try:
        probe.execute("SELECT name FROM dbstat LIMIT 1")
        has_dbstat = True
    except sqlite3.Error:
        has_dbstat = False
    finally:
        probe.close()
    if has_dbstat:
        assert "prohibited" in err_text(call("query_database",
                                             {"sql": "SELECT name, path FROM dbstat"}))
    assert sql_ok("WITH t AS (SELECT code FROM product) SELECT count(*) FROM t")["rows"][0][0] > 0
    assert "not authorized" in err_text(call("query_database",
                                             {"sql": "SELECT count(*) FROM users"}))


def test_query_timeout(app_db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mcp_sql, "TIMEOUT_SECONDS", 0.2)
    t0 = time.monotonic()
    text = err_text(call("query_database", {
        "sql": "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) "
               "SELECT count(*) FROM c"}))
    assert "stopped after" in text and time.monotonic() - t0 < 10
    assert sql_ok("SELECT 1")["rows"] == [[1]]  # the next query is fine


def test_query_syntax_error(app_db):  # noqa: F811
    text = err_text(call("query_database", {"sql": "SELECT FROM WHERE"}))
    assert text.startswith("SQLite error:") and "describe_database" in text
    assert "no such table" in err_text(call("query_database", {"sql": "SELECT * FROM nope"}))


def test_query_needs_sqlite(app_db, monkeypatch):  # noqa: F811
    class FakeSettings:
        database_url = "postgresql+psycopg://orechain:s3cretpw@db.example/orechain"
    monkeypatch.setattr(mcp_sql, "get_settings", lambda: FakeSettings())
    text = err_text(call("query_database", {"sql": "SELECT 1"}))
    assert "SQLite" in text and "s3cretpw" not in text and "db.example" not in text


# --- HTTP --------------------------------------------------------------------------------

INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                   "clientInfo": {"name": "test", "version": "0"}}}
CATALOG = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
           "params": {"name": "get_catalog", "arguments": {}}}


@pytest.fixture
def toks(app_db):  # noqa: F811
    s = app_db
    ed = s.scalar(select(User).where(User.username == "ed"))
    off = s.scalar(select(User).where(User.username == "off"))
    good_row, good = create_token(s, ed, "mac")
    old_row, revoked = create_token(s, ed, "old")
    old_row.revoked_at = datetime.now(UTC)
    _, inactive = create_token(s, off, "off")
    s.commit()
    return {"good": good, "good_id": good_row.id, "revoked": revoked, "inactive": inactive}


def mc(dev: bool = False, **kw) -> TestClient:
    return TestClient(create_app(dev_no_auth=dev, host="127.0.0.1", **kw))


def bearer(token: str, **extra) -> dict:
    return {"Authorization": f"Bearer {token}", **extra}


def test_http_needs_a_valid_token(toks):
    c = mc()
    cases = [{}, {"Authorization": "Bearer"}, {"Authorization": "Basic " + toks["good"]},
             bearer("orc_wrong"), bearer(toks["revoked"]), bearer(toks["inactive"])]
    for headers in cases:
        r = c.post("/mcp", json=INIT, headers=headers)
        assert r.status_code == 401, headers
        assert r.headers["www-authenticate"] == "Bearer"
        assert isinstance(r.json()["detail"], str) and has_persian(r.json()["detail"])


def test_http_session_cookie_is_not_enough(toks):
    c = mc()
    assert login(c, "ed").status_code == 200
    assert c.get("/api/me").status_code == 200
    assert c.post("/mcp", json=INIT).status_code == 401


def test_http_valid_token(toks, app_db):  # noqa: F811
    c = mc()
    row = app_db.get(ApiToken, toks["good_id"])
    assert row.last_used_at is None
    r = c.post("/mcp", json=INIT, headers=bearer(toks["good"]))
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    assert "mcp-session-id" not in r.headers
    assert r.json()["result"]["protocolVersion"] == "2025-11-25"
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 9, "method": "tools/list"},
               headers=bearer(toks["good"], **{"MCP-Protocol-Version": "2025-11-25"}))
    assert {t["name"] for t in r.json()["result"]["tools"]} == TOOL_NAMES
    r = c.post("/mcp", json=CATALOG, headers=bearer(toks["good"],
                                                    **{"MCP-Protocol-Version": "1999-01-01"}))
    assert r.status_code == 200
    res = r.json()["result"]
    assert res["isError"] is False and res["structuredContent"]["products"]
    app_db.expire_all()
    assert app_db.get(ApiToken, toks["good_id"]).last_used_at is not None
    # a tool error is still HTTP 200
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                             "params": {"name": "query_database",
                                        "arguments": {"sql": "SELECT * FROM users"}}},
               headers=bearer(toks["good"]))
    assert r.status_code == 200 and r.json()["result"]["isError"] is True


def test_http_origin(toks):
    c = mc()
    for origin, status in [("https://evil.example", 403), ("null", 403),
                           ("http://testserver", 200), ("https://testserver:8443", 200),
                           ("http://localhost:6274", 200), ("http://127.0.0.1", 200)]:
        r = c.post("/mcp", json=INIT, headers=bearer(toks["good"], Origin=origin))
        assert r.status_code == status, origin
    assert c.post("/mcp", json=INIT, headers=bearer(toks["good"])).status_code == 200


def test_http_methods(toks, tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>app</html>", encoding="utf-8")
    c = mc(dist_dir=dist)
    for method in ("get", "delete"):
        r = getattr(c, method)("/mcp", headers=bearer(toks["good"]))
        assert r.status_code == 405 and r.headers["allow"] == "POST"
        assert "app" not in r.text
    assert c.put("/mcp", headers=bearer(toks["good"])).status_code == 405
    assert c.get("/").text == "<html>app</html>"
    # OAuth discovery after a 401 must find nothing, not the app's index.html
    for path in ("/.well-known/oauth-protected-resource/mcp",
                 "/.well-known/oauth-authorization-server", "/.well-known"):
        r = c.get(path)
        assert r.status_code == 404 and "app" not in r.text, path


def test_http_notification_and_bad_bodies(toks):
    c = mc()
    h = bearer(toks["good"])
    r = c.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=h)
    assert r.status_code == 202 and r.content == b""
    for body in (b"{not json", b"", b"\xff\xfe\x00"):
        r = c.post("/mcp", content=body, headers={**h, "Content-Type": "application/json"})
        assert r.status_code == 400
        assert r.json()["error"]["code"] == -32700 and r.json()["id"] is None
    r = c.post("/mcp", json=[INIT], headers=h)
    assert r.status_code == 200 and r.json()["error"]["code"] == -32600
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 4, "method": "server/discover"}, headers=h)
    assert r.status_code == 200 and r.json()["error"]["code"] == -32601


def test_http_dev_no_auth(app_db):  # noqa: F811
    r = mc(dev=True).post("/mcp", json=CATALOG)
    assert r.status_code == 200 and r.json()["result"]["isError"] is False


def test_verify_token_touch_interval(toks, app_db):  # noqa: F811
    row = app_db.get(ApiToken, toks["good_id"])
    recent = datetime.now(UTC) - timedelta(seconds=10)
    row.last_used_at = recent
    app_db.commit()
    assert verify_token(app_db, toks["good"]).username == "ed"
    app_db.expire_all()
    assert app_db.get(ApiToken, toks["good_id"]).last_used_at.replace(tzinfo=UTC) == recent
    old = datetime.now(UTC) - timedelta(minutes=5)
    app_db.get(ApiToken, toks["good_id"]).last_used_at = old
    app_db.commit()
    verify_token(app_db, toks["good"])
    app_db.expire_all()
    assert app_db.get(ApiToken, toks["good_id"]).last_used_at.replace(tzinfo=UTC) > old
    assert verify_token(app_db, "") is None and verify_token(app_db, None) is None
    stored = app_db.scalars(select(ApiToken.token_hash)).all()
    assert hash_token(toks["good"]) in stored and toks["good"] not in stored


# --- stdio -------------------------------------------------------------------------------

BACKEND_DIR = Path(orechain.__file__).resolve().parents[1]


@pytest.fixture
def stdio_db(seeded_session):
    seeded_session.add_all([
        User(username="vi", password_hash="x", role="viewer", active=True),
        User(username="old", password_hash="x", role="editor", active=False),
        User(username="ed", password_hash="x", role="editor", active=True)])
    seeded_session.commit()
    return seeded_session


def mcp_process(*args: str) -> subprocess.Popen:
    env = dict(os.environ)  # tmp_settings has set ORECHAIN_DATA_DIR / ORECHAIN_DATABASE_URL
    env.pop("ORECHAIN_DEV_NO_AUTH", None)
    return subprocess.Popen([sys.executable, "-m", "orechain", "mcp", *args], cwd=BACKEND_DIR,
                            env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)


def test_stdio_session(stdio_db):
    p = mcp_process()
    lines: queue.Queue = queue.Queue()

    def pump():
        for line in p.stdout:
            lines.put(line)
        lines.put(None)

    threading.Thread(target=pump, daemon=True).start()

    def send(obj) -> None:
        data = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode()
        p.stdin.write(data + b"\n")
        p.stdin.flush()

    def recv() -> dict:
        line = lines.get(timeout=60)
        assert line is not None, p.stderr.read().decode("utf-8", "replace")
        assert line.endswith(b"\n") and b"\r" not in line and line.count(b"\n") == 1
        return json.loads(line.decode("utf-8"))

    try:
        send(INIT)
        r = recv()
        assert r["id"] == 1 and r["result"]["protocolVersion"] == "2025-11-25"
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        r = recv()  # the notification got no answer: next line is for id 2
        assert r["id"] == 2 and {t["name"] for t in r["result"]["tools"]} == TOOL_NAMES
        send({"jsonrpc": "2.0", "id": "three", "method": "tools/call",
              "params": {"name": "get_catalog", "arguments": {}}})
        r = recv()
        assert r["id"] == "three" and r["result"]["isError"] is False
        assert "billet" in {pr["code"] for pr in r["result"]["structuredContent"]["products"]}
        send({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
              "params": {"name": "get_codal_company", "arguments": {"ticker": "فخوز"}}})
        r = recv()
        assert r["id"] == 4 and r["result"]["structuredContent"]["name_fa"] == "فولاد خوزستان"
        send(b"")
        send(b"this is not json")
        r = recv()
        assert r["id"] is None and r["error"]["code"] == -32700
        send({"jsonrpc": "2.0", "id": 5, "method": "server/discover"})
        assert recv()["error"]["code"] == -32601
        p.stdin.close()
        assert p.wait(timeout=60) == 0
        assert lines.get(timeout=10) is None  # nothing else on stdout
        assert "as ed (editor)" in p.stderr.read().decode("utf-8", "replace")
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()
        for stream in (p.stdout, p.stderr):
            stream.close()


@pytest.mark.parametrize("user,message", [("nosuch", "user not found"),
                                          ("old", "user is inactive")])
def test_stdio_bad_user(stdio_db, user, message):
    p = mcp_process("--user", user)
    out, err = p.communicate(b"", timeout=60)
    assert p.returncode != 0 and out == b"" and message in err.decode("utf-8", "replace")


def test_stdio_named_user_and_no_user(stdio_db):
    p = mcp_process("--user", "vi")
    out, err = p.communicate(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode()
                             + b"\n", timeout=60)
    assert p.returncode == 0 and json.loads(out) == {"jsonrpc": "2.0", "id": 1, "result": {}}
    assert "as vi (viewer)" in err.decode("utf-8", "replace")
    stdio_db.execute(sa.update(User).values(active=False))
    stdio_db.commit()
    p = mcp_process()
    out, err = p.communicate(b"", timeout=60)
    assert p.returncode == 1 and out == b"" and "no active user" in err.decode()


def test_stdio_missing_database(tmp_settings):
    p = mcp_process()
    out, err = p.communicate(b"", timeout=60)
    assert p.returncode == 1 and out == b"" and "database file not found" in err.decode()
    assert not (tmp_settings.data_dir / "app.db").exists()


def test_parser_mcp():
    assert build_parser().parse_args(["mcp", "--user", "ed"]).user == "ed"
    assert build_parser().parse_args(["mcp"]).user is None
    assert build_parser().parse_args(["token", "revoke", "۱۲"]).token_id == 12


# --- token CLI ---------------------------------------------------------------------------

def test_token_cli(db_engine, capsys):
    with session_scope() as s:
        s.add_all([User(username="ali", password_hash="x", role="editor", active=True),
                   User(username="gone", password_hash="x", role="viewer", active=False)])
    assert main(["token", "add", "ali", "--name", "mac"]) == 0
    out = capsys.readouterr().out
    token = next(line for line in out.splitlines() if line.startswith("orc_"))
    assert len(token) > 40 and "shown only this once" in out
    assert ("claude mcp add --transport http orechain https://<your-host>/mcp "
            f'--header "Authorization: Bearer {token}"') in out
    with session_scope() as s:
        row = s.scalar(select(ApiToken))
        assert row.token_hash == hash_token(token) and row.name == "mac"
        assert verify_token(s, token, touch=False) == CurrentUser(row.user_id, "ali", "editor")
        digest = row.token_hash

    assert main(["token", "list"]) == 0
    out = capsys.readouterr().out
    assert "\tali\tmac\t" in out and token not in out and digest not in out
    assert out.splitlines()[1].endswith("\t-\t-")  # never used, not revoked

    for argv in (["token", "add", "nobody", "--name", "x"],
                 ["token", "add", "gone", "--name", "x"],
                 ["token", "add", "ali", "--name", "  "],
                 ["token", "add", "ali", "--name", "x" * 65],
                 ["token", "revoke", "99"]):
        assert main(argv) == 1, argv
    capsys.readouterr()

    assert main(["token", "revoke", "۱"]) == 0  # Persian digits accepted
    assert "revoked token 1" in capsys.readouterr().out
    assert main(["token", "revoke", "1"]) == 0
    assert "already revoked" in capsys.readouterr().out
    with session_scope() as s:
        assert verify_token(s, token) is None
        actions = s.scalars(select(AuditLog.action).order_by(AuditLog.id)).all()
        assert actions == ["token.add", "token.revoke"]
        assert all(token not in (d or "") for d in s.scalars(select(AuditLog.detail)))
    main(["token", "list"])
    assert not capsys.readouterr().out.splitlines()[1].endswith("\t-")


def test_migration_api_token(tmp_settings):
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from orechain.cli import alembic_config
    cfg = alembic_config()
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    engine = db.get_engine()
    assert "api_token" in sa.inspect(engine).get_table_names()
    with engine.connect() as conn:
        mc_ = MigrationContext.configure(conn, opts={"compare_type": True})
        assert compare_metadata(mc_, Base.metadata) == []
    command.downgrade(cfg, "0001")
    assert "api_token" not in sa.inspect(engine).get_table_names()
    assert "users" in sa.inspect(engine).get_table_names()
    command.upgrade(cfg, "head")
    assert "api_token" in sa.inspect(engine).get_table_names()
