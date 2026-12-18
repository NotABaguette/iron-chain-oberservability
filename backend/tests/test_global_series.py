"""Global market series: catalog seeding, file imports (each preset), revisions, manual entry,
read endpoints, provenance, chain prices, MCP tool, collectors (mocked transports only) and
the 0003 migration.

Fixture files are synthetic (tests/global_fixtures.py, tests/fixtures/global/); they follow
the export layouts in docs/global-sources-research.md, not real subscriber files.
"""
from __future__ import annotations

import io
import shutil
from datetime import date

import httpx
import pytest
import sqlalchemy as sa
from openpyxl import load_workbook
from sqlalchemy import func, select

import global_fixtures as gf
from orechain.core import clock, db
from orechain.core.config import ROOT_DIR
from orechain.core.jalali import to_gregorian
from orechain.core.rawstore import load_raw
from orechain.globaldata import GlobalImportError, collectors, importer
from orechain.globaldata import read as g_read
from orechain.metrics import prices
from orechain.metrics import provenance as prov
from orechain.metrics.common import invalidate_cache
from orechain.models import (Base, CollectorRun, MktImport, MktInstrument, MktObs, MktSeries,
                             MktSpecVersion, PriceObs, Product, RawDocument)
from orechain.seeding import SeedError, load_seeds
from test_api_auth import app_db, client, login  # noqa: F401  (fixture re-export)
from test_metrics_fixtures import add_fx

NOW = "2026-12-16T08:00:00Z"  # 1405/09/25 Tehran


@pytest.fixture(autouse=True)
def _frozen():
    invalidate_cache()
    with clock.freeze(NOW):
        yield
    invalidate_cache()


def count(s, model, *where) -> int:
    return s.scalar(select(func.count()).select_from(model).where(*where))


def inst(s, symbol: str, bate: str | None = None) -> MktInstrument:
    q = select(MktInstrument).where(MktInstrument.symbol == symbol)
    if bate:
        q = q.where(MktInstrument.bate == bate)
    return s.scalars(q).first()


def apply(s, content: bytes, name: str, preset: str, **kw) -> dict:
    out = importer.import_file(s, content, name, preset, "ed", dry_run=False, **kw)
    s.commit()
    invalidate_cache()
    return out


def values(s, symbol: str, bate: str | None = None, status: str = "current") -> dict:
    i = inst(s, symbol, bate)
    return {o.assess_date.isoformat(): o.value for o in s.scalars(
        select(MktObs).where(MktObs.instrument_id == i.id, MktObs.status == status))}


# --- catalog ---------------------------------------------------------------------------

def test_catalog_seeded(seeded_session):
    s = seeded_session
    assert count(s, MktSeries) == 24
    assert count(s, MktInstrument) == 169  # 75 entries, Fastmarkets low/mid/high each
    for sid in s.scalars(select(MktSeries.id)):
        assert count(s, MktInstrument, MktInstrument.series_id == sid,
                     MktInstrument.is_primary.is_(True)) == 1
    chain = dict(s.execute(select(Product.code, MktSeries.code).join(
        MktSeries, MktSeries.product_id == Product.id).where(MktSeries.chain.is_(True))).all())
    assert chain == {"ore": "iron_ore_fines_cfr_china_benchmark",
                     "concentrate": "iron_ore_conc_65_cfr_china",
                     "pellet": "pellet_bf_65_cfr_china", "scrap": "scrap_hms8020_cfr_turkey",
                     "billet": "billet_fob_iran", "rebar": "rebar_fob_turkey",
                     "hrc": "hrc_fob_china", "hbi": "hbi_cfr_asia", "slab": "slab_fob_iran"}
    io_ = inst(s, "IODBZ00")
    assert (io_.provider, io_.bate, io_.currency, io_.uom, io_.is_primary) == \
        ("platts", "c", "USD", "dmt", True)
    assert io_.verify and "snippet" in io_.verify_note
    specs = s.scalars(select(MktSpecVersion).where(MktSpecVersion.instrument_id == io_.id)
                      .order_by(MktSpecVersion.id)).all()
    assert [(sp.effective_from, sp.fe_pct) for sp in specs] == [(None, 62), (date(2026, 1, 2), 61)]
    mid = inst(s, "MB-IRO-0013", "mid")
    assert mid.is_primary and not inst(s, "MB-IRO-0013", "low").is_primary
    assert inst(s, "IRON_ORE").aliases == "Iron ore, cfr spot"
    assert "CC BY 4.0" in inst(s, "IRON_ORE").attribution
    old, new = inst(s, "CBLCA00"), inst(s, "CBLCB00")
    assert old.status == "discontinued" and new.replaces == "CBLCA00"
    sb = inst(s, "SB01035")
    assert [sp.effective_from for sp in s.scalars(select(MktSpecVersion).where(
        MktSpecVersion.instrument_id == sb.id))][-1] == date(2026, 5, 4)
    me = inst(s, "ME:BILLET_FOB_IRAN")
    assert not me.code_public and me.verify


def test_catalog_reseed_keeps_edits(seeded_session):
    s = seeded_session
    i = inst(s, "IODBZ00")
    i.description = "edited in the app"
    s.commit()
    stats = load_seeds(s, ROOT_DIR / "seeds")
    s.commit()
    assert stats["mkt_instrument"] == {"kept": 169}
    assert stats["mkt_spec_version"]["kept"] == count(s, MktSpecVersion)
    assert inst(s, "IODBZ00").description == "edited in the app"
    load_seeds(s, ROOT_DIR / "seeds", force=True)
    s.commit()
    s.expire_all()
    assert inst(s, "IODBZ00").description != "edited in the app"


def _seeds_copy(tmp_path):
    seeds = tmp_path / "seeds"
    shutil.copytree(ROOT_DIR / "seeds", seeds)
    for p in seeds.glob("mapping_*.yaml"):
        p.unlink()
    return seeds


def test_catalog_validation(db_session, tmp_path):
    seeds = _seeds_copy(tmp_path)
    path = seeds / "global_series.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("    product: rebar\n    chain: true",
                                 "    product: ore\n    chain: true"), encoding="utf-8")
    with pytest.raises(SeedError, match="two chain series"):
        load_seeds(db_session, seeds)
    db_session.rollback()
    path.write_text(text.replace("        symbol: IODBZ00\n        primary: true",
                                 "        symbol: IODBZ00"), encoding="utf-8")
    with pytest.raises(SeedError, match="exactly one primary"):
        load_seeds(db_session, seeds)


# --- presets ---------------------------------------------------------------------------

PRESET_CASES = [
    ("platts_long.csv", lambda: gf.fixture("platts_long.csv"), "platts_excel",
     {"rows": 7, "inserted": 6, "skipped": 1}, ["ZZXQA00"]),
    ("platts_wide.xlsx", gf.platts_wide_xlsx, "platts_excel",
     {"rows": 5, "inserted": 5}, ["QQZZB00"]),
    ("fm_long.xlsx", gf.fastmarkets_long_xlsx, "fastmarkets_excel",
     {"rows": 18, "inserted": 15, "skipped": 3}, ["MB-QQQ-9999"]),
    ("fm_wide.xlsx", gf.fastmarkets_wide_xlsx, "fastmarkets_excel",
     {"rows": 8, "inserted": 8}, []),
    ("generic.xlsx", gf.generic_xlsx, "generic", {"rows": 3, "inserted": 3}, []),
    ("CMO-Historical-Data-Monthly.xlsx", gf.world_bank_xlsx, "world_bank_pink_sheet",
     {"rows": 6, "inserted": 6}, []),
    ("fred_PIORECRUSDM.csv", lambda: gf.fixture("fred_PIORECRUSDM.csv"), "fred_csv",
     {"rows": 6, "inserted": 6}, []),
    ("fred_DEXCHUS.csv", lambda: gf.fixture("fred_DEXCHUS.csv"), "fred_csv",
     {"rows": 4, "inserted": 4}, []),
    ("ecb_cny.csv", lambda: gf.fixture("ecb_cny_csvdata.csv"), "ecb_csv",
     {"rows": 3, "inserted": 3}, []),
    ("eurofxref-hist.csv", lambda: gf.fixture("ecb_eurofxref_hist.csv"), "ecb_csv",
     {"rows": 4, "inserted": 4}, []),
]


@pytest.mark.parametrize("name,make,preset,expect,unknown", PRESET_CASES,
                         ids=[c[0] for c in PRESET_CASES])
def test_preset_dry_run_then_apply(seeded_session, name, make, preset, expect, unknown):
    s = seeded_session
    content = make()
    dry = importer.import_file(s, content, name, preset, "ed", dry_run=True)
    s.rollback()
    assert dry["import_id"] is None and dry["dry_run"] is True
    assert {k: dry[k] for k in expect} == expect
    assert dry["unknown_symbols"] == unknown and dry["rejected"] == 0 and dry["revised"] == 0
    assert all(p["status"] == "new" for p in dry["preview"])
    assert count(s, MktImport) == 0 and count(s, MktObs) == 0
    assert count(s, RawDocument, RawDocument.source == "global") == 0

    out = apply(s, content, name, preset)
    assert {k: out[k] for k in expect} == expect
    imp = s.get(MktImport, out["import_id"])
    assert imp.sha256 == out["sha256"] and imp.preset == preset and imp.imported_by == "ed"
    assert load_raw(s.get(RawDocument, imp.raw_document_id)) == content
    assert count(s, MktObs, MktObs.import_id == imp.id) == expect["inserted"]
    assert imp.status == ("problems" if unknown else "ok")


def test_preset_values_and_row_refs(seeded_session):
    s = seeded_session
    apply(s, gf.fixture("platts_long.csv"), "p.csv", "platts_excel")
    assert values(s, "IODBZ00") == {"2026-12-01": 101.25, "2026-12-02": 102.10,
                                    "2026-12-03": 101.80}
    o = s.scalars(select(MktObs).where(MktObs.instrument_id == inst(s, "IODBZ00").id)
                  .order_by(MktObs.assess_date)).first()
    assert (o.row_ref, o.jdate, o.revision, o.status) == ("E2", "1405/09/10", 0, "current")

    apply(s, gf.fastmarkets_long_xlsx(), "fm.xlsx", "fastmarkets_excel")
    assert values(s, "MB-STE-0144", "low") == {"2026-12-04": 455, "2026-12-09": 452}
    assert values(s, "MB-STE-0144", "high")["2026-12-09"] == 463
    o = s.scalars(select(MktObs).where(MktObs.instrument_id == inst(s, "MB-IRO-0013", "mid").id,
                                       MktObs.assess_date == date(2026, 12, 9))).one()
    assert o.corrected and o.row_ref == "Prices!E6"
    o = s.scalars(select(MktObs).where(MktObs.instrument_id == inst(s, "MB-STE-0144", "mid").id,
                                       MktObs.assess_date == date(2026, 12, 9))).one()
    assert o.preliminary

    apply(s, gf.world_bank_xlsx(), "wb.xlsx", "world_bank_pink_sheet")
    assert values(s, "IRON_ORE")["2026-11-01"] == 90.6  # research: 2026M11 = 90.6
    apply(s, gf.fixture("fred_DEXCHUS.csv"), "d.csv", "fred_csv")
    v = values(s, "DEXCHUS")
    assert v["2026-12-11"] == 6.6808 and "2026-12-09" not in v  # "." = missing, not filled
    apply(s, gf.fixture("ecb_eurofxref_hist.csv"), "e.csv", "ecb_csv")
    assert values(s, "EXR.D.TRY.EUR.SP00.A") == {"2026-12-11": 50.112, "2026-12-10": 50.031}
    apply(s, gf.generic_xlsx(), "g.xlsx", "generic")
    assert values(s, "ME:BILLET_FOB_IRAN") == {"2026-12-05": 452, "2026-12-12": 455}


def test_monthly_values_stored_on_first_day(seeded_session):
    s = seeded_session
    rows = [["platts", "SBMBC03", "c", "2026-11-30", 455, "USD", "mt", None, "monthly_avg",
             None]]
    out = apply(s, gf.generic_xlsx(rows), "g.xlsx", "generic")
    assert out["inserted"] == 1 and out["preview"][0]["gdate"] == "2026-11-01"


# --- refusals and problems -------------------------------------------------------------

def test_duplicate_file_refused(seeded_session):
    s = seeded_session
    content = gf.fixture("platts_long.csv")
    apply(s, content, "p.csv", "platts_excel")
    for dry in (True, False):
        with pytest.raises(GlobalImportError) as exc:
            importer.import_file(s, content, "renamed.csv", "platts_excel", "ed", dry_run=dry)
        assert exc.value.status == 409 and "قبلاً وارد شده" in exc.value.message_fa
    assert count(s, MktImport) == 1


def test_unknown_layout_422_lists_columns(seeded_session):
    content = "Name,Amount\nfoo,1\nbar,2\n".encode()
    with pytest.raises(GlobalImportError) as exc:
        importer.import_file(seeded_session, content, "x.csv", "generic", "ed")
    assert exc.value.status == 422 and "«Name»" in exc.value.message_fa
    assert "«Amount»" in exc.value.message_fa


def test_unknown_symbol_reported_not_stored(seeded_session):
    s = seeded_session
    out = apply(s, gf.fixture("platts_long.csv"), "p.csv", "platts_excel")
    assert out["unknown_symbols"] == ["ZZXQA00"]
    assert all(p["symbol"] != "ZZXQA00" for p in out["preview"])
    assert count(s, MktInstrument, MktInstrument.symbol == "ZZXQA00") == 0
    only_unknown = "Symbol,Bate,Assess Date,Value\nZZXQA00,c,2026-12-02,10\n".encode()
    with pytest.raises(GlobalImportError) as exc:
        importer.import_file(s, only_unknown, "u.csv", "platts_excel", "ed", dry_run=False)
    assert exc.value.status == 422 and "ZZXQA00" in exc.value.message_fa
    assert count(s, MktImport) == 1


def test_rejected_rows(seeded_session):
    s = seeded_session
    csv = ("Symbol,Bate,Assess Date,Value,Currency,UOM\n"
           "IODBZ00,c,2026-12-01,abc,USD,DMT\n"        # not a number
           "IODBZ00,c,2027-01-05,100,USD,DMT\n"        # future
           "IODBZ00,c,2026-12-02,-5,USD,DMT\n"         # negative
           "IODBZ00,c,2026-12-03,100,EUR,DMT\n"        # currency contradicts the catalog
           "IODBZ00,c,2026-12-04,100,USD,WMT\n"        # unit contradicts the catalog
           "IODBZ00,c,2026-12-07,100,USD,DMT\n"
           "IODBZ00,c,2026-12-07,101,USD,DMT\n"        # two values for one date
           "TS01011,c,2026-12-08,370,USD,MT\n"
           "MB-IRO-0013,mid,2026-12-08,118,USD,DMT\n")  # Fastmarkets code in a Platts file
    out = importer.import_file(s, csv.encode(), "r.csv", "platts_excel", "ed")
    assert (out["inserted"], out["rejected"], out["skipped"]) == (1, 7, 1)
    msgs = " ".join(p["message_fa"] for p in out["problems"])
    for word in ("عددی نیست", "آینده", "مثبت", "ارز فایل", "واحد فایل", "چند مقدار متفاوت",
                 "fastmarkets"):
        assert word in msgs
    rows = {p["row_ref"] for p in out["problems"]}
    assert {"D2", "D3", "D4"} <= rows


def test_premium_may_be_negative(seeded_session):
    rows = [["fastmarkets", "MB-IRO-0189", "mid", "2026-12-08", -1.5, "USD", "dmt", None, None,
             None]]
    out = importer.import_file(seeded_session, gf.generic_xlsx(rows), "g.xlsx", "generic", "ed")
    assert out["inserted"] == 1 and out["preview"][0]["value"] == -1.5


def test_slash_dates_order(seeded_session):
    s = seeded_session
    amb = "Symbol,Bate,Assess Date,Value\nIODBZ00,c,03/12/2026,100\nIODBZ00,c,04/12/2026,101\n"
    with pytest.raises(GlobalImportError) as exc:
        importer.import_file(s, amb.encode(), "a.csv", "platts_excel", "ed")
    assert exc.value.status == 422 and "date_order" in exc.value.message_fa
    out = importer.import_file(s, amb.encode(), "a.csv", "platts_excel", "ed", date_order="dmy")
    assert [p["gdate"] for p in out["preview"]] == ["2026-12-03", "2026-12-04"]
    told = amb + "IODBZ00,c,13/12/2026,99\n"  # 13 can only be a day
    out = importer.import_file(s, told.encode(), "b.csv", "platts_excel", "ed")
    assert out["preview"][0]["gdate"] == "2026-12-03"


def test_xls_refused(seeded_session):
    with pytest.raises(GlobalImportError) as exc:
        importer.import_file(seeded_session, b"\xd0\xcf\x11\xe0rest", "old.xls", "platts_excel",
                             "ed")
    assert exc.value.status == 400 and "xlsx" in exc.value.message_fa


# --- revisions -------------------------------------------------------------------------

def test_unchanged_revised_pending_accept_reject(seeded_session):
    s = seeded_session
    apply(s, gf.fixture("platts_long.csv"), "p.csv", "platts_excel")
    out = apply(s, gf.fixture("platts_long_revised.csv"), "p2.csv", "platts_excel")
    assert (out["inserted"], out["unchanged"], out["revised"]) == (1, 1, 1)
    rev = next(p for p in out["preview"] if p["status"] == "revised")
    assert (rev["old_value"], rev["value"], rev["corrected"]) == (102.10, 102.35, True)
    assert values(s, "IODBZ00")["2026-12-02"] == 102.10  # never overwritten
    pend = importer.list_revisions(s, "pending")
    assert len(pend) == 1
    p = pend[0]
    assert (p["series"], p["old_value"], p["new_value"], p["corrected"], p["change_pct"]) == \
        ("iron_ore_fines_cfr_china_benchmark", 102.10, 102.35, True, 0.24)
    assert g_read.series_detail(s, "iron_ore_fines_cfr_china_benchmark")["pending"] == \
        ["1405/09/11"]

    # the same pending value again: unchanged, no second revision
    again = gf.fixture("platts_long_revised.csv").replace(b"2026-12-04T10:30", b"2026-12-05T10:30")
    out = apply(s, again, "p3.csv", "platts_excel")
    assert (out["revised"], out["unchanged"]) == (0, 3)

    acc = importer.decide_revision(s, p["id"], True, "ed")
    s.commit()
    assert acc["status"] == "accepted" and acc["old_value"] == 102.10
    assert values(s, "IODBZ00")["2026-12-02"] == 102.35
    assert values(s, "IODBZ00", status="superseded") == {"2026-12-02": 102.10}
    with pytest.raises(GlobalImportError) as exc:
        importer.decide_revision(s, p["id"], False, "ed")
    assert exc.value.status == 409

    third = (b"Symbol,Bate,Assess Date,Value,Is Corrected\n"
             b"IODBZ00,c,2026-12-02,103.00,false\n")
    out = apply(s, third, "p4.csv", "platts_excel")
    assert out["revised"] == 1
    rid = importer.list_revisions(s, "pending")[0]["id"]
    rej = importer.decide_revision(s, rid, False, "ed")
    s.commit()
    assert rej["status"] == "rejected" and values(s, "IODBZ00")["2026-12-02"] == 102.35
    out = importer.import_file(s, third.replace(b"false", b"FALSE"), "p5.csv", "platts_excel",
                               "ed")
    assert out["unchanged"] == 1  # a rejected value is not proposed again
    revs = s.scalars(select(MktObs.revision).where(
        MktObs.instrument_id == inst(s, "IODBZ00").id, MktObs.assess_date == date(2026, 12, 2))
        .order_by(MktObs.revision)).all()
    assert revs == [0, 1, 2]
    assert [r["new_value"] for r in importer.list_revisions(s, "accepted")] == [102.35]


def test_file_revision_column_keeps_highest(seeded_session):
    csv = ("symbol,assessmentDate,revision,mid,revisionType\n"
           "MB-IRO-0013,2026-12-07,0,118.1,Original\n"
           "MB-IRO-0013,2026-12-07,1,118.3,Correction\n")
    out = importer.import_file(seeded_session, csv.encode(), "api.csv", "fastmarkets_excel",
                               "ed")
    assert (out["inserted"], out["skipped"], out["rejected"]) == (1, 1, 0)
    assert out["preview"][0]["value"] == 118.3 and out["preview"][0]["corrected"]


# --- manual entry ----------------------------------------------------------------------

PDF = b"%PDF-1.4 evidence"


def test_manual_requires_evidence(seeded_session):
    s = seeded_session
    i = inst(s, "ME:BILLET_FOB_IRAN")
    with pytest.raises(GlobalImportError) as exc:
        importer.manual_entry(s, i.id, "1405/09/14", "452", None, None, None, "ed")
    assert exc.value.status == 422 and "سند" in exc.value.message_fa
    with pytest.raises(GlobalImportError) as exc:
        importer.manual_entry(s, i.id, "1405/09/14", "452", None, "a.txt", b"hello", "ed")
    assert exc.value.status == 400
    with pytest.raises(GlobalImportError) as exc:  # a PDF name with other content
        importer.manual_entry(s, i.id, "1405/09/14", "452", None, "a.pdf", b"PK\x03\x04", "ed")
    assert exc.value.status == 400
    assert count(s, MktImport) == 0


def test_manual_entry_stored_with_evidence(seeded_session):
    s = seeded_session
    i = inst(s, "ME:BILLET_FOB_IRAN")
    out = importer.manual_entry(s, i.id, "1405/09/14", "۴۵۲", "weekly report", "me.pdf", PDF,
                                "ed")
    s.commit()
    assert (out["rows"], out["inserted"], out["preset"]) == (1, 1, "manual")
    imp = s.get(MktImport, out["import_id"])
    assert (imp.kind, imp.evidence_name, imp.provider) == ("manual", "me.pdf", "metal_expert")
    assert load_raw(s.get(RawDocument, imp.evidence_raw_document_id)) == PDF
    record = load_raw(s.get(RawDocument, imp.raw_document_id)).decode()
    assert '"value": 452.0' in record and '"entered_by": "ed"' in record
    assert values(s, "ME:BILLET_FOB_IRAN") == {"2026-12-05": 452}
    p = g_read.provenance_global(s, "billet_fob_iran", i.id, "1405/09/14")
    assert p["evidence"]["evidence_file"]["name"] == "me.pdf"
    out = importer.manual_entry(s, i.id, "1405/09/14", "460", None, "me2.pdf", PDF + b"2", "ed")
    s.commit()
    assert out["revised"] == 1 and values(s, "ME:BILLET_FOB_IRAN") == {"2026-12-05": 452}
    with pytest.raises(GlobalImportError):
        importer.manual_entry(s, i.id, "1405/10/20", "460", None, "f.pdf", PDF, "ed")  # future


# --- read side -------------------------------------------------------------------------

def test_series_list_and_detail(seeded_session):
    s = seeded_session
    lst = g_read.series_list(s)
    assert len(lst) == 24 and lst[0]["code"] == "iron_ore_fines_cfr_china_benchmark"
    first = lst[0]
    assert first["latest"] is None and first["stale"] is False
    assert first["product"] == "ore" and first["unit_display"] == "USD/dmt"
    assert first["primary"]["symbol"] == "IODBZ00" and first["primary"]["spec"]["fe_pct"] == 61
    assert {"id", "provider", "symbol", "bate", "calc_type", "currency", "uom", "basis",
            "frequency", "attribution", "spec"} <= set(first["primary"])
    assert "licensed" not in first["primary"]
    apply(s, gf.fixture("platts_long.csv"), "p.csv", "platts_excel")
    first = g_read.series_list(s)[0]
    assert first["latest"]["date"] == "1405/09/12" and first["latest"]["value"] == 101.8
    assert first["stale"] is True  # 2026-12-03 is 13 days before 2026-12-16 (daily: 7)
    d = g_read.series_detail(s, "iron_ore_fines_cfr_china_benchmark", frm="1405/09/11")
    assert d["x"] == ["1405/09/11", "1405/09/12"] and d["values"] == [102.1, 101.8]
    assert d["gdates"] == ["2026-12-02", "2026-12-03"]
    assert d["breaks"] == [{"date": "1404/10/12", "gdate": "2026-01-02",
                            "from_spec": "62% Fe fines (IODEX), until 2026-01-01",
                            "to_spec": d["breaks"][0]["to_spec"],
                            "notice_url": d["breaks"][0]["notice_url"]}]
    assert "61% Fe" in d["breaks"][0]["to_spec"]
    assert d["attribution"].startswith("Source: S&P Global")
    with pytest.raises(g_read.NotFound):
        g_read.series_detail(s, "nope")
    with pytest.raises(g_read.NotFound):
        g_read.series_detail(s, "iron_ore_fines_cfr_china_benchmark",
                             inst(s, "TS01011").id)


def test_provenance_global(seeded_session):
    s = seeded_session
    apply(s, gf.fixture("platts_long.csv"), "platts_long.csv", "platts_excel")
    apply(s, gf.fixture("platts_long_revised.csv"), "rev.csv", "platts_excel")
    p = g_read.provenance_global(s, "iron_ore_fines_cfr_china_benchmark", None, "1405/09/11")
    assert p["kind"] == "global" and p["value"] == 102.10 and p["unit"] == "USD/dmt"
    ev = p["evidence"]
    assert ev["type"] == "import_file" and ev["file_name"] == "platts_long.csv"
    assert ev["row_ref"] == "E3" and ev["preset"] == "platts_excel" and ev["imported_by"] == "ed"
    assert [(r["value"], r["status"]) for r in ev["revisions"]] == [(102.10, "current"),
                                                                     (102.35, "pending")]
    assert ev["evidence_file"] is None and p["attribution"].startswith("Source: S&P")
    with pytest.raises(g_read.NotFound):  # daily instrument, no value that day
        g_read.provenance_global(s, "iron_ore_fines_cfr_china_benchmark", None, "1405/09/09")


# --- chain integration -----------------------------------------------------------------

def _ore_world(s):
    from test_metrics_fixtures import build_world
    build_world(s)
    s.add(PriceObs(product_id=s.scalar(select(Product.id).where(Product.code == "ore")),
                   source="global", basis="ex_vat", location="", gdate=to_gregorian("1405/08/06"),
                   jyear=1405, jmonth=8, price=999, currency="USD"))
    s.add(PriceObs(product_id=s.scalar(select(Product.id).where(Product.code == "rebar")),
                   source="global", basis="ex_vat", location="", gdate=to_gregorian("1405/08/06"),
                   jyear=1405, jmonth=8, price=500, currency="USD"))
    s.commit()
    csv = ("Symbol,Bate,Assess Date,Value\n"
           "IODBZ00,c,2026-10-28,100\n"    # 1405/08/06, free dollar 2,000,000
           "IODBZ00,c,2026-11-12,110\n")   # 1405/08/21, free dollar 2,200,000
    apply(s, csv.encode(), "ore.csv", "platts_excel")


def test_chain_global_prices(seeded_session):
    s = seeded_session
    _ore_world(s)
    m = prices.monthly_prices(s, "global")
    assert m["ore"]["1405/08"] == pytest.approx((100 * 2_000_000 + 110 * 2_200_000) / 2)
    assert m["rebar"]["1405/08"] == pytest.approx(500 * 2_000_000)  # no series data: manual
    usd = prices.price_series(s, ("ore", "rebar"), "global", "usd", "month", None, None)
    by = {x["key"]: x["data"] for x in usd["series"]}
    i = usd["x"].index("1405/08")
    assert by["ore"][i] == pytest.approx(105) and by["rebar"][i] == pytest.approx(500)
    day = prices.price_series(s, ("ore",), "global", "rial", "day", None, None)
    assert day["x"] == ["1405/08/06", "1405/08/21"]
    assert day["series"][0]["data"] == [200_000_000, 242_000_000]
    p = prov.provenance_price(s, "ore", "global", "1405/08", None)
    assert p["value"] == 221_000_000 and p["evidence"]["type"] == "global_series"
    assert [r["fx_rate"] for r in p["evidence"]["rows"]] == [2_000_000, 2_200_000]
    assert "مشتق" in p["method_fa"] and p["components"][0]["ref"]["kind"] == "global"
    assert prov.provenance_price(s, "rebar", "global", "1405/08", None)["evidence"]["type"] == \
        "manual"


def test_chain_monthly_instrument_uses_month_rate(seeded_session):
    s = seeded_session
    _ore_world(s)
    io_, wb = inst(s, "IODBZ00"), inst(s, "IRON_ORE")
    io_.is_primary, wb.is_primary = False, True
    s.commit()
    apply(s, gf.world_bank_xlsx(), "wb.xlsx", "world_bank_pink_sheet")
    m = prices.monthly_prices(s, "global")["ore"]
    assert m["1405/08"] == pytest.approx(90.6 * 2_100_000)  # 2026M11 on 2026-11-01 = 1405/08/10


def test_chain_month_with_spec_break_uses_post_break_values(seeded_session):
    s = seeded_session
    add_fx(s, "1404/10/01", 1_000_000)
    s.commit()
    csv = ("Symbol,Bate,Assess Date,Value\n"
           "IODBZ00,c,2025-12-30,105\n"    # 1404/10/09, 62% Fe
           "IODBZ00,c,2026-01-05,100\n"    # 1404/10/15, 61% Fe (break 2026-01-02)
           "IODBZ00,c,2026-01-06,102\n")
    apply(s, csv.encode(), "brk.csv", "platts_excel")
    usd = prices.price_series(s, ("ore",), "global", "usd", "month", None, None)
    i = usd["x"].index("1404/10")
    assert usd["series"][0]["data"][i] == pytest.approx(101)
    p = prov.provenance_price(s, "ore", "global", "1404/10", None)
    assert [r["used"] for r in p["evidence"]["rows"]] == [False, True, True]
    assert "کنار گذاشته" in p["method_fa"]


# --- API -------------------------------------------------------------------------------

def _post_import(c, content, name, preset, dry_run="true", **extra):
    return c.post("/api/admin/global/import",
                  data={"preset": preset, "dry_run": dry_run, **extra},
                  files={"file": (name, content, "application/octet-stream")})


def test_api_roles_and_flow(app_db):
    s = app_db
    c = client()
    login(c, "vi")
    assert c.get("/api/global/series").status_code == 200
    r = _post_import(c, gf.fixture("platts_long.csv"), "p.csv", "platts_excel")
    assert r.status_code == 403
    assert c.get("/api/admin/global/imports").status_code == 403
    assert c.get("/api/admin/global/template").status_code == 403

    e = client()
    login(e, "ed")
    r = _post_import(e, gf.fixture("platts_long.csv"), "p.csv", "platts_excel")
    assert r.status_code == 200 and r.json()["import_id"] is None and r.json()["inserted"] == 6
    assert count(s, MktImport) == 0
    r = _post_import(e, gf.fixture("platts_long.csv"), "p.csv", "platts_excel", "false")
    body = r.json()
    assert r.status_code == 200 and body["import_id"] and body["unknown_symbols"] == ["ZZXQA00"]
    r = _post_import(e, gf.fixture("platts_long.csv"), "p.csv", "platts_excel")
    assert r.status_code == 409 and "قبلاً" in r.json()["detail"]
    r = _post_import(e, b"Name,Amount\nx,1\n", "x.csv", "generic")
    assert r.status_code == 422 and "«Name»" in r.json()["detail"]
    r = _post_import(e, b"x", "x.csv", "nope")
    assert r.status_code == 422
    r = _post_import(e, gf.fixture("platts_long_revised.csv"), "r.csv", "platts_excel", "false")
    assert r.json()["revised"] == 1

    imports = e.get("/api/admin/global/imports").json()
    assert [i["file_name"] for i in imports] == ["r.csv", "p.csv"]
    assert {"id", "file_name", "sha256", "preset", "provider", "imported_by", "imported_at",
            "inserted", "unchanged", "revised", "rejected"} <= set(imports[0])
    assert "licence" not in imports[0]
    revs = e.get("/api/admin/global/revisions").json()
    assert len(revs) == 1 and revs[0]["new_value"] == 102.35
    assert c.post(f"/api/admin/global/revisions/{revs[0]['id']}/accept").status_code == 403
    r = e.post(f"/api/admin/global/revisions/{revs[0]['id']}/accept")
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    assert e.post(f"/api/admin/global/revisions/{revs[0]['id']}/reject").status_code == 409
    assert e.post("/api/admin/global/revisions/99999/accept").status_code == 404
    assert e.get("/api/admin/global/revisions?status=accepted").json()[0]["id"] == revs[0]["id"]
    assert e.get("/api/admin/global/revisions?status=bad").status_code == 422

    lst = c.get("/api/global/series").json()
    assert lst[0]["latest"]["value"] == 100.9  # 2026-12-04 from the second file
    d = c.get("/api/global/series/iron_ore_fines_cfr_china_benchmark",
              params={"from": "1405/09/11", "to": "1405/09/11"}).json()
    assert d["x"] == ["1405/09/11"] and d["values"] == [102.35]
    assert d["corrected"] == ["1405/09/11"]
    assert c.get("/api/global/series/nope").status_code == 404
    assert c.get("/api/global/series/iron_ore_fines_cfr_china_benchmark",
                 params={"from": "bad"}).status_code == 422
    pv = c.get("/api/provenance", params={"kind": "global",
                                           "series": "iron_ore_fines_cfr_china_benchmark",
                                           "day": "1405/09/11"}).json()
    assert pv["value"] == 102.35 and pv["evidence"]["file_name"] == "r.csv"
    assert [r["status"] for r in pv["evidence"]["revisions"]] == ["superseded", "current"]
    assert c.get("/api/provenance", params={"kind": "global"}).status_code == 422
    audit = [a for (a,) in s.execute(sa.text(
        "select action from audit_log where action like 'global.%' order by id"))]
    assert audit == ["global.import", "global.import", "global.revision.accept"]


def test_api_manual_and_template(app_db):
    e = client()
    login(e, "ed")
    i = inst(app_db, "ME:BILLET_FOB_IRAN")
    r = e.post("/api/admin/global/manual",
               data={"instrument_id": i.id, "date": "1405/09/14", "value": "452"})
    assert r.status_code == 422 and "سند" in r.json()["detail"]
    r = e.post("/api/admin/global/manual",
               data={"instrument_id": i.id, "date": "1405/09/14", "value": "452"},
               files={"evidence": ("note.pdf", PDF, "application/pdf")})
    assert r.status_code == 200 and r.json()["inserted"] == 1 and r.json()["import_id"]
    r = e.post("/api/admin/global/manual",
               data={"instrument_id": i.id, "date": "14/09/1405", "value": "452"},
               files={"evidence": ("note.pdf", PDF, "application/pdf")})
    assert r.status_code == 422
    r = e.get("/api/admin/global/template")
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    assert [c.value for c in wb["data"][1]] == ["provider", "symbol", "bate", "assess_date",
                                                "value", "currency", "uom", "basis",
                                                "calc_type", "note"]
    guide = wb["راهنما"]
    assert guide.sheet_view.rightToLeft
    symbols = {row[3] for row in guide.iter_rows(values_only=True)}
    assert {"IODBZ00", "MB-IRO-0013", "PIORECRUSDM"} <= symbols
    out = importer.import_file(app_db, r.content, "template.xlsx", "generic", "ed")
    assert out["rows"] == 0  # the unchanged template has no rows


def test_api_global_prices_and_ratios(app_db):
    s = app_db
    s.add(PriceObs(product_id=s.scalar(select(Product.id).where(Product.code == "ore")),
                   source="global", basis="ex_vat", location="", gdate=to_gregorian("1405/08/06"),
                   jyear=1405, jmonth=8, price=999, currency="USD"))
    s.commit()
    apply(s, b"Symbol,Bate,Assess Date,Value\nIODBZ00,c,2026-10-28,100\nIODBZ00,c,2026-11-12,110\n",
          "ore.csv", "platts_excel")
    c = client()
    login(c, "vi")
    r = c.get("/api/series/prices", params={"source": "global", "products": "ore",
                                             "unit": "usd"}).json()
    i = r["x"].index("1405/08")
    assert r["series"][0]["data"][i] == pytest.approx(105)
    r = c.get("/api/series/prices", params={"source": "global", "products": "ore"}).json()
    assert r["series"][0]["data"][r["x"].index("1405/08")] == 221_000_000
    r = c.get("/api/ratios/pair", params={"a": "ore", "b": "billet", "source_a": "global",
                                           "source_b": "ime"}).json()
    ratio = r["series"][0]["data"][r["x"].index("1405/08")]
    assert ratio == pytest.approx(221_000_000 / 875_000_000, abs=1e-3)
    pv = c.get("/api/provenance", params={"kind": "price", "product": "ore", "source": "global",
                                           "ym": "1405/08"}).json()
    assert pv["value"] == 221_000_000 and pv["evidence"]["type"] == "global_series"
    pr = c.get("/api/provenance", params={"kind": "ratio", "product": "ore", "source": "global",
                                           "ym": "1405/08", "b": "billet",
                                           "source_b": "ime"}).json()
    assert "مشتق" in pr["method_fa"]
    fr = {f["source"]: f for f in c.get("/api/meta").json()["freshness"]}
    assert fr["global"]["last_date"] == "1405/08/21"


# --- MCP -------------------------------------------------------------------------------

def test_mcp_get_global_series(app_db):
    from orechain.mcp import tools
    apply(app_db, gf.fixture("platts_long.csv"), "p.csv", "platts_excel")
    lst = tools.TOOLS["get_global_series"].run({})
    assert len(lst["items"]) == 24
    one = tools.TOOLS["get_global_series"].run({"code": "scrap_hms8020_cfr_turkey"})
    assert one["values"] == [372.5, 375.0] and one["instrument"]["symbol"] == "TS01011"
    with pytest.raises(Exception):
        tools.TOOLS["get_global_series"].run({"code": "nope"})
    p = tools.TOOLS["get_provenance"].run({"kind": "global",
                                           "series": "scrap_hms8020_cfr_turkey",
                                           "day": "1405/09/12"})
    assert p["value"] == 375.0
    from orechain.mcp import sql as mcp_sql
    assert mcp_sql.DENIED_TABLES == {"users", "audit_log", "api_token"}
    rows = mcp_sql.run_query("select count(*) from mkt_obs where status = 'current'", 10)
    assert rows["rows"][0][0] == 6


# --- collectors (mocked transports; no network) ----------------------------------------

def _handler(seen: list, status: dict | None = None):
    status = status or {}

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        host = req.url.host
        assert req.headers["user-agent"] == "orechain-monitor/0.1"
        if host in status:
            return httpx.Response(status[host], text="no")
        if host == "fred.stlouisfed.org":
            sid = req.url.params["id"]
            return httpx.Response(200, content=gf.fixture(f"fred_{sid}.csv"))
        if host == "data-api.ecb.europa.eu":
            if "CNY" in req.url.path:
                return httpx.Response(200, content=gf.fixture("ecb_cny_csvdata.csv"))
            body = gf.fixture("ecb_cny_csvdata.csv").replace(b"CNY", b"TRY")
            return httpx.Response(200, content=body)
        if host == "thedocs.worldbank.org":
            return httpx.Response(200, content=gf.world_bank_xlsx())
        raise AssertionError(f"unexpected host {host}")
    return handle


@pytest.fixture
def no_wait(monkeypatch):
    monkeypatch.setattr(collectors, "MIN_INTERVAL_S", 0)


def test_collectors_import_through_pipeline(seeded_session, no_wait, capsys):
    s = seeded_session
    seen: list = []
    reps = collectors.collect(collectors.SOURCES, transport=httpx.MockTransport(_handler(seen)))
    assert [(r.source, r.status, r.new) for r in reps] == [("worldbank", "ok", 6),
                                                           ("fred", "ok", 10), ("ecb", "ok", 6)]
    assert [r.url.host for r in seen] == ["thedocs.worldbank.org", "fred.stlouisfed.org",
                                          "fred.stlouisfed.org", "data-api.ecb.europa.eu",
                                          "data-api.ecb.europa.eu"]
    assert "cosd" not in seen[1].url.params  # no values yet: whole history
    s.expire_all()
    imps = s.scalars(select(MktImport).order_by(MktImport.id)).all()
    assert {i.kind for i in imps} == {"collector"} and imps[0].imported_by == "collector"
    assert imps[1].source_url.startswith("https://fred.stlouisfed.org/graph/fredgraph.csv?id=")
    assert values(s, "PIORECRUSDM")["2026-11-01"] == 93.42
    runs = s.scalars(select(CollectorRun).order_by(CollectorRun.id)).all()
    assert [(r.collector, r.status) for r in runs] == [("global_worldbank", "ok"),
                                                       ("global_fred", "ok"),
                                                       ("global_ecb", "ok")]

    seen.clear()  # second run: same files -> nothing new; windowed requests
    reps = collectors.collect(("fred", "ecb"), transport=httpx.MockTransport(_handler(seen)),
                              today=date(2026, 12, 16))
    assert [r.status for r in reps] == ["empty", "empty"]
    assert seen[0].url.params["cosd"] == "2026-10-01"
    assert seen[2].url.params["startPeriod"] == "2026-10-01"
    assert count(s, MktImport) == 5


def test_collector_refusal_is_clean(seeded_session, no_wait):
    s = seeded_session
    seen: list = []
    reps = collectors.collect(("fred", "ecb"), transport=httpx.MockTransport(
        _handler(seen, {"fred.stlouisfed.org": 403})))
    fred, ecb = reps
    assert fred.status == "refused" and fred.error == "refused: HTTP 403 from fred.stlouisfed.org"
    assert ecb.status == "ok"
    assert sum(r.url.host == "fred.stlouisfed.org" for r in seen) == 1  # stopped, no retry
    run = s.scalars(select(CollectorRun).where(CollectorRun.collector == "global_fred")).one()
    assert run.status == "failed" and run.error.startswith("refused: HTTP 403")
    assert count(s, MktObs, MktObs.instrument_id == inst(s, "DEXCHUS").id) == 0

    seen.clear()
    reps = collectors.collect(("worldbank",), transport=httpx.MockTransport(
        _handler(seen, {"thedocs.worldbank.org": 500})))
    assert reps[0].status == "failed" and "HTTP 500" in reps[0].error and len(seen) == 1
    for code in (401, 429, 451):
        reps = collectors.collect(("worldbank",), transport=httpx.MockTransport(
            _handler([], {"thedocs.worldbank.org": code})))
        assert reps[0].status == "refused"


def test_collector_cli_exit_code(seeded_session, no_wait, monkeypatch, capsys):
    from orechain import cli
    real = collectors.Http
    mock = httpx.MockTransport(_handler([], {"data-api.ecb.europa.eu": 403}))
    monkeypatch.setattr(collectors, "Http", lambda transport=None: real(mock))
    rc = cli.main(["collect", "global", "--source", "ecb"])
    out = capsys.readouterr()
    assert rc == 1 and "REFUSED" in out.out and "HTTP 403" in out.err


def test_scheduler_global_job(seeded_session, no_wait, monkeypatch, tmp_path):
    from orechain import scheduler as sch
    cfg = sch.load_config(env={}, data_dir=tmp_path, env_file=None)
    assert "global" in cfg.enabled and cfg.global_sources == ("worldbank", "fred", "ecb")
    assert cfg.jobs["global"].times[0].strftime("%H:%M") == "21:00"
    cfg2 = sch.load_config(env={"ORECHAIN_SCHED_GLOBAL_SOURCES": "fred",
                                "ORECHAIN_SCHED_GLOBAL_WB_FROM_DAY": "5"},
                           data_dir=tmp_path, env_file=None)
    assert cfg2.global_sources == ("fred",) and cfg2.global_wb_from_day == 5
    with pytest.raises(ValueError):
        sch.load_config(env={"ORECHAIN_SCHED_GLOBAL_SOURCES": "platts"}, data_dir=tmp_path,
                        env_file=None)
    seen: list = []
    t = httpx.MockTransport(_handler(seen))
    assert not collectors.wb_due(date(2026, 12, 2), 3)
    assert collectors.wb_due(date(2026, 12, 16), 3)
    assert collectors.run_scheduled(("worldbank", "fred"), 3, date(2026, 12, 16), t) == 0
    assert not collectors.wb_due(date(2026, 12, 17), 3)  # fetched this month
    seen.clear()
    collectors.run_scheduled(("worldbank", "fred"), 3, date(2026, 12, 17), t)
    assert {r.url.host for r in seen} == {"fred.stlouisfed.org"}


# --- migration -------------------------------------------------------------------------

def test_migration_0003(tmp_settings):
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from orechain.cli import alembic_config
    cfg = alembic_config()
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    engine = db.get_engine()
    names = set(sa.inspect(engine).get_table_names())
    tables = {"mkt_series", "mkt_instrument", "mkt_spec_version", "mkt_import", "mkt_obs"}
    assert tables <= names and not any("licen" in n for n in names)
    with engine.connect() as conn:
        mc_ = MigrationContext.configure(conn, opts={"compare_type": True})
        assert compare_metadata(mc_, Base.metadata) == []
    command.downgrade(cfg, "0002")
    names = set(sa.inspect(engine).get_table_names())
    assert not tables & names and "api_token" in names
    command.upgrade(cfg, "head")
    assert tables <= set(sa.inspect(engine).get_table_names())
