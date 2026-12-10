"""Excel templates for the two upload endpoints (national statistics, manual prices).

Each workbook has a first sheet ``data`` whose header row is exactly the columns the
upload reads (``uploads.STAT_COLUMNS`` / ``uploads.PRICE_COLUMNS``) and no data rows, so
the unchanged template uploads as ``{rows: 0, errors: []}``, and a second sheet
``راهنما`` (right-to-left, Persian) describing each column, the product codes from the
database and the accepted values.
"""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy.orm import Session

from orechain.api import uploads
from orechain.metrics.common import products
from orechain.models.facts import CURRENCIES, NATIONAL_MEASURES, PRICE_BASES, PRICE_SOURCES

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

BOLD = Font(bold=True)
TITLE = Font(bold=True, size=13)
HEAD_FILL = PatternFill("solid", fgColor="DDE6F0")

MEASURE_FA = {"production": "تولید", "import": "واردات", "export": "صادرات",
              "consumption": "مصرف"}
SOURCE_FA = {"bazaar": "بازار آزاد", "global": "قیمت جهانی"}
CURRENCY_FA = {"IRR": "ریال (پیش‌فرض اگر خالی بماند)", "USD": "دلار آمریکا"}
BASIS_FA = {"ex_vat": "بدون مالیات بر ارزش افزوده (پیش‌فرض اگر خالی بماند)",
            "inc_vat": "با مالیات بر ارزش افزوده (برای محاسبه، مالیات کسر می‌شود)"}

REQ, OPT = "لازم", "اختیاری"

STAT_GUIDE = {
    "product": ("کد محصول از جدول «کدهای محصول» در پایین همین برگه.", "billet"),
    "year": ("سال شمسی، چهار رقمی.", "1404"),
    "month": ("شماره ماه شمسی، از 1 تا 12.", "8"),
    "measure": ("شاخص؛ یکی از مقدارهای جدول «شاخص‌ها» در پایین همین برگه.", "production"),
    "cumulative_value": ("مقدار تجمعی از ابتدای سال تا پایان همین ماه، به تن (عدد ماهانه را "
                         "سامانه از تفاضل ماه‌ها حساب می‌کند).", "12345000"),
    "source_note": ("منبع آمار یا توضیح.", "انجمن تولیدکنندگان فولاد"),
}

PRICE_GUIDE = {
    "product": ("کد محصول از جدول «کدهای محصول» در پایین همین برگه.", "rebar"),
    "source": ("منبع قیمت؛ یکی از مقدارهای جدول «منبع» در پایین همین برگه.", "bazaar"),
    "date": ("تاریخ شمسی روز قیمت به شکل سال/ماه/روز (رقم فارسی هم پذیرفته است).",
             "1405/08/30"),
    "price": ("قیمت هر تن، عدد مثبت؛ ریالی به ریال (نه تومان) یا دلاری به دلار.", "950000000"),
    "currency": ("واحد پول؛ IRR یا USD.", "IRR"),
    "basis": ("مبنای قیمت از نظر مالیات بر ارزش افزوده؛ ex_vat یا inc_vat.", "inc_vat"),
    "location": ("محل قیمت (شهر یا بازار)؛ برای قیمت جهانی می‌تواند خالی بماند.", "اصفهان"),
    "note": ("توضیح.", ""),
}

COMMON_RULES = [
    "ردیف اول برگه data را تغییر ندهید؛ داده را از ردیف دوم همان برگه وارد کنید.",
    "فایل را با همین قالب ‎.xlsx‎ بارگذاری کنید؛ فقط برگه اول (data) خوانده می‌شود.",
    f"اگر بیش از {uploads.MAX_BAD_ROWS} ردیف خطا داشته باشد هیچ ردیفی وارد نمی‌شود؛ "
    f"در غیر این صورت ردیف‌های درست وارد و ردیف‌های خطادار گزارش می‌شوند.",
]
STAT_RULES = [
    "ردیف‌ها به‌صورت پیش‌نویس ذخیره می‌شوند و تا تأیید در صفحه مدیریت در نمودار تولید و "
    "مصرف دیده نمی‌شوند.",
    "ردیف تکراری (همان محصول، سال، ماه و شاخص) مقدار قبلی را جایگزین می‌کند.",
]
PRICE_RULES = [
    "ردیف تکراری (همان محصول، منبع، محل و تاریخ) قیمت قبلی را جایگزین می‌کند.",
    "قیمت‌های دلاری با نرخ دلار آزاد همان روز به ریال تبدیل می‌شوند.",
]


def _data_sheet(ws: Worksheet, columns: tuple[str, ...]) -> None:
    ws.title = "data"
    ws.append(list(columns))
    for i, cell in enumerate(ws[1], start=1):
        cell.font = BOLD
        cell.fill = HEAD_FILL
        ws.column_dimensions[cell.column_letter].width = max(14, len(columns[i - 1]) + 4)
    ws.freeze_panes = "A2"


def _table(ws: Worksheet, title: str, head: list[str], rows: list[list]) -> None:
    ws.append([])
    ws.append([title])
    ws.cell(ws.max_row, 1).font = TITLE
    ws.append(head)
    for c in ws[ws.max_row]:
        c.font = BOLD
        c.fill = HEAD_FILL
    for r in rows:
        ws.append(r)


def _guide_sheet(wb: Workbook, session: Session, title: str, columns: tuple[str, ...],
                 required: tuple[str, ...], guide: dict[str, tuple[str, str]],
                 rules: list[str], values: list[tuple[str, list[list[str]]]]) -> None:
    ws = wb.create_sheet("راهنما")
    ws.sheet_view.rightToLeft = True
    ws.append([title])
    ws.cell(1, 1).font = Font(bold=True, size=14)
    for r in COMMON_RULES + rules:
        ws.append(["• " + r])
    _table(ws, "ستون‌ها", ["ستون", "وضعیت", "توضیح", "نمونه"],
           [[c, REQ if c in required else OPT, guide[c][0], guide[c][1]] for c in columns])
    for vt, vrows in values:
        _table(ws, vt, ["مقدار", "معنی"], vrows)
    _table(ws, "کدهای محصول", ["کد", "نام فارسی"],
           [[p["code"], p["name_fa"]] for p in products(session)])
    for col, width in (("A", 22), ("B", 16), ("C", 70), ("D", 26)):
        ws.column_dimensions[col].width = width
    for row in ws.iter_rows():
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")


def _bytes(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def national_stats_template(session: Session) -> bytes:
    wb = Workbook()
    _data_sheet(wb.active, uploads.STAT_COLUMNS)
    _guide_sheet(wb, session, "راهنمای بارگذاری آمار ملی تولید، واردات، صادرات و مصرف",
                 uploads.STAT_COLUMNS, uploads.STAT_REQUIRED, STAT_GUIDE, STAT_RULES,
                 [("شاخص‌ها (measure)", [[m, MEASURE_FA.get(m, "")]
                                         for m in NATIONAL_MEASURES])])
    return _bytes(wb)


def prices_template(session: Session) -> bytes:
    wb = Workbook()
    _data_sheet(wb.active, uploads.PRICE_COLUMNS)
    _guide_sheet(wb, session, "راهنمای بارگذاری قیمت‌های بازار آزاد و جهانی",
                 uploads.PRICE_COLUMNS, uploads.PRICE_REQUIRED, PRICE_GUIDE, PRICE_RULES,
                 [("منبع (source)", [[s, SOURCE_FA.get(s, "")] for s in PRICE_SOURCES]),
                  ("واحد پول (currency)", [[c, CURRENCY_FA.get(c, "")] for c in CURRENCIES]),
                  ("مبنا (basis)", [[b, BASIS_FA.get(b, "")] for b in PRICE_BASES])])
    return _bytes(wb)
