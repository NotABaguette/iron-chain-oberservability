"""Read ``.xlsx`` / ``.csv`` uploads into row dicts and apply the import rule.

Rule: every row is validated. If more than ``MAX_BAD_ROWS`` rows have errors, nothing
is imported (``rows`` = 0) and the errors are returned. Otherwise the valid rows are
imported and the few bad rows are reported as skipped.
"""
from __future__ import annotations

import csv
import io
from collections.abc import Callable
from typing import Any

from fastapi import HTTPException, UploadFile

MAX_BAD_ROWS = 5
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 50_000
MAX_ERRORS_LISTED = 50

# Columns each upload reads (header names, in template order) and the ones it requires.
STAT_COLUMNS = ("product", "year", "month", "measure", "cumulative_value", "source_note")
STAT_REQUIRED = ("product", "year", "month", "measure", "cumulative_value")
PRICE_COLUMNS = ("product", "source", "date", "price", "currency", "basis", "location", "note")
PRICE_REQUIRED = ("product", "source", "date", "price")


def _header(values) -> list[str]:
    return [str(v or "").strip().lower().lstrip("﻿") for v in values]


def read_table(upload: UploadFile) -> tuple[list[str], list[tuple[int, dict[str, Any]]]]:
    """(header, [(sheet row number, {column: value})]) from the first sheet.

    A file with a header row and no data rows gives an empty row list; a file with no
    rows at all raises 400. Errors carry a Persian message.
    """
    name = (upload.filename or "").lower()
    data = upload.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(400, "حجم فایل بیش از ۵ مگابایت است.")
    if not data:
        raise HTTPException(400, "فایل خالی است.")
    if name.endswith(".xlsx"):
        try:
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            ws = wb.worksheets[0]
            raw = list(ws.iter_rows(values_only=True))
            wb.close()
        except Exception:
            raise HTTPException(400, "فایل اکسل خوانده نشد؛ قالب ‎.xlsx‎ معتبر بفرستید.") from None
    elif name.endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(400, "فایل CSV باید با کدگذاری UTF-8 ذخیره شده باشد.") from None
        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        raw = [tuple(r) for r in csv.reader(io.StringIO(text), dialect)]
    else:
        raise HTTPException(400, "فقط فایل‌های ‎.xlsx‎ یا ‎.csv‎ پذیرفته می‌شوند.")
    raw = [r for r in raw if any(v not in (None, "") for v in r)]
    if not raw:
        raise HTTPException(400, "فایل هیچ سطری ندارد.")
    if len(raw) > MAX_ROWS + 1:
        raise HTTPException(400, f"تعداد سطرها بیش از {MAX_ROWS:,} است.")
    head = _header(raw[0])
    rows = []
    for n, r in enumerate(raw[1:], start=2):
        rows.append((n, {h: (v.strip() if isinstance(v, str) else v)
                         for h, v in zip(head, r) if h}))
    return head, rows


def check_columns(header: list[str], required: tuple[str, ...] | list[str]) -> None:
    present = set(header)
    missing = [c for c in required if c not in present]
    if missing:
        raise HTTPException(400, "ستون‌های لازم در فایل نیست: " + "، ".join(missing))


def import_rows(rows: list[tuple[int, dict]], validate: Callable[[dict], Any],
                save: Callable[[list[Any]], int]) -> dict:
    """Validate all rows (``validate`` raises ValueError with a Persian message)."""
    good, errors = [], []
    for n, r in rows:
        try:
            good.append(validate(r))
        except ValueError as exc:
            errors.append(f"سطر {n}: {exc}")
    if len(errors) > MAX_BAD_ROWS:
        head = [f"بیش از {MAX_BAD_ROWS} سطر خطا دارد؛ هیچ سطری وارد نشد. سطرها را اصلاح و "
                f"دوباره بارگذاری کنید."]
        return {"rows": 0, "errors": head + errors[:MAX_ERRORS_LISTED]}
    imported = save(good) if good else 0
    if errors:
        errors = [f"{len(errors)} سطر خطادار وارد نشد (سقف مجاز {MAX_BAD_ROWS} سطر):", *errors]
    return {"rows": imported, "errors": errors}
