"""IME settlement split (docs/api-contract.md, "IME settlement split"): «نوع تسویه» is stored,
cash-paid and credit-allowed lots are never averaged together, one headline group per
product, unlabelled history as the headline of months without any label, and the raw-store
backfill.
"""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from orechain.collectors import ime
from orechain.collectors import ime_settlement as backfill_mod
from orechain.core import settlement as stl
from orechain.core.config import ROOT_DIR
from orechain.core.jalali import to_gregorian
from orechain.core.rawstore import save_raw
from orechain.metrics import invalidate_cache, prices, provenance
from orechain.models import ImeTrade, Product

CASH, BOTH, CREDIT = "نقدی", "نقدی / اعتباری", "اعتباری"


def test_group_of():
    assert stl.group_of(CASH) == "cash" and stl.group_of(" نقدي ") == "cash"
    assert stl.group_of(BOTH) == "credit" and stl.group_of(CREDIT) == "credit"
    assert stl.group_of(None) == "unknown" and stl.group_of("") == "unknown"
    assert stl.group_of("تهاتر") == "unknown"
    assert stl.headline_of(None) == "cash" and stl.headline_of("credit") == "credit"


def test_migration_0005(tmp_settings):
    import sqlalchemy as sa
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from orechain.cli import alembic_config
    from orechain.core import db
    from orechain.models import Base
    cfg = alembic_config()
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    engine = db.get_engine()

    def cols(table):
        return {c["name"] for c in sa.inspect(engine).get_columns(table)}
    assert "settlement" in cols("ime_trade") and "ime_settlement" in cols("product")
    with engine.connect() as conn:
        mc_ = MigrationContext.configure(conn, opts={"compare_type": True})
        assert compare_metadata(mc_, Base.metadata) == []
    command.downgrade(cfg, "0004")
    assert "settlement" not in cols("ime_trade") and "ime_settlement" not in cols("product")
    assert "import_id" in cols("ime_trade")
    command.upgrade(cfg, "head")
    assert "settlement" in cols("ime_trade") and "ime_settlement" in cols("product")


def test_seeds_give_every_product_a_headline_group(seeded_session):
    got = dict(seeded_session.execute(select(Product.code, Product.ime_settlement)).all())
    assert set(got.values()) <= {"cash", "credit"} and None not in got.values()
    assert got["billet"] == "cash" and got["rebar"] == "cash" and got["hrc"] == "credit"


def test_seed_rejects_an_unknown_group():
    from orechain.seeding import settlement_of
    assert settlement_of({"code": "x"}) == "cash"
    with pytest.raises(ValueError, match="ime_settlement"):
        settlement_of({"code": "x", "ime_settlement": "mixed"})


def test_sync_sets_headline_groups(seeded_session):
    from orechain.mapping import sync
    p = seeded_session.scalar(select(Product).where(Product.code == "billet"))
    p.ime_settlement = None
    seeded_session.flush()
    assert sync.settlement_groups(seeded_session) == ["billet: - -> cash"]
    assert sync.settlement_groups(seeded_session) == []
    assert p.ime_settlement == "cash"


def test_setup_scripts_backfill_after_sync():
    commands = {
        "scripts/linux/setup.sh": ('"$VENV_PY" -m orechain.mapping.sync --source ime',
                                   '"$VENV_PY" -m orechain.collectors.ime_settlement'),
        "scripts/setup.ps1": ("@('-m', 'orechain.mapping.sync', '--source', 'ime')",
                              "@('-m', 'orechain.collectors.ime_settlement')"),
    }
    for script, (sync_step, step) in commands.items():
        text = (ROOT_DIR / script).read_text(encoding="utf-8")
        assert 0 < text.index(sync_step) < text.index(step), script


# --- collector --------------------------------------------------------------------------

def raw(pk, day="1405/09/02", price=900_000, qty=100, tasvieh=CASH, symbol="SYM1"):
    r = {"xTalarReportPK": pk, "date": day, "GoodsName": "بلوم 5SP", "Symbol": symbol,
         "Quantity": qty, "Price": price, "Unit": "تن", "Currency": "ریال",
         "ContractType": "نقدی", "Category": "1-1-6", "ProducerName": "فولاد نمونه"}
    if tasvieh is not None:
        r["Tasvieh"] = tasvieh
    return r


def test_convert_row_keeps_tasvieh():
    assert ime.convert_row(raw(1, tasvieh=BOTH))["settlement"] == BOTH
    assert ime.convert_row(raw(1, tasvieh="  نقدی  "))["settlement"] == CASH
    assert ime.convert_row(raw(1, tasvieh=None))["settlement"] is None


def test_refetch_fills_settlement_without_counting_an_update(db_session):
    rows = [raw(11), raw(12, tasvieh=BOTH)]
    st = ime.upsert_trades(db_session, rows, [])
    assert st["inserted"] == 2
    t11 = db_session.scalar(select(ImeTrade).where(ImeTrade.report_pk == 11))
    assert t11.settlement == CASH
    t11.settlement = None  # a row stored before the column existed
    db_session.flush()
    st = ime.upsert_trades(db_session, rows, [])
    assert (st["updated"], st["unchanged"], st["settlement_filled"]) == (0, 2, 1)
    assert t11.settlement == CASH
    # IME changing a label it gave before is a revision
    st = ime.upsert_trades(db_session, [raw(11, tasvieh=BOTH)], [])
    assert (st["updated"], st["settlement_filled"]) == (1, 0)
    # a price revision together with a fill counts once, as an update
    t11.settlement = None
    db_session.flush()
    st = ime.upsert_trades(db_session, [raw(11, price=950_000)], [])
    assert (st["updated"], st["settlement_filled"]) == (1, 0) and t11.settlement == CASH


# --- backfill ---------------------------------------------------------------------------

def _doc(session, rows, key):
    return save_raw(session, "ime", f"{ime.TRADES_METHOD}:{key}",
                    json.dumps({"d": json.dumps(rows, ensure_ascii=False)},
                               ensure_ascii=False).encode("utf-8"))


def test_backfill_from_raw_store_is_idempotent(db_session):
    rows = [raw(21), raw(22, tasvieh=BOTH), raw(23, tasvieh=None)]
    doc = _doc(db_session, rows, "1-1:1405/09/01-1405/09/05")
    ime.upsert_trades(db_session, rows, [], doc.id)
    orphan = ime.convert_row(raw(24))
    db_session.add(ImeTrade(report_pk=24, **{**orphan, "settlement": None}))
    for t in db_session.scalars(select(ImeTrade)):
        t.settlement = None
    db_session.flush()
    rep = backfill_mod.backfill(db_session)
    assert (rep["filled"], rep["left_empty_at_ime"], rep["left_no_raw"]) == (2, 1, 1)
    assert (rep["docs"], rep["raw_rows"], rep["rows"]) == (1, 3, 4)
    got = dict(db_session.execute(select(ImeTrade.report_pk, ImeTrade.settlement)).all())
    assert got == {21: CASH, 22: BOTH, 23: None, 24: None}
    again = backfill_mod.backfill(db_session)
    assert (again["filled"], again["already_labelled"]) == (0, 2)
    # a label already stored is never overwritten
    db_session.scalar(select(ImeTrade).where(ImeTrade.report_pk == 21)).settlement = CREDIT
    db_session.flush()
    assert backfill_mod.backfill(db_session)["filled"] == 0


def test_backfill_follows_a_rekeyed_ime_pk(db_session):
    first = [raw(31, day="1405/09/02", symbol="A")]
    ime.upsert_trades(db_session, first, [], _doc(db_session, first, "1-1:a").id)
    second = [raw(31, day="1405/09/03", symbol="B", tasvieh=BOTH)]  # same PK, other trade
    st = ime.upsert_trades(db_session, second, [], _doc(db_session, second, "1-1:b").id)
    assert st["key_collisions"] == 1
    for t in db_session.scalars(select(ImeTrade)):
        t.settlement = None
    db_session.flush()
    rep = backfill_mod.backfill(db_session)
    assert (rep["filled"], rep["left_no_raw"]) == (2, 0)
    got = {t.symbol: t.settlement for t in db_session.scalars(select(ImeTrade))}
    assert got == {"A": CASH, "B": BOTH}


def test_backfill_cli_dry_run(db_session, capsys):
    rows = [raw(41)]
    ime.upsert_trades(db_session, rows, [], _doc(db_session, rows, "1-1:c").id)
    db_session.scalar(select(ImeTrade)).settlement = None
    db_session.commit()
    assert backfill_mod.main(["--dry-run"]) == 0
    assert "would fill 1 rows" in capsys.readouterr().out
    db_session.expire_all()
    assert db_session.scalar(select(ImeTrade)).settlement is None
    assert backfill_mod.main([]) == 0
    db_session.expire_all()
    assert db_session.scalar(select(ImeTrade)).settlement == CASH


# --- aggregation ------------------------------------------------------------------------

_pk = [9_000_000]


def lot(s, code, jday, price, qty, tasvieh):
    _pk[0] += 1
    pid = s.scalar(select(Product.id).where(Product.code == code))
    s.add(ImeTrade(report_pk=_pk[0], gdate=to_gregorian(jday), jdate=jday,
                   jyear=int(jday[:4]), jmonth=int(jday[5:7]), goods_name=f"g-{code}",
                   product_id=pid, is_benchmark=True, price_avg=price, qty=qty,
                   currency="ریال", contract_type="نقدی", settlement=tasvieh))


@pytest.fixture
def lots(seeded_session):
    invalidate_cache()
    s = seeded_session
    # billet (headline cash): unlabelled history, then labelled months
    lot(s, "billet", "1392/04/10", 100, 10, None)
    lot(s, "billet", "1392/05/10", 200, 10, None)
    lot(s, "billet", "1392/06/10", 300, 10, CASH)
    lot(s, "billet", "1392/06/11", 400, 10, None)    # unlabelled in a labelled month: left out
    lot(s, "billet", "1405/08/03", 900, 30, CASH)
    lot(s, "billet", "1405/08/03", 1000, 10, BOTH)
    lot(s, "billet", "1405/08/04", 1100, 10, CREDIT)
    lot(s, "billet", "1405/09/02", 1200, 10, BOTH)   # credit only: no headline price
    # hrc (headline credit)
    lot(s, "hrc", "1405/08/03", 2000, 10, CASH)
    lot(s, "hrc", "1405/08/03", 2100, 20, BOTH)
    s.commit()
    yield s
    invalidate_cache()


def test_headline_never_averages_the_groups(lots):
    m = prices.monthly_prices(lots, "ime")
    assert m["billet"] == {"1392/04": 100, "1392/05": 200, "1392/06": 300, "1405/08": 900}
    assert m["hrc"] == {"1405/08": 2100}
    credit = prices.monthly_prices(lots, "ime", "credit")
    assert credit["billet"] == {"1405/08": 1050, "1405/09": 1200}
    assert prices.monthly_prices(lots, "ime", "cash")["hrc"] == {"1405/08": 2000}
    assert prices.monthly_prices(lots, "ime", "unknown")["billet"] == {
        "1392/04": 100, "1392/05": 200, "1392/06": 400}
    vols = prices.monthly_volumes(lots, "ime")
    assert vols["billet"]["1405/08"] == 30 and vols["hrc"]["1405/08"] == 20
    lw = prices.ime_last_week(lots, to_gregorian("1405/08/05"))
    assert lw["billet"] == (900, "1405/08/03") and lw["hrc"][0] == 2100
    assert prices.ime_last_week(lots, to_gregorian("1405/09/05")).get("billet") is None
    with pytest.raises(ValueError):
        prices.ime_trades(lots, "mixed")


def test_series_settlement_modes(lots):
    head = prices.price_series(lots, ("billet", "hrc"), "ime", "rial", "month", "1392/03",
                               "1392/07")
    b = head["series"][0]
    assert (b["key"], b["settlement"], b["headline"]) == ("billet", "cash", True)
    assert b["settlement_fa"] == "پرداخت نقدی"
    assert b["data"] == [None, 100, 200, 300, None]
    assert [x["x"] for x in b["breaks"]] == ["1392/06"]
    assert [x["x"] for x in head["breaks"]] == ["1392/06"] and head["breaks"][0]["reason_fa"]
    split = prices.price_series(lots, ("billet",), "ime", "rial", "month", "1405/08", "1405/09",
                                "split")
    got = {e["key"]: (e["data"], e["headline"], e["settlement"]) for e in split["series"]}
    assert got == {"billet:cash": ([900, None], True, "cash"),
                   "billet:credit": ([1050, 1200], False, "credit")}
    assert split["breaks"] == []
    old = prices.price_series(lots, ("billet",), "ime", "rial", "month", "1392/04", "1392/06",
                              "split")
    assert [e["key"] for e in old["series"]] == ["billet:cash", "billet:unknown"]
    assert [x["x"] for x in old["breaks"]] == ["1392/06"]
    cr = prices.price_series(lots, ("billet", "hrc"), "ime", "rial", "month", "1405/08",
                             "1405/09", "credit")
    assert [(e["key"], e["headline"], e["data"]) for e in cr["series"]] == [
        ("billet", False, [1050, 1200]), ("hrc", True, [2100, None])]
    assert cr["breaks"] == []
    day = prices.price_series(lots, ("billet",), "ime", "rial", "day", "1405/08", "1405/08",
                              "split")
    assert day["x"] == ["1405/08/03", "1405/08/04"]
    assert {e["key"]: e["data"] for e in day["series"]} == {
        "billet:cash": [900, None], "billet:credit": [1000, 1100]}
    other = prices.price_series(lots, ("billet",), "bazaar", "rial", "month", None, None)
    assert "breaks" not in other and "settlement" not in other["series"][0]


def test_provenance_names_the_group_and_gives_the_other(lots):
    pv = provenance.provenance_price(lots, "billet", "ime", "1405/08", None)
    assert pv["value"] == 900 and pv["evidence"]["count"] == 1
    assert pv["evidence"]["rows"][0]["settlement"] == CASH
    assert pv["other_group"] == {"settlement": "credit", "settlement_fa": stl.NAMES_FA["credit"],
                                 "price": 1050, "qty_total": 20, "count": 2}
    assert "other_group" not in pv["evidence"]
    assert "پرداخت نقدی" in pv["method_fa"] and "نقدی" in pv["method_fa"]
    assert "نسیه" not in pv["method_fa"]
    cr = provenance.provenance_price(lots, "billet", "ime", "1405/09", None, "credit")
    assert cr["value"] == 1200 and cr["other_group"] is None
    assert cr["ref"]["settlement"] == "credit"
    with pytest.raises(provenance.NotFound):
        provenance.provenance_price(lots, "billet", "ime", "1405/09", None)
    old = provenance.provenance_price(lots, "billet", "ime", "1392/05", None)
    assert old["value"] == 200 and old["evidence"]["settlement"] == "unknown"
    assert old["other_group"] is None and "نامشخص" in old["method_fa"]
    unk = provenance.provenance_price(lots, "billet", "ime", "1392/06", None, "unknown")
    assert unk["value"] == 400 and unk["other_group"] is None


def test_audit_outliers_and_thin_per_group(lots):
    from orechain.audit import ime as audit
    df = audit.benchmark_trades(lots)
    assert set(df["settlement"]) == {"cash", "credit", "unknown"}
    assert int(df["headline"].sum()) == 5  # billet 1392/04, 05, 06 cash, 1405/08 cash; hrc
    out = audit.find_outliers(df)
    assert out.empty  # each lot is judged within its own group
