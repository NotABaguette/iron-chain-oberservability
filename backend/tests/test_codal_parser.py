"""Codal report parsing and resolution on saved fixtures (no network)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import func, select

from orechain.core.rawstore import save_raw
from orechain.models import (CodalFact, CodalLetter, Company, CompanyEnergyMonth,
                             CompanyInputMonth, CompanyMonth, Product)
from orechain.parsers.codal import parse_html, parse_letter, remap, unmapped_codal
from orechain.parsers.codal.detect import analyze, extract_datasource
from orechain.parsers.codal.resolve import resolve_company

FIX = Path(__file__).parent / "fixtures" / "codal"
FKHZ_1405_08 = FIX / "fkhz_1405_08_1643680.html"
FKHZ_SIG = ("PAS[P:pqra|A:pqa|CMYL:pqra|S];BRM[PACMYL:qra];ENE[PACMYL:qra|F:q|N];"
            "SUC[PACMYLF:fra];DSC")


def _html(path: Path = FKHZ_1405_08) -> str:
    return path.read_text(encoding="utf-8")


def _company(s, ticker="فخوز") -> Company:
    return s.scalar(select(Company).where(Company.ticker == ticker))


def _letter(s, company, tracing, content: bytes, period_end="1405/08/30",
            publish="1405/09/04 13:38:49", amendment=False) -> CodalLetter:
    doc = save_raw(s, "codal", f"letter/{tracing}", content)
    lt = CodalLetter(tracing_no=tracing, company_id=company.id, title="t",
                     period_end=period_end, jyear=int(period_end[:4]),
                     jmonth=int(period_end[5:7]), period_months=1, publish_dt=publish,
                     is_amendment=amendment, parse_status="pending", raw_document_id=doc.id)
    s.add(lt)
    s.flush()
    return lt


def _rows(s, raw_name, market):
    return s.scalars(select(CompanyMonth).where(CompanyMonth.raw_name == raw_name,
                                                CompanyMonth.market == market)).all()


@pytest.fixture
def fkhz(seeded_session):
    s = seeded_session
    company = _company(s)
    lt = _letter(s, company, 1643680, FKHZ_1405_08.read_bytes())
    assert parse_letter(s, lt) == "parsed"
    resolve_company(s, company)
    s.commit()
    return s, company, lt


def test_signature_from_header_text():
    layout = analyze(extract_datasource(_html()))
    assert layout.signature == FKHZ_SIG
    assert layout.problems == []
    assert layout.period_end == "1405/08/30" and layout.year_end == "1405/12/29"


def test_khuzestan_aban_1405_figures(fkhz):
    s, company, lt = fkhz
    assert lt.format_sig == FKHZ_SIG
    billet = _rows(s, "بلوم ، بیلت", "domestic")
    assert len(billet) == 1
    b = billet[0]
    assert (b.jyear, b.jmonth) == (1405, 8)
    assert b.prod_qty == 176_818
    assert b.sales_qty == 126_117
    assert b.sales_amount == 103_592_820
    assert b.rate == pytest.approx(821_402_507, rel=1e-6)
    assert b.derivation == "month_column"
    assert b.product_id == s.scalar(select(Product.id).where(Product.code == "billet"))
    slab = _rows(s, "اسلب", "domestic")[0]
    assert slab.sales_qty == 128_938
    assert slab.rate == pytest.approx(937_054_173, rel=1e-6)
    assert slab.product_id == s.scalar(select(Product.id).where(Product.code == "slab"))
    exp_billet = _rows(s, "بلوم ، بیلت", "export")[0]
    assert exp_billet.sales_qty == 17_145
    assert exp_billet.rate == pytest.approx(753_318_460, rel=1e-6)
    names = {r.raw_name for r in s.scalars(select(CompanyMonth))}
    assert {"آهن اسفنجی", "گندله"} <= names


def test_export_slab_without_sales_has_null_rate(fkhz):
    s, _, _ = fkhz
    row = _rows(s, "اسلب", "export")[0]
    assert row.sales_qty in (0, None)
    assert row.rate is None
    # domestic DRI: production but zero sales -> NULL rate, not zero
    dri = _rows(s, "آهن اسفنجی", "domestic")[0]
    assert dri.prod_qty == 267_863 and dri.rate is None


def test_energy_and_inputs(fkhz):
    s, _, _ = fkhz
    elec = s.scalar(select(CompanyEnergyMonth).where(CompanyEnergyMonth.carrier == "elec"))
    assert elec.qty == 412_434 and elec.unit == "مگاوات ساعت"
    gas = s.scalar(select(CompanyEnergyMonth).where(CompanyEnergyMonth.carrier == "gas"))
    assert gas.qty == 98_568_288
    assert gas.rate == pytest.approx(244_329, rel=1e-5)
    ore = s.scalar(select(CompanyInputMonth).where(CompanyInputMonth.raw_name == "سنگ آهن"))
    assert ore.origin == "domestic" and ore.qty == 279_582
    assert ore.amount == 42_601_084
    assert ore.product_id == s.scalar(select(Product.id).where(Product.code == "concentrate"))
    pellet = s.scalar(select(CompanyInputMonth).where(
        CompanyInputMonth.raw_name == "گندله خریداری"))
    assert pellet.qty == 37_371


def test_facts_are_long_format(fkhz):
    s, _, lt = fkhz
    f = s.scalar(select(CodalFact).where(
        CodalFact.letter_id == lt.tracing_no, CodalFact.table_alias == "ProductionAndSales",
        CodalFact.row_label == "بلوم ، بیلت", CodalFact.market == "domestic",
        CodalFact.col_group == "month", CodalFact.measure == "rate"))
    assert f.value == 821_402_507 and f.unit == "rial/تن"


def test_reparse_is_idempotent(fkhz):
    s, company, lt = fkhz
    n_facts = s.scalar(select(func.count()).select_from(CodalFact))
    n_rows = s.scalar(select(func.count()).select_from(CompanyMonth))
    assert parse_letter(s, lt) == "parsed"
    resolve_company(s, company)
    s.commit()
    assert s.scalar(select(func.count()).select_from(CodalFact)) == n_facts
    assert s.scalar(select(func.count()).select_from(CompanyMonth)) == n_rows


def test_amendment_supersedes_original(seeded_session):
    from orechain.collectors.codal_search import mark_supersession
    s = seeded_session
    company = _company(s)
    original = _letter(s, company, 100, FKHZ_1405_08.read_bytes(),
                       publish="1405/09/04 13:38:49")
    # the amendment: same period, published later, one figure changed
    ds_html = _html().replace('"value":"126117"', '"value":"126118"', 1)
    amended = _letter(s, company, 200, ds_html.encode("utf-8"),
                      publish="1405/09/20 10:00:00", amendment=True)
    mark_supersession(s, company.id)
    assert original.superseded_by == 200 and amended.superseded_by is None
    for lt in (original, amended):
        parse_letter(s, lt)
    resolve_company(s, company)
    s.commit()
    rows = _rows(s, "بلوم ، بیلت", "domestic")
    assert len(rows) == 1 and rows[0].letter_id == 200


def test_unknown_structure_needs_review(seeded_session):
    html = _html().replace("دوره یک ماهه منتهی به", "ستون ناشناخته")
    status, sig, facts, note = parse_html(html)
    assert status == "needs_review" and facts == []
    assert "?" in sig and "unknown structure" in note
    # through the DB as well
    s = seeded_session
    lt = _letter(s, _company(s), 300, html.encode("utf-8"))
    assert parse_letter(s, lt) == "needs_review"
    assert lt.parse_note and lt.format_sig == sig
    assert s.scalar(select(func.count()).select_from(CodalFact)) == 0


def test_page_without_datasource_is_deferred(seeded_session):
    html = "<html><body><table><tr><td>گزارش قدیمی</td></tr></table></body></html>"
    assert parse_html(html)[0] == "deferred"
    s = seeded_session
    lt = _letter(s, _company(s), 400, html.encode("utf-8"))
    assert parse_letter(s, lt) == "deferred"


def test_codal_error_page_is_failed_and_queued_for_refetch(seeded_session):
    html = ("<html><body>متاسفانه سیستم با خطا مواجه شده است. خطای ناشناخته‌ای رخ داده است."
            " کد پیگیری خطا: x</body></html>")
    assert parse_html(html)[0] == "failed"
    s = seeded_session
    lt = _letter(s, _company(s), 401, html.encode("utf-8"))
    assert parse_letter(s, lt) == "failed"
    assert lt.raw_document_id is None


def test_ytd_diff_when_no_month_group(seeded_session):
    """A format without the one-month group: values derived from year-to-date differences."""
    ds = extract_datasource(_html())
    lay = analyze(ds)
    pas = lay.tables["ProductionAndSales"]
    month_cols = {c for c, col in pas.columns.items() if col.group == "M"}
    for tb in ds["sheets"][0]["tables"]:
        if tb["aliasName"] == "ProductionAndSales":
            tb["cells"] = [c for c in tb["cells"] if c["columnSequence"] not in month_cols]
    from orechain.parsers.codal import monthly_v4
    sig = analyze(ds).signature
    monthly_v4.ACCEPTS[sig] = "test-only"
    try:
        html = "<script>var datasource = " + json.dumps(ds, ensure_ascii=False) + ";</script>"
        s = seeded_session
        company = _company(s)
        lt = _letter(s, company, 500, html.encode("utf-8"))
        assert parse_letter(s, lt) == "parsed"
        resolve_company(s, company)
        s.commit()
        b = _rows(s, "بلوم ، بیلت", "domestic")[0]
        assert b.derivation == "ytd_diff"
        assert b.sales_qty == 379_328 - 253_211  # ytd - corrected ytd to previous month
        assert b.sales_amount == 264_328_987 - 160_736_167
    finally:
        monthly_v4.ACCEPTS.pop(sig, None)


def test_remap_and_unmapped(fkhz):
    s, _, _ = fkhz
    out = remap(s)
    assert out["company_month"]["unmapped"] == 0
    assert out["company_input_month"]["mapped"] >= 2
    assert unmapped_codal(s, 10) == []


def test_title_parsing():
    from orechain.collectors.codal_search import parse_title
    assert parse_title("گزارش فعالیت ماهانه دوره ۱ ماهه منتهی به  ۱۴۰۵/۰۸/۳۰") == \
        ("1405/08/30", 1, False)
    assert parse_title("گزارش فعالیت ماهانه دوره ۱ ماهه منتهی به  ۱۴۰۵/۰۷/۳۰(اصلاحیه)") == \
        ("1405/07/30", 1, True)
