"""Transport-independent MCP dispatcher (JSON-RPC 2.0, tools only).

``handle(message, user)`` answers one parsed JSON-RPC message and returns the response
object, or None for notifications (and for responses sent by the client).
``handle_parsed(body, user)`` does the same for any parsed JSON body (a batch or a
non-object is an Invalid Request). ``encode(obj)`` gives one line of JSON (NaN -> null).

Methods: ``initialize``, ``ping``, ``tools/list``, ``tools/call``; anything else, including
``server/discover``, ``resources/list`` and ``prompts/list``, is "Method not found" (-32601),
which clients that probe ``server/discover`` first take as the cue to ``initialize``.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

import pandas as pd
from starlette.exceptions import HTTPException

from orechain import __version__
from orechain.api.deps import CurrentUser
from orechain.mcp import tools as registry

log = logging.getLogger("orechain.mcp")

SUPPORTED_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
LATEST_VERSION = SUPPORTED_VERSIONS[0]
SERVER_NAME = "orechain"
MAX_TEXT_CHARS = 200_000

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

INSTRUCTIONS = """\
orechain monitors Iran's iron-ore-to-steel chain: iron ore -> concentrate -> pellet -> \
direct-reduced (sponge) iron -> billet and slab (steelmaking, with scrap) -> long products \
(rebar, beam, sections, wire rod), flat products (hot-rolled -> cold-rolled -> galvanized) and \
pipe. Call get_catalog first: it gives the product codes and stages, the chain links (output, \
inputs with tons of input per ton of output, gas m3 and electricity kWh per ton of output), \
the tracked Codal companies, the sources, data freshness and the month range. Names \
(name_fa) are Persian. All data is read-only.

Units and dates
- Prices are rial per ton. With unit=usd they are USD per ton, converted with the \
free-market dollar: monthly values divided by that month's mean free-market rate, daily \
values by that day's rate (carried forward over non-trading days). Codal amounts are million \
rial; tonnages (production, sales, volumes) are tons.
- Months are Jalali "YYYY/MM" with Latin digits (e.g. 1405/08); days are "YYYY/MM/DD". \
Jalali year Y starts around 21 March of Gregorian year Y+621. from_month/to_month are \
inclusive. Series are aligned arrays (x[i] goes with data[i]); missing values are null.
- Fields ending in _pct are percentages (3.1 = 3.1%). Ratios (ratio series, ratio_to_ref, the \
ratio matrix) are plain fractions (0.22 = 22%).

Sources (source=, default ime)
- ime: Iran Mercantile Exchange; monthly price = volume-weighted average of the product's \
benchmark trades in rial: the contract types its benchmark spec allows (product \
benchmark_spec, e.g. billet cash «نقدی» only) and only its headline settlement group \
(ime_settlement: cash = paid in cash, credit = credit payment allowed; the two are never \
averaged; settlement=cash|credit|split on get_price_series shows either or both). A month \
without headline lots is empty, not filled from the other group.
- codal: companies' monthly activity reports on codal.ir; price = sales amount / tons sold, \
tracked companies' domestic sales.
- bazaar: free (open) market prices entered by editors. global: global benchmark prices: \
for a product with a chain series (get_global_series), its primary instrument's published \
values converted to rial with the free dollar (derived); otherwise prices entered by \
editors. Prices entered including VAT are converted to ex-VAT.

Reference billet (ref=, default codal_domestic): codal_domestic, codal_export and \
codal_blend are Khuzestan Steel's (Codal ticker فخوز) billet sales rate from its monthly \
Codal report (amount / tons sold; domestic, export, or both together) - this is "the Codal \
billet rate"; ime_billet is the IME billet price. get_ratios_to_billet divides product \
prices by it; get_codal_billet shows it month by month.

Margins (get_margins, get_overview)
- margin 1 = spread = output price - sum(tons_per_ton x input price), only for months where \
every price exists.
- margin 2 = margin = spread - energy cost per ton; margin_pct = margin / output price x 100.
- Energy method (method=, default norm): norm = gas_m3 x gas tariff (rial/m3) + elec_kwh x \
electricity tariff (rial/kWh), the tariff in force that month (null where none is entered); \
actual = companies' energy purchases reported on Codal (single-step producers: energy cost / \
production; other links: tracked companies' actual unit rates x the link's norms), with a \
calibration table (actual / norm-implied energy cost of integrated companies, flagged outside \
0.7-1.4).
- A product that the chosen source has not priced at all in the 12 months up to a month is \
priced, for spreads and margins only, from the first other source with a price that month \
(order ime, codal, bazaar, global); every such use is listed in "fallback".
- Margins and price series include the current, unfinished month; the overview uses the \
last complete month.

Balance (get_balance): production vs consumption per Jalali year and month from approved \
national statistics (entered cumulative from the start of the year; apparent consumption = \
production + import - export when consumption itself is not entered), next to the Codal sum \
of tracked listed producers (production, sales, share of national production in percent).

Errors from the tools are the dashboard's messages in Persian and name the accepted values. \
For questions the fixed tools do not answer, call describe_database (tables, columns, units) \
and then query_database (one read-only SQLite SELECT, row-capped)."""


class ProtocolError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code, self.message = code, message


# --- JSON ---------------------------------------------------------------------------------

def jsonable(value: Any) -> Any:
    """Plain JSON types: NaN/inf/NA -> None, numpy/pandas scalars -> Python, dates -> ISO."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k if isinstance(k, str) else str(jsonable(k)): jsonable(v)
                for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [jsonable(v) for v in value]
    if value is pd.NaT or value is pd.NA:
        return None
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return jsonable(float(value))
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    if hasattr(value, "tolist"):  # numpy scalars and arrays, pandas arrays
        return jsonable(value.tolist())
    return str(value)


def encode(obj: Any) -> str:
    """Compact single-line JSON (``obj`` must already be ``jsonable``)."""
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def error_response(msg_id: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def parse_error(detail: str = "") -> dict:
    msg = "Parse error: the message is not valid JSON"
    return error_response(None, PARSE_ERROR, f"{msg} ({detail})" if detail else msg)


# --- tool results -------------------------------------------------------------------------

def tool_error(message: str) -> dict:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _shrink(obj: dict, full_len: int) -> tuple[dict, str] | None:
    """Cut the longest list result (``items`` or ``rows``) to fit ``MAX_TEXT_CHARS``."""
    for key in ("items", "rows"):
        seq = obj.get(key)
        if not isinstance(seq, list) or len(seq) < 2:
            continue

        def build(n: int, seq=seq, key=key) -> dict:
            out = dict(obj)
            out[key] = seq[:n]
            out["truncated"] = True
            if key == "rows":
                out["row_count"] = n
            out["note"] = (f"Only the first {n} of {len(seq)} {key} are shown: the full "
                           f"result is {full_len} characters, over the {MAX_TEXT_CHARS} "
                           f"limit. Narrow the request (filters, a shorter month range, "
                           f"fewer columns or a LIMIT) to see the rest.")
            return out

        lo, hi, best = 0, len(seq) - 1, None
        while lo <= hi:
            mid = (lo + hi) // 2
            cand = build(mid)
            text = encode(cand)
            if len(text) <= MAX_TEXT_CHARS:
                best, lo = (cand, text), mid + 1
            else:
                hi = mid - 1
        return best
    return None


def tool_result(value: Any) -> dict:
    structured = jsonable(value if isinstance(value, dict) else {"items": value})
    text = encode(structured)
    if len(text) > MAX_TEXT_CHARS:
        shrunk = _shrink(structured, len(text))
        if shrunk is None:
            return tool_error(
                f"The result is too large ({len(text)} characters; the limit is "
                f"{MAX_TEXT_CHARS}). Narrow the request: a shorter from_month/to_month "
                f"range, fewer products, or grain=month instead of grain=day.")
        structured, text = shrunk
    return {"content": [{"type": "text", "text": text}], "structuredContent": structured,
            "isError": False}


def call_tool(name: str, arguments: Any) -> dict:
    tool = registry.TOOLS.get(name)
    if tool is None:
        raise ProtocolError(INVALID_PARAMS, f"Unknown tool: {name}")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return tool_error("arguments must be a JSON object.")
    try:
        value = tool.call(arguments)
    except registry.ToolError as exc:
        return tool_error(str(exc))
    except HTTPException as exc:
        return tool_error(str(exc.detail))
    except Exception:
        log.exception("MCP tool %s failed", name)
        return tool_error(f"Internal error while running {name}; the details are in the "
                          f"server log.")
    return tool_result(value)


# --- methods ------------------------------------------------------------------------------

def _initialize(params: dict, user: CurrentUser) -> dict:
    requested = params.get("protocolVersion")
    version = requested if requested in SUPPORTED_VERSIONS else LATEST_VERSION
    return {"protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": __version__},
            "instructions": INSTRUCTIONS}


def _ping(params: dict, user: CurrentUser) -> dict:
    return {}


def _tools_list(params: dict, user: CurrentUser) -> dict:
    return {"tools": registry.list_tools()}


def _tools_call(params: dict, user: CurrentUser) -> dict:
    name = params.get("name")
    if not isinstance(name, str) or not name:
        raise ProtocolError(INVALID_PARAMS, "tools/call needs params.name (a tool name)")
    return call_tool(name, params.get("arguments"))


METHODS = {"initialize": _initialize, "ping": _ping, "tools/list": _tools_list,
           "tools/call": _tools_call}


def _valid_id(value: Any) -> bool:
    return isinstance(value, (str, int)) and not isinstance(value, bool)


def handle(message: dict, user: CurrentUser) -> dict | None:
    """Answer one JSON-RPC message; None for notifications and client responses."""
    if not isinstance(message, dict):
        return error_response(None, INVALID_REQUEST, "Invalid Request: expected a JSON object")
    has_id = "id" in message
    msg_id = message.get("id")
    method = message.get("method")
    if "method" not in message and has_id and ("result" in message or "error" in message):
        return None  # a response from the client; this server sends no requests
    if not has_id:
        if message.get("jsonrpc") == "2.0" and isinstance(method, str) and method:
            return None  # notification (notifications/initialized, notifications/cancelled, ...)
        return error_response(None, INVALID_REQUEST,
                              'Invalid Request: a message needs jsonrpc "2.0" and a method')
    if not _valid_id(msg_id):
        return error_response(None, INVALID_REQUEST,
                              "Invalid Request: id must be a string or an integer")
    if message.get("jsonrpc") != "2.0":
        return error_response(msg_id, INVALID_REQUEST, 'Invalid Request: jsonrpc must be "2.0"')
    if not isinstance(method, str) or not method:
        return error_response(msg_id, INVALID_REQUEST, "Invalid Request: method is missing")
    params = message.get("params")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return error_response(msg_id, INVALID_PARAMS, "Invalid params: params must be an object")
    func = METHODS.get(method)
    if func is None:
        return error_response(msg_id, METHOD_NOT_FOUND, f"Method not found: {method}")
    try:
        result = func(params, user)
    except ProtocolError as exc:
        return error_response(msg_id, exc.code, exc.message)
    except Exception:
        log.exception("MCP method %s failed", method)
        return error_response(msg_id, INTERNAL_ERROR, "Internal error")
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def handle_parsed(body: Any, user: CurrentUser) -> dict | None:
    """Like ``handle`` for any parsed JSON value: a batch or a non-object is invalid."""
    if isinstance(body, list):
        return error_response(None, INVALID_REQUEST,
                              "Invalid Request: batches are not supported; send one message "
                              "at a time")
    if not isinstance(body, dict):
        return error_response(None, INVALID_REQUEST, "Invalid Request: expected a JSON object")
    return handle(body, user)
