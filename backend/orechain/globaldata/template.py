"""``GET /api/admin/global/template``: the generic preset's workbook.

Sheet ``data``: the header row only (``TEMPLATE_COLUMNS``), so the unchanged template has no
rows. Sheet ``راهنما`` (right to left): the rules, each column, and the whole catalog (one
row per instrument: series, provider, symbol, bate, calc_type, currency, uom, frequency).
"""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from sqlalchemy.orm import Session

from orechain.api.templates import _bytes, _data_sheet, _table
from orechain.globaldata.catalog import Catalog
from orechain.globaldata.read import unit_of

TEMPLATE_COLUMNS = ("provider", "symbol", "bate", "assess_date", "value", "currency", "uom",
                    "basis", "calc_type", "note")
GUIDE = {
    "provider": ("لازم", "تأمین‌کننده؛ یکی از کدهای ستون provider جدول فهرست پایین.",
                 "metal_expert"),
    "symbol": ("لازم", "نماد همان‌طور که تأمین‌کننده منتشر می‌کند (ستون symbol فهرست).",
               "ME:BILLET_FOB_IRAN"),
    "bate": ("اختیاری", "باته (c، low، mid، high، value، settle)؛ اگر نماد یک باته دارد یا "
             "خالی بماند، باتهٔ نمایشی (c پلاتس، mid فست‌مارکتس) گرفته می‌شود.", "value"),
    "assess_date": ("لازم", "تاریخ ارزیابی؛ شمسی (1405/09/14) یا میلادی (2026-12-05). مقدار "
                    "ماهانه روی روز اول ماه ثبت می‌شود.", "1405/09/14"),
    "value": ("لازم", "عدد منتشرشده، بدون تبدیل (همان ارز و واحد فهرست).", "452"),
    "currency": ("اختیاری", "اگر پر شود باید با ارز فهرست یکی باشد.", "USD"),
    "uom": ("اختیاری", "اگر پر شود باید با واحد فهرست یکی باشد (t، dmt، wmt، mt).", "t"),
    "basis": ("اختیاری", "مبنای تحویل، فقط برای یادداشت.", "FOB Bandar Abbas"),
    "calc_type": ("اختیاری", "assessment، weekly_avg یا monthly_avg؛ خالی = assessment.",
                  "assessment"),
    "note": ("اختیاری", "توضیح.", ""),
}
RULES = [
    "ردیف اول برگهٔ data را تغییر ندهید؛ داده را از ردیف دوم وارد کنید. فقط ‎.xlsx‎ یا ‎.csv‎.",
    "اول «پیش‌نمایش» (dry run) بزنید؛ سامانه هر ردیف را جدید، بدون تغییر، بازبینی یا ردشده "
    "نشان می‌دهد و چیزی ذخیره نمی‌کند. بعد «ثبت» کنید.",
    "عدد ثبت‌شده هرگز رونویسی نمی‌شود: عدد متفاوت برای تاریخی که عدد دارد «بازبینی در "
    "انتظار» می‌شود تا ویراستار آن را بپذیرد یا رد کند.",
    "نمادی که در فهرست نیست گزارش و ذخیره نمی‌شود. فایل تکراری (همان محتوا) پذیرفته نمی‌شود.",
    "هر عدد به همین فایل و ردیفش برمی‌گردد؛ فایل در بایگانی خام نگه داشته می‌شود.",
]


def global_template(session: Session) -> bytes:
    catalog = Catalog.load(session)
    wb = Workbook()
    _data_sheet(wb.active, TEMPLATE_COLUMNS)
    ws = wb.create_sheet("راهنما")
    ws.sheet_view.rightToLeft = True
    ws.append(["راهنمای بارگذاری قیمت‌های جهانی (قالب عمومی)"])
    ws.cell(1, 1).font = Font(bold=True, size=14)
    for r in RULES:
        ws.append(["• " + r])
    _table(ws, "ستون‌ها", ["ستون", "وضعیت", "توضیح", "نمونه"],
           [[c, GUIDE[c][0], GUIDE[c][1], GUIDE[c][2]] for c in TEMPLATE_COLUMNS])
    rows = []
    for inst in catalog.instruments.values():
        s = catalog.series_of(inst)
        rows.append([s.code, s.name_fa, inst.provider, inst.symbol, inst.bate, inst.calc_type,
                     inst.currency, inst.uom or "", unit_of(inst), inst.frequency or "",
                     inst.status, "بله" if inst.verify else ""])
    rows.sort(key=lambda r: (catalog_order(catalog, r[0]), r[2], r[3], r[4]))
    _table(ws, "فهرست سری‌ها و ابزارها", ["سری", "نام", "provider", "symbol", "bate",
                                          "calc_type", "currency", "uom", "واحد", "تواتر",
                                          "وضعیت", "نیاز به تأیید کد"], rows)
    for col, width in (("A", 30), ("B", 30), ("C", 60), ("D", 22)):
        ws.column_dimensions[col].width = width
    for row in ws.iter_rows():
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    return _bytes(wb)


def catalog_order(catalog: Catalog, code: str) -> int:
    for s in catalog.series.values():
        if s.code == code:
            return s.sort_order
    return 0
