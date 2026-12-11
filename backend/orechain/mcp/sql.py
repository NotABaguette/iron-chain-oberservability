"""Read-only SQL for the ``query_database`` tool (SQLite only).

Each call opens its own connection to the database file in read-only mode
(``file:...?mode=ro``), sets ``PRAGMA query_only=ON`` and an authorizer that allows only
reading (``SELECT``, column reads, functions, recursive CTEs). Reads are allowed only from
the application's own tables (``orechain.models``) except ``users``, ``audit_log`` and
``api_token``, plus the schema table and ``json_each``/``json_tree``: an allowlist, so a
virtual table that a SQLite build happens to include (``sqlite_dbpage`` reads raw pages)
stays closed. Counting rows reads no column and is allowed, except on the three tables. Exactly one statement is accepted, starting with
``SELECT``, ``WITH`` or ``VALUES``; only whitespace and comments may follow it. A progress
handler stops the query after ``TIMEOUT_SECONDS``; at most ``MAX_ROWS_CAP`` rows are returned.
The connection is closed after every call.
"""
from __future__ import annotations

import functools
import os
import re
import sqlite3
import time
from pathlib import Path

from sqlalchemy.engine import make_url

from orechain.core.config import get_settings

DENIED_TABLES = frozenset({"users", "audit_log", "api_token"})
EXTRA_READABLE = frozenset({"sqlite_master", "sqlite_schema", "json_each", "json_tree"})
TIMEOUT_SECONDS = 15.0
MAX_ROWS_DEFAULT = 500
MAX_ROWS_CAP = 2000
MAX_SQL_CHARS = 20_000
BLOB_HEX_MAX = 64  # bytes shown as hex up to this length, as a placeholder above it
PROGRESS_STEPS = 1000  # SQLite VM steps between timeout checks
ALLOWED_FIRST_WORDS = ("SELECT", "WITH", "VALUES")

HINT_SQL = ("Use SQLite syntax and the table/column names from describe_database; one "
            "read-only SELECT (or WITH ... SELECT) per call.")
HINT_DENIED = ("Only reading is allowed (SELECT, WITH ... SELECT, functions); no "
               "INSERT/UPDATE/DELETE/CREATE/DROP/ATTACH/PRAGMA/transactions. The tables "
               "users, audit_log and api_token cannot be read.")
HINT_TIMEOUT = ("Narrow the query: filter on jyear/jmonth, gdate or product_id, aggregate "
                "with GROUP BY, or add a LIMIT.")


class SqlError(Exception):
    """A query that was refused or failed; the message is meant for the caller."""


@functools.cache
def readable_tables() -> frozenset[str]:
    from orechain.models import Base
    return frozenset(t.name.lower() for t in Base.metadata.sorted_tables
                     if t.name.lower() not in DENIED_TABLES) | EXTRA_READABLE


def _authorizer(action: int, arg1: str | None, arg2: str | None, dbname: str | None,
                source: str | None) -> int:
    if action == sqlite3.SQLITE_READ:
        table = (arg1 or "").lower()
        if table in readable_tables():
            return sqlite3.SQLITE_OK
        if table in DENIED_TABLES:
            return sqlite3.SQLITE_DENY
        # count(*) over a CTE or sub-query is reported as a read with no column, under the
        # CTE's name; no data is read. Any column of another table is refused.
        return sqlite3.SQLITE_OK if not arg2 else sqlite3.SQLITE_DENY
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _skip_space_and_comments(text: str, i: int = 0) -> int:
    """Index of the first character at or after ``i`` that is not whitespace or a comment."""
    n = len(text)
    while i < n:
        if text[i].isspace():
            i += 1
        elif text.startswith("--", i):
            j = text.find("\n", i)
            i = n if j < 0 else j + 1
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
        else:
            return i
    return n


def _first_statement_end(sql: str) -> int | None:
    """Index of the ``;`` ending the first statement (outside strings, quoted names and
    comments), or None when there is none."""
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch in "'\"`":
            j = sql.find(ch, i + 1)
            while j != -1 and j + 1 < n and sql[j + 1] == ch:  # doubled quote = escaped
                j = sql.find(ch, j + 2)
            if j == -1:
                return None  # unterminated: SQLite reports it
            i = j + 1
        elif ch == "[":
            j = sql.find("]", i + 1)
            if j == -1:
                return None
            i = j + 1
        elif sql.startswith("--", i):
            j = sql.find("\n", i)
            if j == -1:
                return None
            i = j + 1
        elif sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            if j == -1:
                return None
            i = j + 2
        elif ch == ";":
            return i
        else:
            i += 1
    return None


def check_single_select(sql: str) -> None:
    """Raise ``SqlError`` unless ``sql`` is one statement starting with SELECT/WITH/VALUES."""
    if not isinstance(sql, str) or not sql.strip():
        raise SqlError("sql is empty. " + HINT_SQL)
    if len(sql) > MAX_SQL_CHARS:
        raise SqlError(f"sql is longer than {MAX_SQL_CHARS} characters.")
    start = _skip_space_and_comments(sql)
    word = re.match(r"[A-Za-z]+", sql[start:])
    if not word or word.group(0).upper() not in ALLOWED_FIRST_WORDS:
        raise SqlError("Only a read-only query starting with SELECT, WITH or VALUES is "
                       "allowed. " + HINT_DENIED)
    end = _first_statement_end(sql)
    if end is not None and _skip_space_and_comments(sql, end + 1) < len(sql):
        raise SqlError("Only one SQL statement per call is allowed; nothing but whitespace "
                       "or comments may follow the first ';'.")


def database_path() -> Path:
    """Path of the SQLite database file, or ``SqlError`` for another database backend."""
    url = make_url(get_settings().database_url)
    backend = url.get_backend_name()
    if backend != "sqlite":
        raise SqlError(f"query_database works only with a SQLite database; this server uses "
                       f"{backend}. Use the other tools instead.")
    if not url.database or url.database == ":memory:":
        raise SqlError("query_database needs a SQLite database file; this server uses an "
                       "in-memory database.")
    path = Path(os.path.abspath(url.database))
    if not path.is_file():
        raise SqlError("The database file does not exist yet.")
    return path


def _cell(value):
    if isinstance(value, (bytes, bytearray, memoryview)):
        b = bytes(value)
        return b.hex() if len(b) <= BLOB_HEX_MAX else f"<blob, {len(b)} bytes>"
    return value


def run_query(sql: str, max_rows: int = MAX_ROWS_DEFAULT) -> dict:
    """``{"columns", "rows", "row_count", "truncated"}`` for one read-only SELECT."""
    check_single_select(sql)
    if isinstance(max_rows, bool) or not isinstance(max_rows, int) or max_rows < 1:
        raise SqlError(f"max_rows must be an integer from 1 to {MAX_ROWS_CAP}.")
    limit = min(max_rows, MAX_ROWS_CAP)
    path = database_path()
    deadline = time.monotonic() + TIMEOUT_SECONDS
    timed_out = False

    def progress() -> int:
        nonlocal timed_out
        if time.monotonic() > deadline:
            timed_out = True
            return 1
        return 0

    conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=5.0,
                           isolation_level=None)
    try:
        conn.execute("PRAGMA query_only=ON")
        conn.set_authorizer(_authorizer)
        conn.set_progress_handler(progress, PROGRESS_STEPS)
        try:
            cur = conn.execute(sql)
            columns = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchmany(limit + 1) if cur.description else []
        except sqlite3.Error as exc:
            if timed_out:
                raise SqlError(f"The query was stopped after {TIMEOUT_SECONDS:g} seconds. "
                               + HINT_TIMEOUT) from None
            msg = str(exc)
            denied = ("not authorized" in msg or "prohibited" in msg
                      or "authorization denied" in msg)
            raise SqlError(f"SQLite error: {msg}. " + (HINT_DENIED if denied else HINT_SQL)
                           ) from None
    finally:
        conn.close()
    truncated = len(rows) > limit
    rows = rows[:limit]
    return {"columns": columns, "rows": [[_cell(v) for v in r] for r in rows],
            "row_count": len(rows), "truncated": truncated}
