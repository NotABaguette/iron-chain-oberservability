"""One test per accepted Codal report signature, on saved pages (no network)."""
from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select

from orechain.core.rawstore import save_raw
from orechain.models import CodalLetter, Company, CompanyEnergyMonth, CompanyMonth, Product
from orechain.parsers.codal import monthly_v4, parse_letter
from orechain.parsers.codal.detect import analyze, extract_datasource
from orechain.parsers.codal.resolve import resolve_company

FIX = Path(__file__).parent / "fixtures" / "codal"

# (file, tracing, period end, signature, {(raw_name, market): (sales_qty, rate)})
CASES = [
    ("fkhz_1397_03_449686_v1.html", 449686, "1397/03/31", "PRD[P:pqra|A:pqa|CMY:pqra];DSC",
     {("بلوم و بیلت", "domestic"): (54_284, 22_962_733),
      ("بلوم و بیلت", "export"): (130_376, 21_515_394),
      ("اسلب", "domestic"): (31_472, 23_722_897)}),
    ("fkhz_1399_01_625128_v2.html", 625128, "1399/01/31", "PAS[P:pqra|A:pqa|CMYL:pqra|S];DSC",
     {("بلوم و بیلت", "domestic"): (159_499, 45_688_600),
      ("بلوم و بیلت", "export"): (62_728, 54_819_347),
      ("اسلب", "export"): (39_646, 53_390_834)}),
    ("fkhz_1401_07_950463_v3.html", 950463, "1401/07/30",
     "PAS[P:pqra|A:pqa|CMYL:pqra|S];ENE[PACMY:qra|L:qa|F:q|N];DSC",
     {("بلوم ، بیلت", "domestic"): (124_518, 127_174_071),
      ("بلوم ، بیلت", "export"): (47_965, 121_138_413)}),
    ("fkhz_1403_05_1239088_v3.html", 1239088, "1403/05/31",
     "PAS[P:pqra|A:pqa|CMYL:pqra|S];ENE[PACMY:qra|L:qa|F:q|N];DSC",
     {("بلوم ، بیلت", "domestic"): (31_074, 226_431_840),
      ("بلوم ، بیلت", "export"): (26_924, 206_461_336)}),
]


@pytest.mark.parametrize("fname,tracing,period_end,sig,expected", CASES,
                         ids=[c[0] for c in CASES])
def test_accepted_signature(seeded_session, fname, tracing, period_end, sig, expected):
    html = (FIX / fname).read_text(encoding="utf-8")
    layout = analyze(extract_datasource(html))
    assert layout.signature == sig and monthly_v4.accepts(sig)
    s = seeded_session
    company = s.scalar(select(Company).where(Company.ticker == "فخوز"))
    doc = save_raw(s, "codal", f"letter/{tracing}", html.encode("utf-8"))
    lt = CodalLetter(tracing_no=tracing, company_id=company.id, title="t", period_end=period_end,
                     jyear=int(period_end[:4]), jmonth=int(period_end[5:7]), period_months=1,
                     publish_dt="x", parse_status="pending", raw_document_id=doc.id)
    s.add(lt)
    s.flush()
    assert parse_letter(s, lt) == "parsed"
    resolve_company(s, company)
    s.commit()
    billet = s.scalar(select(Product.id).where(Product.code == "billet"))
    for (name, market), (qty, rate) in expected.items():
        row = s.scalar(select(CompanyMonth).where(CompanyMonth.raw_name == name,
                                                  CompanyMonth.market == market))
        assert row is not None, (name, market)
        assert row.sales_qty == qty
        assert row.rate == pytest.approx(rate, rel=1e-6)
        assert row.derivation == "month_column"
        if "بیلت" in name:
            assert row.product_id == billet
    if tracing == 1239088:  # 1401/07 leaves its energy table empty
        assert s.scalar(select(CompanyEnergyMonth).where(CompanyEnergyMonth.carrier == "gas"))


def test_v1_unsuffixed_row_is_domestic_with_note(seeded_session):
    test_accepted_signature(seeded_session, *CASES[0])
    s = seeded_session
    pellet = s.scalar(select(CompanyMonth).where(CompanyMonth.raw_name == "گندله"))
    assert pellet.market == "domestic" and "not stated" in pellet.check_note
    assert pellet.sales_qty == 45_082


def test_first_fiscal_month_ytd_check_is_clean(seeded_session):
    """1399/01 is the first month of the fiscal year: month = year-to-date, no note."""
    test_accepted_signature(seeded_session, *CASES[1])
    s = seeded_session
    row = s.scalar(select(CompanyMonth).where(CompanyMonth.raw_name == "بلوم و بیلت",
                                              CompanyMonth.market == "domestic"))
    assert row.check_note is None
