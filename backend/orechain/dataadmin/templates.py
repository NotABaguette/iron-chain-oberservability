"""Excel templates for own-file imports: ``GET /api/admin/data/template?source=fx|codal``.

Same shape as ``api.templates``: sheet ``data`` with exactly the header row the import reads
(no data rows), then a right-to-left Persian guide sheet ``راهنما``. IME has no template: its
file is the trade report exported from ime.co.ir, unchanged.
"""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from sqlalchemy import select
from sqlalchemy.orm import Session

from orechain.api.templates import OPT, REQ, _bytes, _data_sheet, _table
from orechain.dataadmin import DataAdminError
from orechain.metrics.common import products
from orechain.models import Company

FX_COLUMNS = ("date", "free", "nima")
CODAL_COLUMNS = ("company", "month", "product", "market", "tonnage", "amount_rial",
                 "prod_tonnage", "note")

FX_GUIDE = {
    "date": (REQ, "تاریخ شمسی روز به شکل سال/ماه/روز (رقم فارسی هم پذیرفته است).", "1405/09/30"),
    "free": (OPT, "نرخ دلار آزاد، ریال برای هر دلار (نه تومان).", "1150000"),
    "nima": (OPT, "نرخ دلار نیما (سامانهٔ مبادله)، ریال برای هر دلار.", "700000"),
}
FX_RULES = [
    "دست‌کم یکی از free یا nima را برای هر روز پر کنید؛ خانهٔ خالی یعنی آن نرخ برای آن روز وارد نمی‌شود.",
    "اگر برای روزی نرخی از قبل ذخیره شده باشد و مقدار فایل فرق کند، مقدار فایل جایگزین می‌شود و "
    "در پیش‌نمایش (اجرای آزمایشی) مقدار پیشین را می‌بینید.",
    "عدد را با یا بی جداکنندهٔ هزارگان بنویسید (1,150,000 یا 1150000).",
]
CODAL_GUIDE = {
    "company": (REQ, "نماد بورسی شرکت، از جدول «شرکت‌ها» در پایین همین برگه.", "فولاد"),
    "month": (REQ, "ماه شمسی به شکل سال/ماه.", "1405/08"),
    "product": (REQ, "کد محصول یا نام فارسی آن از جدول «کدهای محصول»، یا نام ردیف همان‌طور "
                     "که در گزارش کدال آمده (با قاعده‌های نگاشت کدال شناخته می‌شود).", "billet"),
    "market": (REQ, "بازار فروش: domestic (داخلی) یا export (صادراتی).", "domestic"),
    "tonnage": (OPT, "مقدار فروش همان ماه، به تن.", "250000"),
    "amount_rial": (OPT, "مبلغ فروش همان ماه، به ریال (نه میلیون ریال).", "230000000000000"),
    "prod_tonnage": (OPT, "مقدار تولید همان ماه، به تن.", "260000"),
    "note": (OPT, "منبع یا توضیح.", "گزارش فعالیت ماهانه، اصلاحیه"),
}
CODAL_RULES = [
    "هر ردیف یک ماه از یک شرکت برای یک محصول و یک بازار است؛ دست‌کم یکی از tonnage، "
    "amount_rial یا prod_tonnage را پر کنید.",
    "ردیف فایل جای ردیفی را می‌گیرد که از کدال برای همان شرکت، محصول، بازار و ماه جمع‌آوری "
    "شده است و خواندن دوبارهٔ کدال آن را عوض نمی‌کند.",
    "نرخ فروش (ریال بر تن) از تقسیم مبلغ بر مقدار حساب می‌شود.",
]
COMMON = [
    "ردیف اول برگهٔ data را تغییر ندهید؛ داده را از ردیف دوم وارد کنید. فایل ‎.xlsx‎ یا ‎.csv‎ "
    "با همین سرستون‌ها پذیرفته است (حداکثر 20 مگابایت).",
    "اول «اجرای آزمایشی» بزنید: چیزی ذخیره نمی‌شود و ردیف‌های تازه، تغییرکرده و خطادار را "
    "می‌بینید. بعد همان فایل را برای ذخیره بفرستید.",
    "هر فایل با اثر انگشت (SHA-256) نگه داشته می‌شود؛ فرستادن دوبارهٔ همان فایل پذیرفته نمی‌شود.",
]


def _guide(wb: Workbook, title: str, columns: tuple[str, ...], guide: dict, rules: list[str],
           tables: list[tuple[str, list[str], list[list]]]) -> None:
    ws = wb.create_sheet("راهنما")
    ws.sheet_view.rightToLeft = True
    ws.append([title])
    ws.cell(1, 1).font = Font(bold=True, size=14)
    for r in COMMON + rules:
        ws.append(["• " + r])
    _table(ws, "ستون‌ها", ["ستون", "وضعیت", "توضیح", "نمونه"],
           [[c, guide[c][0], guide[c][1], guide[c][2]] for c in columns])
    for t, head, rows in tables:
        _table(ws, t, head, rows)
    for col, width in (("A", 22), ("B", 16), ("C", 70), ("D", 26)):
        ws.column_dimensions[col].width = width
    for row in ws.iter_rows():
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")


def fx_template(session: Session) -> bytes:
    wb = Workbook()
    _data_sheet(wb.active, FX_COLUMNS)
    _guide(wb, "راهنمای ورود نرخ دلار از فایل خودتان", FX_COLUMNS, FX_GUIDE, FX_RULES, [])
    return _bytes(wb)


def codal_template(session: Session) -> bytes:
    wb = Workbook()
    _data_sheet(wb.active, CODAL_COLUMNS)
    comps = [[c.ticker, c.name_fa] for c in session.scalars(select(Company).order_by(Company.ticker))]
    _guide(wb, "راهنمای ورود فروش و تولید ماهانهٔ شرکت‌ها از فایل خودتان", CODAL_COLUMNS,
           CODAL_GUIDE, CODAL_RULES,
           [("بازار (market)", ["مقدار", "معنی"], [["domestic", "فروش داخلی"],
                                                   ["export", "فروش صادراتی"]]),
            ("شرکت‌ها", ["نماد", "نام"], comps),
            ("کدهای محصول", ["کد", "نام فارسی"],
             [[p["code"], p["name_fa"]] for p in products(session)])])
    return _bytes(wb)


def template(session: Session, source: str) -> tuple[bytes, str]:
    if source == "fx":
        return fx_template(session), "orechain-fx-template.xlsx"
    if source == "codal":
        return codal_template(session), "orechain-codal-template.xlsx"
    if source == "ime":
        raise DataAdminError("بورس کالا قالب ندارد: گزارش معاملات را از سایت ime.co.ir (بخش "
                             "آمار معاملات، «خروجی») بگیرید و همان فایل را بدون تغییر بفرستید.")
    raise DataAdminError(f"قالبی برای «{source}» نیست؛ مقدارهای مجاز: fx، codal.")


__all__ = ["template", "fx_template", "codal_template", "FX_COLUMNS", "CODAL_COLUMNS"]
