"""Uploaded or downloaded files → sheets of cell values.

``.xlsx`` (openpyxl, values only) and ``.csv`` (UTF-8, delimiter sniffed). Legacy ``.xls``
is refused with a Persian message: no reader for it is installed, so save it as ``.xlsx``.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from typing import Any

from openpyxl.utils import get_column_letter

from orechain.globaldata import GlobalImportError

MAX_BYTES = 20 * 1024 * 1024
MAX_ROWS = 200_000
XLSX_MAGIC = b"PK\x03\x04"
XLS_MAGIC = b"\xd0\xcf\x11\xe0"


@dataclass
class Sheet:
    name: str
    rows: list[list[Any]] = field(default_factory=list)  # rows[0] is spreadsheet row 1
    csv: bool = False

    def ref(self, row: int, col: int) -> str:
        """A1-style reference of 0-based (row, col), with the sheet name for workbooks."""
        cell = f"{get_column_letter(col + 1)}{row + 1}"
        return cell if self.csv else f"{self.name[:40]}!{cell}"


def kind_of(content: bytes, file_name: str) -> str:
    name = (file_name or "").lower()
    if content.startswith(XLS_MAGIC) or name.endswith(".xls"):
        raise GlobalImportError("فایل xls (اکسل قدیمی) پشتیبانی نمی‌شود؛ آن را در اکسل با قالب "
                                "xlsx یا csv ذخیره کنید و دوباره بفرستید.", 400)
    if content.startswith(XLSX_MAGIC):
        return "xlsx"
    if name.endswith((".xlsx", ".xlsm")):
        raise GlobalImportError("فایل xlsx خراب است یا اکسل نیست.", 400)
    return "csv"


def _decode(content: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    raise GlobalImportError("متن فایل csv خوانده نشد (کدگذاری UTF-8 لازم است).", 400)


def _trim(row: list[Any]) -> list[Any]:
    out = [None if (isinstance(v, str) and not v.strip()) else v for v in row]
    while out and out[-1] is None:
        out.pop()
    return out


def read_book(content: bytes, file_name: str) -> list[Sheet]:
    if not content:
        raise GlobalImportError("فایل خالی است.", 400)
    if len(content) > MAX_BYTES:
        raise GlobalImportError(f"حجم فایل بیش از {MAX_BYTES // (1024 * 1024)} مگابایت است.", 400)
    kind = kind_of(content, file_name)
    if kind == "xlsx":
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception:  # noqa: BLE001 - any parse failure is a bad upload
            raise GlobalImportError("فایل xlsx خوانده نشد؛ خراب است یا اکسل نیست.", 400) from None
        sheets = []
        try:
            for ws in wb.worksheets:
                rows = []
                for i, r in enumerate(ws.iter_rows(values_only=True)):
                    if i >= MAX_ROWS:
                        raise GlobalImportError(f"بیش از {MAX_ROWS} سطر در یک برگه.", 400)
                    rows.append(_trim(list(r)))
                while rows and not rows[-1]:
                    rows.pop()
                sheets.append(Sheet(ws.title, rows))
        finally:
            wb.close()
        return sheets
    text = _decode(content)
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    rows = []
    for i, r in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter)):
        if i >= MAX_ROWS:
            raise GlobalImportError(f"بیش از {MAX_ROWS} سطر در فایل.", 400)
        rows.append(_trim([c.strip() for c in r]))
    while rows and not rows[-1]:
        rows.pop()
    return [Sheet("csv", rows, csv=True)]
