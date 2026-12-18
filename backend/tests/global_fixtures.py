"""Synthetic global-market export files, shaped like the exports described in
docs/global-sources-research.md (values are made up; real samples from the owner's
subscriptions, with values blanked, should replace them).

CSV fixtures live in tests/fixtures/global/; workbooks are built here with openpyxl.
"""
from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook

FIXTURES = Path(__file__).parent / "fixtures" / "global"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def _book(sheets: list[tuple[str, list[list]]]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets:
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def platts_wide_xlsx() -> bytes:
    """Platts Excel Add-In time series: label rows (Symbol / Description / Bate), then one
    row per assessment date; an unknown code column."""
    return _book([("Platts", [
        ["Symbol", "IODBZ00", "STCBM00", "QQZZB00"],
        ["Description", "IODEX Iron Ore Fines 61% Fe CFR China", "Rebar FOB Turkey",
         "Not in the catalog"],
        ["Bate", "c", "c", "c"],
        ["Assess Date"],
        [datetime(2026, 12, 7), 99.85, 552.0, 1.0],
        [datetime(2026, 12, 8), 100.40, None, 1.0],
        [datetime(2026, 12, 9), 100.15, 554.5, 1.0],
    ])])


def fastmarkets_long_xlsx() -> bytes:
    """Fastmarkets Excel add-in export: Symbol, Description, AssessmentDate, Low/Mid/High,
    Currency, UnitOfMeasure, Correction, PreliminaryPrice, PricingRationale."""
    head = ["Symbol", "Description", "AssessmentDate", "Low", "Mid", "High", "Currency",
            "UnitOfMeasure", "Correction", "PreliminaryPrice", "PricingRationale"]
    conc = "Iron ore 65% Fe concentrate, cfr Qingdao, $/dmt"
    hrc = "Steel hot-rolled coil, export, fob main port China, $/tonne"
    return _book([("Prices", [
        ["Fastmarkets price export", None, "generated 2026-12-10"],
        [],
        head,
        ["MB-IRO-0013", conc, datetime(2026, 12, 7), 117.9, 118.1, 118.3, "USD",
         "dry metric tonne", False, False, "Index"],
        ["MB-IRO-0013", conc, datetime(2026, 12, 8), 118.2, 118.4, 118.6, "USD",
         "dry metric tonne", False, False, "Index"],
        ["MB-IRO-0013", conc, datetime(2026, 12, 9), 118.0, 118.2, 118.4, "USD",
         "dry metric tonne", True, False, "Index corrected"],
        ["MB-STE-0144", hrc, datetime(2026, 12, 4), 455, 460, 465, "USD", "tonne", False,
         False, "Offers"],
        ["MB-STE-0144", hrc, datetime(2026, 12, 9), 452, 457.5, 463, "USD", "tonne", False,
         True, "Preliminary"],
        ["MB-QQQ-9999", "Not in the catalog", datetime(2026, 12, 9), 1, 2, 3, "USD", "tonne",
         False, False, None],
    ])])


def fastmarkets_wide_xlsx() -> bytes:
    """Fastmarkets dashboard download: one column per symbol and bate."""
    return _book([("Sheet1", [
        ["Date", "MB-IRO-0008 Low", "MB-IRO-0008 Mid", "MB-IRO-0008 High", "MB-IRO-0191 Mid"],
        [datetime(2026, 12, 8), 101.0, 101.2, 101.4, 99.6],
        [datetime(2026, 12, 9), 100.7, 100.9, 101.1, 99.3],
    ])])


def generic_xlsx(rows: list[list] | None = None) -> bytes:
    """The generic template's columns, filled in (Jalali and ISO dates)."""
    head = ["provider", "symbol", "bate", "assess_date", "value", "currency", "uom", "basis",
            "calc_type", "note"]
    rows = rows if rows is not None else [
        ["metal_expert", "ME:BILLET_FOB_IRAN", "value", "1405/09/14", 452, "USD", "t",
         "FOB Bandar Abbas", "assessment", "weekly report"],
        ["metal_expert", "ME:BILLET_FOB_IRAN", "value", "1405/09/21", 455, "USD", "t",
         "FOB Bandar Abbas", "assessment", None],
        ["fastmarkets", "MB-STE-0782", "mid", "2026-12-04", 450, "USD", "t", None, None, None],
    ]
    return _book([("data", [head, *rows])])


def world_bank_xlsx(nov: float = 90.6) -> bytes:
    """CMO-Historical-Data-Monthly.xlsx, sheet "Monthly Prices": title rows, a names row,
    a units row, then ``YYYYMmm`` rows; many other commodities."""
    names = [None, "Crude oil, average", "Coal, Australian", "Iron ore, cfr spot", "Copper",
             "Steel, rebar"]
    units = [None, "($/bbl)", "($/mt)", "($/dmtu)", "($/mt)", "($/mt)"]
    data = [
        ["2026M06", 71.2, 112.0, 96.4, 9612.0, "…"],
        ["2026M07", 72.8, 110.5, 97.6, 9701.0, "…"],
        ["2026M08", 70.1, 108.9, 98.1, 9555.0, "…"],
        ["2026M09", 69.4, 107.2, 95.2, 9480.0, "…"],
        ["2026M10", 68.9, 109.4, 94.9, 9530.0, "…"],
        ["2026M11", 67.5, 111.3, nov, 9601.0, "…"],
    ]
    return _book([
        ("AFOSHEET", [["Commodity price data, see the Monthly Prices sheet"]]),
        ("Monthly Prices", [
            ["World Bank Commodity Price Data (The Pink Sheet)"],
            ["Monthly prices in nominal US dollars, 1960 to present"],
            ["(monthly series are available only in nominal US dollar terms)"],
            ["Updated on December 2, 2026"],
            names, units, *data]),
    ])
