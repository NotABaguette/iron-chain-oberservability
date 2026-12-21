"""MCP tools: the dashboard's read endpoints, plus database description and read-only SQL.

Each metric tool opens its own session and calls the same validators and metrics functions
as ``orechain.api.routes_data``, with the same defaults, so results equal the
``/api/...`` responses. Validation errors are the API's Persian messages
(``HTTPException.detail``). Argument names are snake_case; ``from``/``to`` are
``from_month``/``to_month``.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException
from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlalchemy.orm import Session

from orechain.api import routes_data
from orechain.api import routes_quality
from orechain.api.deps import v_day, v_enum, v_product, v_products, v_ym
from orechain.api.routes_data import GRAINS, METHODS, REFS, SETTLEMENTS, SOURCES, UNITS, _range
from orechain.core.db import get_sessionmaker
from orechain.globaldata import read as g_read
from orechain.mcp import sql as mcp_sql
from orechain.metrics import balance as m_balance
from orechain.metrics import codal as m_codal
from orechain.metrics import common, fx, margins, overview, prices, ratios
from orechain.metrics import opportunities as m_opp
from orechain.metrics import provenance as m_provenance
from orechain.metrics import quality as m_quality
from orechain.models import Base
from orechain.models.facts import PARSE_STATUSES


class ToolError(Exception):
    """Bad arguments or a refused request; the message is returned to the client."""


@contextmanager
def _session() -> Iterator[Session]:
    s = get_sessionmaker()()
    try:
        yield s
    finally:
        s.rollback()
        s.close()


# --- argument schema -------------------------------------------------------------------

def _enum(values: tuple[str, ...], default: str | None, what: str) -> dict:
    d = f"{what} One of: {', '.join(values)}."
    if default:
        d += f" Default: {default}."
    return {"type": "string", "enum": list(values), "description": d}


def _month(what: str) -> dict:
    return {"type": "string",
            "description": f"{what} Jalali month YYYY/MM with Latin digits, e.g. 1405/08."}


PRODUCTS = {
    "anyOf": [{"type": "array", "items": {"type": "string"}}, {"type": "string"}],
    "description": ("Product codes from get_catalog, as a list or a comma-separated string "
                    "(e.g. [\"billet\", \"rebar\"] or \"billet,rebar\"). Omitted or empty: "
                    "all products."),
}
SOURCE = _enum(SOURCES, "ime", "Price source: ime = Iran Mercantile Exchange, codal = "
               "companies' monthly reports, bazaar = free market, global = global prices.")
REF = _enum(REFS, "codal_domestic", "Reference billet price: Khuzestan Steel's Codal billet "
            "rate (domestic, export or both blended) or the IME billet price.")
METHOD = _enum(METHODS, "norm", "Energy cost method: norm = standard gas/electricity norms x "
               "tariffs, actual = companies' reported energy.")
UNIT = _enum(UNITS, "rial", "Price unit: rial per ton, or usd per ton converted with the "
             "free-market dollar.")
GRAIN = _enum(GRAINS, "month", "Time grain: month (Jalali months) or day (trading days).")
SETTLEMENT_DOC = ("IME settlement group («نوع تسویه»): cash = lots paid in cash («نقدی»), "
                  "credit = lots that allow credit payment («نقدی / اعتباری» or «اعتباری»; "
                  "they price higher). The two are never averaged together; every product "
                  "has one fixed headline group (ime_settlement in get_catalog), used by "
                  "every single-number figure.")
SETTLEMENT = _enum(SETTLEMENTS, "headline", SETTLEMENT_DOC + " headline = the product's "
                   "headline group; split = one series per group (keys <code>:cash, "
                   "<code>:credit, <code>:unknown for unlabelled old trades). ime only.")
FROM = _month("First month (inclusive); omitted: from the earliest data.")
TO = _month("Last month (inclusive); omitted: up to the latest data.")


def _check_type(name: str, value: Any, spec: dict) -> None:
    if "anyOf" in spec:
        ok = isinstance(value, str) or (isinstance(value, list)
                                        and all(isinstance(v, str) for v in value))
        if not ok:
            raise ToolError(f"Argument '{name}' must be a string or a list of strings.")
        return
    kind = spec.get("type")
    if kind == "string" and not isinstance(value, str):
        raise ToolError(f"Argument '{name}' must be a string.")
    if kind == "integer":
        if isinstance(value, float) and value.is_integer():
            return
        if isinstance(value, bool) or not isinstance(value, int):
            raise ToolError(f"Argument '{name}' must be an integer.")


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    run: Callable[[dict], Any]
    properties: dict = field(default_factory=dict)
    required: tuple[str, ...] = ()

    def input_schema(self) -> dict:
        schema: dict = {"type": "object", "properties": self.properties,
                        "additionalProperties": False}
        if self.required:
            schema["required"] = list(self.required)
        return schema

    def describe(self) -> dict:
        return {"name": self.name, "title": self.title, "description": self.description,
                "inputSchema": self.input_schema(),
                "annotations": {"readOnlyHint": True, "openWorldHint": False}}

    def call(self, arguments: dict) -> Any:
        unknown = sorted(set(arguments) - set(self.properties))
        if unknown:
            allowed = ", ".join(self.properties) or "none"
            raise ToolError(f"Unknown argument(s) for {self.name}: {', '.join(unknown)}. "
                            f"Allowed: {allowed}.")
        args = {k: v for k, v in arguments.items() if v is not None}
        for k, v in args.items():
            _check_type(k, v, self.properties[k])
        return self.run(args)


def _csv(value: str | list[str] | None) -> str | None:
    if isinstance(value, list):
        return ",".join(value)
    return value


# --- handlers (mirror orechain.api.routes_data) ----------------------------------------

def _catalog(a: dict) -> dict:
    with _session() as s:
        return routes_data.meta(db=s)


def _overview(a: dict) -> dict:
    with _session() as s:
        return overview.overview(s, v_enum(a.get("source"), SOURCES, "منبع", "ime"),
                                 v_enum(a.get("ref"), REFS, "مرجع شمش", "codal_domestic"),
                                 v_enum(a.get("method"), METHODS, "روش انرژی", "norm"),
                                 v_enum(a.get("unit"), UNITS, "واحد", "rial"))


def _price_series(a: dict) -> dict:
    with _session() as s:
        f, t = _range(a.get("from_month"), a.get("to_month"))
        src = v_enum(a.get("source"), SOURCES, "منبع", "ime")
        stl = v_enum(a.get("settlement"), SETTLEMENTS, "نوع تسویه", "headline")
        return prices.price_series(s, v_products(s, _csv(a.get("products"))), src,
                                   v_enum(a.get("unit"), UNITS, "واحد", "rial"),
                                   v_enum(a.get("grain"), GRAINS, "بازه زمانی", "month"), f, t,
                                   stl if src == "ime" else "headline")


def _fx(a: dict) -> dict:
    with _session() as s:
        f, t = _range(a.get("from_month"), a.get("to_month"))
        return fx.fx_series(s, v_enum(a.get("grain"), GRAINS, "بازه زمانی", "month"), f, t)


def _margins(a: dict) -> dict:
    with _session() as s:
        f, t = _range(a.get("from_month"), a.get("to_month"))
        return margins.margins(s, v_enum(a.get("method"), METHODS, "روش انرژی", "norm"),
                               v_enum(a.get("unit"), UNITS, "واحد", "rial"),
                               v_enum(a.get("source"), SOURCES, "منبع", "ime"), f, t)


def _ratios_ref(a: dict) -> dict:
    with _session() as s:
        f, t = _range(a.get("from_month"), a.get("to_month"))
        return ratios.ratios_ref(s, v_enum(a.get("source"), SOURCES, "منبع", "ime"),
                                 v_enum(a.get("ref"), REFS, "مرجع شمش", "codal_domestic"),
                                 v_products(s, _csv(a.get("products"))), f, t)


def _ratio_matrix(a: dict) -> dict:
    with _session() as s:
        month = v_ym(a.get("month")) or common.last_ended_ym()
        return ratios.ratio_matrix(s, month, v_enum(a.get("source"), SOURCES, "منبع", "ime"))


def _ratio_pair(a: dict) -> dict:
    with _session() as s:
        f, t = _range(a.get("from_month"), a.get("to_month"))
        return ratios.ratio_pair(s, v_product(s, a.get("a"), "محصول صورت"),
                                 v_product(s, a.get("b"), "محصول مخرج"),
                                 v_enum(a.get("source_a"), SOURCES, "منبع صورت", "ime"),
                                 v_enum(a.get("source_b"), SOURCES, "منبع مخرج", "ime"), f, t)


def _balance(a: dict) -> dict:
    with _session() as s:
        return m_balance.balance(s, v_product(s, a.get("product")))


def _codal_billet(a: dict) -> dict:
    with _session() as s:
        f, t = _range(a.get("from_month"), a.get("to_month"))
        return m_codal.billet_table(s, f, t)


def _codal_company(a: dict) -> dict:
    ticker = a.get("ticker")
    if not ticker:
        raise HTTPException(422, "نماد شرکت لازم است.")
    with _session() as s:
        view = m_codal.company_view(s, ticker.strip())
    if view is None:
        raise HTTPException(404, f"شرکتی با نماد «{ticker}» ثبت نشده است.")
    return view


def _codal_letters(a: dict) -> list[dict]:
    st = v_enum(a.get("status"), PARSE_STATUSES, "وضعیت", "") or None
    with _session() as s:
        return m_codal.letters(s, a.get("ticker") or None, st)


def _opportunities(a: dict) -> dict:
    fam = v_enum(a.get("family"), m_opp.FAMILIES, "خانواده فرصت", "") or None
    n = int(a.get("limit", m_opp.DEFAULT_LIMIT))
    if not 1 <= n <= m_opp.MAX_LIMIT:
        raise HTTPException(422, f"limit باید بین ۱ و {m_opp.MAX_LIMIT} باشد.")
    with _session() as s:
        return m_opp.opportunities(s, family=fam, limit=n)


def _data_quality(a: dict) -> dict:
    with _session() as s:
        return m_quality.quality(s)


def _provenance(a: dict) -> dict:
    with _session() as s:
        return routes_quality.provenance_query(s, **a)


def _global_series(a: dict) -> dict:
    code = (a.get("code") or "").strip() or None
    inst = a.get("instrument")
    if inst is not None and not isinstance(inst, int):
        raise ToolError("instrument must be an integer instrument id.")
    if not code and (inst is not None or a.get("from_day") or a.get("to_day")):
        raise ToolError("instrument, from_day and to_day need a series code.")
    frm = v_day(a["from_day"], "از تاریخ") if a.get("from_day") else None
    to = v_day(a["to_day"], "تا تاریخ") if a.get("to_day") else None
    with _session() as s:
        try:
            return g_read.mcp_series(s, code, inst, frm, to)
        except g_read.NotFound as exc:
            raise HTTPException(404, str(exc)) from None


def _query(a: dict) -> dict:
    if "sql" not in a:
        raise ToolError("Argument 'sql' is required.")
    max_rows = a.get("max_rows", mcp_sql.MAX_ROWS_DEFAULT)
    if isinstance(max_rows, float):
        max_rows = int(max_rows)
    try:
        return mcp_sql.run_query(a["sql"], max_rows)
    except mcp_sql.SqlError as exc:
        raise ToolError(str(exc)) from None


# --- describe_database -----------------------------------------------------------------

DB_CONVENTIONS = [
    "SQLite. Jalali periods are integer columns jyear/jmonth (e.g. 1405, 8) or text "
    "'YYYY/MM/DD' (jdate, period_end); gdate is a Gregorian date stored as text "
    "'YYYY-MM-DD'; timestamps are UTC text 'YYYY-MM-DD HH:MM:SS.ffffff'; booleans are 0/1.",
    "Money is in rial unless noted; Codal amount columns (sales_amount, amount) are in "
    "million rial; prices are per ton.",
    "product_id refers to product.id; product.code is the product code used by the other "
    "tools (billet, rebar, ...). company_id refers to company.id (ticker = Codal symbol).",
    "The other tools compute the dashboard's numbers (benchmark filters, VAT, weighting, "
    "fallbacks); prefer them for prices, ratios and margins, and use SQL for questions "
    "they do not cover.",
]

TABLE_NOTES: dict[str, str] = {
    "product": "Products of the chain; code is the product code; stage is one of ore, "
               "concentrate, pellet, dri, scrap, semi, long, flat, pipe; benchmark_spec is "
               "the spec used as the product's benchmark price; ime_settlement is its "
               "headline IME settlement group (cash or credit).",
    "company": "Companies tracked on Codal; ticker is the Persian Codal symbol (فخوز = "
               "Khuzestan Steel); profile single_step or integrated; main_link_code is the "
               "chain link a single-step producer represents.",
    "chain_link": "Chain links (processing steps): output_product_id, energy norms gas_m3 "
                  "and elec_kwh per ton of output.",
    "chain_link_input": "Inputs of a chain link: tons_per_ton = tons of input per ton of "
                        "output.",
    "energy_tariff": "Energy tariffs in force from (jyear, jmonth) until the next row of the "
                     "same carrier: gas in rial per m3, elec in rial per kWh.",
    "official_ratio": "Official price bands: product price as min_pct..max_pct percent of "
                      "ref_product's price, from (from_jyear, from_jmonth) to (to_jyear, "
                      "to_jmonth), open-ended when to_* is NULL.",
    "mapping_rule": "Rules that map source rows (ime, codal, bazaar) to products by category "
                    "and/or name pattern (regex), optionally per company; is_benchmark marks "
                    "IME benchmark rows; higher priority wins.",
    "ime_trade": "One row per Iran Mercantile Exchange physical-market trade report line "
                 "(steel, iron ore, sponge iron). price_min/price_avg/price_max/base_price "
                 "are rial per ton (IME publishes rial per kg; stored x1000); qty, offered "
                 "and demand are tons; value_rial is the trade value in rial. Prices are "
                 "NULL for unsold offers (qty 0) and for rows in another unit or currency. "
                 "product_id/is_benchmark come from the mapping rules; settlement is IME's "
                 "«نوع تسویه» text (نقدی = paid in cash; «نقدی / اعتباری» or «اعتباری» = "
                 "credit allowed; NULL = empty at IME, old trades). The dashboard uses rows "
                 "with is_benchmark = 1, a product, qty > 0, price_avg > 0 and rial currency, "
                 "weighted by qty, and never averages cash and credit lots together: a "
                 "product's figure uses its headline group (product.ime_settlement); a month "
                 "where none of its benchmark lots has a settlement uses the unlabelled ones. "
                 "Negative report_pk values are generated keys.",
    "codal_letter": "Codal monthly activity reports, one per tracing_no; jyear/jmonth is the "
                    "report month, period_end Jalali 'YYYY/MM/DD', publish_dt Jalali "
                    "'YYYY/MM/DD HH:MM:SS'; superseded_by points to the amending letter; "
                    "parse_status one of " + ", ".join(PARSE_STATUSES) + ".",
    "codal_fact": "Everything parsed from a Codal letter in long format: table_alias, "
                  "row_label, market, col_group, measure, value in unit as printed.",
    "company_month": "Resolved one-month production and sales per company product row "
                     "(raw_name as printed, product_id after mapping), market domestic, "
                     "export or other. prod_qty and sales_qty in tons (when the report's "
                     "unit is a weight; other units are kept and named in check_note), "
                     "sales_amount in million rial, rate = sales_amount x 1e6 / sales_qty in "
                     "rial per unit. derivation: month_column (one-month column) or ytd_diff "
                     "(difference of year-to-date figures).",
    "company_energy_month": "One-month energy use per company: carrier gas, elec, water or "
                            "other; qty in unit as printed (electricity normally MWh, gas "
                            "m3); rate in rial per unit; amount in million rial.",
    "company_input_month": "One-month raw-material purchases per company: origin domestic "
                           "or import; qty in unit as printed; rate in rial per unit; amount "
                           "in million rial.",
    "price_obs": "Free-market (source bazaar) and global (source global) price observations "
                 "entered by editors: price per ton in currency IRR (rial) or USD; basis "
                 "ex_vat or inc_vat (the dashboard converts inc_vat to ex-VAT).",
    "fx_rate": "Daily US dollar rate in rial: kind free (free market) or nima; open, high, "
               "low, close.",
    "national_stat": "National statistics per product, cumulative from the start of the "
                     "Jalali year (tons): measure production, import, export or consumption; "
                     "status draft or approved (the dashboard uses approved rows only).",
    "raw_document": "Raw responses fetched by the collectors (gzip files; path relative to "
                    "the raw folder).",
    "collector_run": "One row per collector run or window: status ok, failed, empty or "
                     "running; rows written; error text; started_at/finished_at in UTC.",
    "mkt_series": "Global market series catalog (seeds/global_series.yaml): code, names, "
                  "product_id it informs (NULL for none); chain = 1 marks the product's "
                  "series whose primary instrument feeds the global price source.",
    "mkt_instrument": "One provider assessment of a series: (provider, symbol, bate, "
                      "calc_type) unique; currency (rate = an FX rate) and uom (t, dmt, wmt, "
                      "dmtu, mt) of the published value; is_primary = the series' display "
                      "instrument; verify = 1 when the code is unconfirmed (verify_note); "
                      "aliases separated by |; attribution = credit line to show.",
    "mkt_spec_version": "Spec/grade of an instrument in force from effective_from (NULL = "
                        "since launch); a later version is a break (values across it are "
                        "never spliced).",
    "mkt_import": "One imported file (kind file, manual or collector): sha256 unique, "
                  "raw_document_id = the stored file, preset, imported_by/imported_at (UTC), "
                  "counts inserted/unchanged/revised/rejected/skipped; evidence_* = the "
                  "source document of a manual entry.",
    "mkt_obs": "Global observations as published (value in the instrument's currency and "
               "uom, never converted): assess_date (Gregorian) with jdate/jyear/jmonth; "
               "status current (shown), pending (a changed value awaiting an editor), "
               "superseded (replaced by an accepted revision) or rejected; revision 0, 1, ...; "
               "corrected = provider correction flag; row_ref = cell in the imported file. "
               "Use status = 'current' for the values the dashboard shows.",
    "data_import": "One file an editor imported for a collected source (source ime = IME "
                   "trade report, fx = dollar rates, codal = company months): sha256 unique "
                   "per source, raw_document_id = the stored file, layout, imported_by/"
                   "imported_at (UTC), counts. ime_trade, fx_rate and company_month rows "
                   "from such a file carry import_id (= data_import.id) and row_ref (sheet "
                   "and row); collected rows have import_id NULL.",
}


def _fk(col) -> str | None:
    fks = list(col.foreign_keys)
    return fks[0].target_fullname if fks else None


def _describe(a: dict) -> dict:
    tables = []
    for t in Base.metadata.sorted_tables:
        if t.name in mcp_sql.DENIED_TABLES:
            continue
        cols = [{"name": c.name, "type": str(c.type), "nullable": bool(c.nullable),
                 "primary_key": bool(c.primary_key), "foreign_key": _fk(c)} for c in t.columns]
        entry: dict = {"name": t.name, "note": TABLE_NOTES.get(t.name, ""), "columns": cols}
        uniq = sorted([c.name for c in u.columns] for u in t.constraints
                      if isinstance(u, UniqueConstraint))
        if uniq:
            entry["unique"] = uniq
        checks = sorted(str(c.sqltext) for c in t.constraints if isinstance(c, CheckConstraint))
        if checks:
            entry["checks"] = checks
        tables.append(entry)
    return {"dialect": "sqlite", "conventions": DB_CONVENTIONS,
            "not_accessible": sorted(mcp_sql.DENIED_TABLES), "tables": tables}


# --- registry --------------------------------------------------------------------------

MONTH_RANGE = {"from_month": FROM, "to_month": TO}

TOOL_LIST: list[Tool] = [
    Tool("get_catalog", "Catalog: products, chain links, companies, sources",
         "Reference data (same as the dashboard's /api/meta): products (code, Persian "
         "name, stage, sort order), chain links (output, inputs with tons_per_ton, gas_m3 "
         "and elec_kwh norms per ton of output), tracked Codal companies (ticker, name, "
         "profile), price sources, data freshness per source (last date, ok/stale/empty) "
         "and the month range with data. Call this first to learn the product codes.",
         _catalog),
    Tool("get_overview", "Chain overview for the last complete month",
         "Chain overview (same as /api/overview); ym is the last complete Jalali month. For "
         "each product: the chosen source's latest monthly price up to ym and at most 12 "
         "months old (price_ym), change_pct versus the previous month with data, "
         "ratio_to_ref (fraction of the reference billet price of that month), the official "
         "band, the average price of the last 7 days and that month's volume (tons). For "
         "each chain link: the latest month with a spread (margin 1), energy_cost, margin "
         "(margin 2 = spread - energy) and margin_pct, products priced from a fallback "
         "source, and missing products when there is no spread. Also the reference billet "
         "value and the latest free-market and NIMA dollar.",
         _overview, {"source": SOURCE, "ref": REF, "method": METHOD, "unit": UNIT}),
    Tool("get_price_series", "Price series per product",
         "Monthly or daily price series (same as /api/series/prices): x is the list of "
         "Jalali months (or trading days for grain=day); each series has key (product "
         "code), name_fa, data (price per ton, aligned with x, null where missing) and "
         "volume (tons; ime and codal only). ime = volume-weighted benchmark trades of one "
         "settlement group (settlement, default the product's headline group); ime entries "
         "also carry settlement, settlement_fa, headline and breaks (where unlabelled old "
         "history ends); codal "
         "= tracked companies' domestic sales amount / tons; bazaar/global = mean of "
         "observations, ex-VAT; global for a product with a chain series = that series' "
         "primary instrument, converted with the free dollar (derived). Codal has no daily "
         "grain (answers monthly). Includes the "
         "current, unfinished month.",
         _price_series, {"products": PRODUCTS, "source": SOURCE, "unit": UNIT, "grain": GRAIN,
                         "settlement": SETTLEMENT, **MONTH_RANGE}),
    Tool("get_fx", "Free-market and NIMA dollar",
         "US dollar rate in rial (same as /api/fx): series free (free market), nima and "
         "gap_pct (free / nima - 1, in percent); monthly means or daily closes.",
         _fx, {"grain": GRAIN, **MONTH_RANGE}),
    Tool("get_margins", "Chain-link spreads and margins",
         "Per chain link and month (same as /api/margins): spread (margin 1) = output price "
         "- sum(tons_per_ton x input price), energy cost per ton, margin (margin 2) = spread "
         "- energy, margin_pct = margin / output price x 100; fallback lists products priced "
         "from another source and for how many months. method=norm: gas_m3 x gas tariff + "
         "elec_kwh x electricity tariff (null where no tariff is entered); method=actual: "
         "companies' Codal energy, plus a calibration table (actual / norm-implied energy "
         "cost, flagged outside 0.7-1.4). caveats explain gaps (Persian).",
         _margins, {"method": METHOD, "unit": UNIT, "source": SOURCE, **MONTH_RANGE}),
    Tool("get_ratios_to_billet", "Product prices as a fraction of the reference billet",
         "Monthly price of each product divided by the reference billet price of the same "
         "month (same as /api/ratios/ref): fractions (0.22 = 22%), plus the official bands "
         "(min_pct/max_pct in percent) for those products.",
         _ratios_ref, {"source": SOURCE, "ref": REF, "products": PRODUCTS, **MONTH_RANGE}),
    Tool("get_ratio_matrix", "Cross-price ratio matrix for one month",
         "Matrix of price ratios between all products for one month (same as "
         "/api/ratios/matrix): matrix[i][j] = price of product i / price of product j, null "
         "where a price is missing.",
         _ratio_matrix, {"month": _month("Month; omitted: the last complete month."),
                         "source": SOURCE}),
    Tool("get_ratio_pair", "Price ratio of two products over time",
         "Monthly ratio of product a's price (source_a) to product b's price (source_b), "
         "as a fraction (same as /api/ratios/pair).",
         _ratio_pair,
         {"a": {"type": "string", "description": "Numerator product code (from get_catalog)."},
          "b": {"type": "string", "description": "Denominator product code."},
          "source_a": _enum(SOURCES, "ime", "Source of a's price."),
          "source_b": _enum(SOURCES, "ime", "Source of b's price."), **MONTH_RANGE},
         ("a", "b")),
    Tool("get_balance", "Production vs consumption",
         "Production vs consumption of one product per Jalali year (same as /api/balance): "
         "national statistics (approved, entered cumulative from the start of the year; "
         "monthly and cumulative arrays of 12 values per year for production, import, "
         "export and consumption; apparent consumption = production + import - export when "
         "consumption is not entered) and the Codal panel (sum of tracked listed "
         "producers' production and sales, share_pct of national production). Tons.",
         _balance, {"product": {"type": "string", "description": "Product code (from "
                                "get_catalog), e.g. billet."}}, ("product",)),
    Tool("get_codal_billet", "Khuzestan Steel's Codal billet rate",
         "Khuzestan Steel's (فخوز) monthly billet sales from its Codal monthly report (same "
         "as /api/codal/billet): domestic, export and blended rate in rial per ton (amount / "
         "tons sold) and in USD at the month's free-market dollar, quantities, production, "
         "the report's tracing number and URL. This is the Codal billet rate used as the "
         "reference billet.",
         _codal_billet, dict(MONTH_RANGE)),
    Tool("get_codal_company", "One company's Codal monthly figures",
         "One company's resolved Codal monthly rows (same as /api/codal/company): products "
         "per raw name and market (sales_qty and prod_qty in tons and rate in rial per ton "
         "where the report gives a weight unit, otherwise in the report's unit; amount in "
         "million rial), energy per carrier (qty, rate in rial per unit, amount in million "
         "rial) and raw-material purchases, all aligned with x (Jalali months).",
         _codal_company, {"ticker": {"type": "string", "description": "Codal ticker (Persian "
                                     "symbol) from get_catalog companies, e.g. فخوز."}},
         ("ticker",)),
    Tool("list_codal_letters", "Codal monthly reports fetched",
         "Codal monthly-report letters known to the app, newest first, at most 2000 (same as "
         "/api/codal/letters): tracing number, ticker, title, period_end, publish_dt, "
         "amendment flag, parse_status and URL. Returned as {\"items\": [...]}.",
         _codal_letters,
         {"ticker": {"type": "string", "description": "Codal ticker; omitted: all companies."},
          "status": _enum(PARSE_STATUSES, None, "Parse status filter; omitted: any status.")}),
    Tool("get_opportunities", "Opportunities: unusual prices, margins and company sales",
         "Scored opportunities (same as /api/opportunities), sorted by score 0-100: "
         "cheap_vs_chain (a product's price as a fraction of the reference billet at a "
         "historical extreme percentile or outside its official band), margin_swing (a chain "
         "link's spread share moving unusually, turning negative/positive or at a multi-year "
         "high/low) and company (a tracked company's Codal sales rate at a discount or "
         "premium to the IME price, or its tons sold up or down a lot year on year). Each "
         "item has direction, title_fa/summary_fa/why_fa (Persian), metrics, a 24-month "
         "spark and provenance refs. Only fresh sources produce items; stale ones are listed "
         "in warnings.",
         _opportunities,
         {"family": _enum(m_opp.FAMILIES, None, "Opportunity family; omitted: all."),
          "limit": {"type": "integer", "minimum": 1, "maximum": m_opp.MAX_LIMIT,
                    "default": m_opp.DEFAULT_LIMIT,
                    "description": f"Maximum items (1-{m_opp.MAX_LIMIT}, default "
                                   f"{m_opp.DEFAULT_LIMIT})."}}),
    Tool("get_data_quality", "Data quality: health, completeness, audit",
         "How far the data can be trusted (same as /api/quality): per source (ime, codal, fx, "
         "bazaar, global, national) status ok/warn/fail/empty, last date, last collector run "
         "and issues (codes stale, gap, outlier, parser_drift, refetch_diff, rate_mismatch, "
         "identity, unmapped, thin, cooldown, format, run_failed; Persian messages); "
         "completeness (expected vs present months per IME benchmark product and Codal "
         "company, trading days per FX series, missing months most recent first); Codal "
         "backfill per ticker (resolved/expected months, queued/failed/needs_review letters, "
         "company identity checked against Codal); and the latest audit result (checks "
         "reparse, refetch, outliers, unmapped, thin, rate, identity, amendments, letters, "
         "fx_refetch, fx_columns, fx_gap with counts and up to 10 sample rows), or null.",
         _data_quality),
    Tool("get_provenance", "Evidence behind one number",
         "The evidence behind one dashboard number (same as /api/provenance): value, unit, "
         "method (Persian), source, period and evidence — IME trades behind a price (20 "
         "largest by value, total count), the Codal letter and parsed rows, the daily dollar "
         "rates behind a monthly mean, manual price observations — or, for ratios and "
         "margins, the components each with its own reference to query again. kind=price: "
         "product, source, ym or day, optional settlement (ime; the trades carry IME's "
         "settlement text and other_group gives the other group's price); fx: fx "
         "(free/nima), ym or day; codal: ticker, ym, "
         "optional product and market; ratio: product, source, ym and ref or b; margin: "
         "link, method, source, ym, optional metric; global: series, optional instrument, "
         "day (the imported file, row, revisions and attribution of one published global "
         "value). Persian error when there is no value.",
         _provenance,
         {"kind": _enum(m_provenance.KINDS, None, "What the number is."),
          "product": {"type": "string", "description": "Product code (from get_catalog)."},
          "source": SOURCE,
          "ym": _month("Month of the value (or give day)."),
          "day": {"type": "string", "description": "Day of the value, Jalali YYYY/MM/DD with "
                  "Latin digits (price: ime, bazaar, global; fx)."},
          "fx": _enum(m_provenance.FX_KINDS, "free", "Dollar series (kind=fx)."),
          "ticker": {"type": "string", "description": "Codal ticker, e.g. فخوز (kind=codal)."},
          "market": _enum(m_provenance.MARKETS, "domestic", "Sales market for a Codal product "
                          "rate (kind=codal with product); blend = domestic and export."),
          "ref": REF | {"description": "Reference billet (kind=ratio; give ref or b). One of: "
                        + ", ".join(REFS) + "."},
          "b": {"type": "string", "description": "Denominator product code (kind=ratio; give "
                "ref or b)."},
          "source_b": _enum(SOURCES, None, "Source of b's price; default: source."),
          "link": {"type": "string", "description": "Chain link code (from get_catalog; "
                   "kind=margin)."},
          "method": METHOD,
          "metric": _enum(m_provenance.METRICS, "margin", "Which margin value (kind=margin)."),
          "series": {"type": "string", "description": "Global series code (from "
                     "get_global_series; kind=global)."},
          "instrument": {"type": "integer", "description": "Instrument id (kind=global; "
                         "default: the series' primary instrument)."},
          "settlement": _enum(m_provenance.PROV_SETTLEMENTS, "headline",
                              SETTLEMENT_DOC + " (kind=price, source=ime)")},
         ("kind",)),
    Tool("get_global_series", "Global market series (Platts, Fastmarkets, World Bank, ...)",
         "Global benchmark series (same as /api/global/series): without code, every series "
         "(code, names, product, unit_display, primary instrument, instruments with provider, "
         "symbol, bate, calc_type, currency, uom, basis, frequency, spec, attribution, "
         "last_date, count; latest value and stale flag). With code, one series (same as "
         "/api/global/series/{code}): x (Jalali days), values (as published, in the "
         "instrument's currency and unit, never converted or averaged across providers), "
         "gdates, breaks (spec changes; values across a break are not comparable), corrected "
         "days, pending revision days, attribution. Only current values; missing days are "
         "not filled.",
         _global_series,
         {"code": {"type": "string", "description": "Series code; omit for the list."},
          "instrument": {"type": "integer", "description": "Instrument id within the series "
                         "(default: primary)."},
          "from_day": {"type": "string", "description": "First Jalali day YYYY/MM/DD."},
          "to_day": {"type": "string", "description": "Last Jalali day YYYY/MM/DD."}}),
    Tool("describe_database", "Database tables and columns",
         "Tables and columns of the app's SQLite database (types, nullability, keys, "
         "allowed values) with notes on units and keys, for writing query_database "
         "queries. The user, audit and token tables are not included.",
         _describe),
    Tool("query_database", "Read-only SQL query",
         "Run one read-only SQLite query (SELECT, WITH ... SELECT or VALUES) on the app's "
         "database and get {columns, rows, row_count, truncated}. Exactly one statement; "
         "only comments may follow it. No writes, PRAGMA, ATTACH or transactions; the "
         "tables users, audit_log and api_token cannot be read. Stopped after "
         f"{mcp_sql.TIMEOUT_SECONDS:g} seconds; at most max_rows rows (truncated = true when "
         "more exist). Call describe_database first for table and column names and units.",
         _query,
         {"sql": {"type": "string", "description": "One SQLite SELECT statement."},
          "max_rows": {"type": "integer", "minimum": 1, "maximum": mcp_sql.MAX_ROWS_CAP,
                       "default": mcp_sql.MAX_ROWS_DEFAULT,
                       "description": f"Maximum rows to return (1-{mcp_sql.MAX_ROWS_CAP}, "
                                      f"default {mcp_sql.MAX_ROWS_DEFAULT})."}},
         ("sql",)),
]

TOOLS: dict[str, Tool] = {t.name: t for t in TOOL_LIST}


def list_tools() -> list[dict]:
    return [t.describe() for t in TOOL_LIST]
