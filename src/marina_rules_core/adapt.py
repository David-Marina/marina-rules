"""``marina-rules adapt`` — turn a backtest engine's trade export into the rows ``marina-check`` reads.

A fill log from an engine has its own column names, its own way of writing a security code and a date, and usually no
previous close. This module rewrites it, and joins what the engine did not export from a data vendor's tables:

    marina-rules adapt trades.csv --format rqalpha --bars daily.csv --bars-format tushare -o fills.csv
    marina-check trades.csv --format rqalpha --bars daily.csv --bars-format tushare        # adapt, then check

  FILLS     the engine's trades                              --format   (default: generic)
  --bars    daily bars: previous close, day high / low, ST   --bars-format
  --listing listing dates (for the listing-window scopes)    --listing-format
  --st      one row per (security, day) on which it was ST   --st-format
  --list-formats   every format with the columns it reads and what that reading rests on

Output includes every Standard fill log v1 column and registry context key, plus the diagnostic ``row_error``.
An explicit ``scope`` is preserved. All registry context columns pass through every format and CSV output;
``--map`` can name each explicitly. The immutable returned Table has provenance ``adapted``: checking it or
using ``--format`` never stamps. Write it with ``adapt -o FILE`` and check FILE to stamp the written file.
That stamp does not vouch for the source export; ``source_sha256`` traces the files actually converted.

Nothing is guessed:
  * A format is a declared reading of named columns. Each one states what it rests on (package version and source
    file, or the vendor's documentation). Engines whose export could not be read from a primary source have no
    format here; use ``generic`` with ``--map`` and send a real header so one can be added.
  * ``generic`` recognises common column names (``--list-formats`` prints them). ``--map field=column`` names a column
    outright; ``--side-values buy=A|B,sell=C`` names the cell values; ``--side-from-sign COLUMN`` reads the side from
    the sign of a quantity; ``--date-format iso|yyyymmdd`` fixes the date spelling.
  * No row is dropped. A cell that cannot be read is passed through as written and the checker reports the row as
    ROW_INVALID; the report counts every such cell by reason (``cells_not_read``), so row numbers still match the
    source file.
  * Nothing is settled by picking one of two values. When two columns of the fills can be read as the same field
    and differ — any two of a format's names for it (``st`` and ``is_st``, ``date`` and ``trade_date``, ``price`` and
    ``trade_price``, ``symbol`` and ``vt_symbol``), or one name in two spellings (``prev_close`` and ``PREV_CLOSE``)
    — when the fills and a joined table differ, when a code's suffix and the exchange column name different
    exchanges, when the turnover is not price × quantity, or when it would have to come from a quantity that cannot
    be read, the reason is written into the output column ``row_error``; the checker reports such a row as
    ROW_INVALID, and the report counts them under ``rows_refused``. ``--map field=COLUMN`` says which column a
    field is and ends the comparison for it. The same value in another spelling (``0`` / ``false``, ``SSE`` /
    ``XSHG``) is not a difference, and a column that cannot be read as the field at all (a ``market`` column
    holding a board name) is not compared. ``columns_not_used`` in the report lists the columns of the fills the
    adapter did not read.
  * A joined table must itself say one thing: an ST table with a row that cannot be read or with two answers for
    one security and day, a listing table with two dates for one security and two bars for one security and day
    stop the run (ValueError; exit code 2).
  * A date is a day, optionally followed by a time of day in exchange time (``2024-03-01 09:31:00``,
    ``20240301 093100``; ``+08:00`` is the one UTC offset accepted). Anything else after the day leaves the cell
    unread.
  * ``prev_close`` comes only from a column that the vendor documents as the previous close used for the day's
    price limit. It is never computed from other columns. Bars must be UNADJUSTED; a baostock table that says it is
    adjusted (``adjustflag`` other than 3) is refused.
  * ST: a baostock ``isST`` cell, or an ``--st`` table. With an ``--st`` table a security is "not ST" on a day only
    when the table has rows for that day at all; on a day the table does not cover, ST stays unknown. Unknown ST
    leaves main-board, ChiNext and STAR rows SCOPE_UNDETERMINED unless the check is run with ``--assume-not-st``
    (a relaxed run: no stamp).

The report (JSON, to stderr or ``--report FILE``; ``adapter`` in the checker's output) lists the columns used, the
cells that could not be read, transformations counted by ``conversions``, and how many fills found a bar,
an ST answer and a listing date. Fee and turnover signs and precision are preserved.

From Python: ``rows, report = adapt_rows(df.to_dict("records"), "rqalpha", bars=bars.to_dict("records"),
bars_format="tushare")`` then ``marina_rules.check.check_rows(rows)``. A DataFrame writes a missing cell as NaN,
which is read as the unreadable text ``nan`` (the row is then ROW_INVALID): turn missing cells into None first,
``df.astype(object).where(df.notna(), None).to_dict("records")``.
"""
from __future__ import annotations

import csv
import datetime as _dt
import io
import json
import re
import sys
import hashlib
from decimal import Decimal, localcontext
from dataclasses import replace

from .equity import board_for_code, parse_context_value
from . import registry
from .read import standard_columns, column_signature, read_records

EVENT_CONTEXT_FIELDS = registry.EventFields()

CONTEXT_FIELDS = tuple(k for k in registry.context_names() if k not in ("board", "st"))

OUT_FIELDS = standard_columns()
# row_error: why the adapter could not turn the input into ONE statement about this fill — two columns, or the
# fills and a joined table, that give different values; a turnover that is not price × quantity; a quantity it
# needed and could not read. It never picks one of the two: the checker reports a non-empty row_error as
# ROW_INVALID, so the log gets no stamp.
NUMERIC = ("price", "quantity", "turnover", "fee", "commission", "tax", "transfer_fee", "prev_close", "day_high",
           "day_low")
TURNOVER_TOLERANCE = 0.01      # turnover against price × quantity: an average price rounded to the tick
LOT_SIZES = (1, 10, 100)       # … with the quantity in units, in lots of 10 (bonds) or in lots of 100 (shares)

# --- security codes ---------------------------------------------------------------------------------------------
# Exchange spellings seen in engine and vendor tables → the dataset's market code (ISO 10383).
EXCHANGES = registry.AliasMapping("adapter")
_SUFFIXED = re.compile(r"^(\d{6})\.([A-Z]+)$")          # 000001.SZ  000001.XSHE  000001.SZSE
_PREFIXED = re.compile(r"^([A-Z]+)\.?(\d{6})$")         # sz.000001  SHSE.600000  SZ000001
_BARE = re.compile(r"^\d{6}$")


def split_code(text, exchange=None) -> tuple | None:
    """(six-digit code, market) from one of the usual spellings, or None when it is not one of them.

    ``000001.SZ`` / ``000001.XSHE`` / ``000001.SZSE`` / ``sz.000001`` / ``SHSE.600000`` / ``SZ000001`` / ``000001``.
    ``exchange`` is a separate exchange cell (``SSE``, ``Exchange.SZSE``). A bare code without an exchange takes its
    market from ``board_for_code`` (A-share stock prefixes) and has market '' when that does not know it. An exchange
    token that is not a mainland stock exchange gives None."""
    t = str(text if text is not None else "").strip().upper()
    ex = str(exchange if exchange is not None else "").strip().upper().rsplit(".", 1)[-1]
    m = _SUFFIXED.match(t)
    if m:
        digits, token = m.group(1), m.group(2)
    else:
        m = _PREFIXED.match(t)
        if m:
            token, digits = m.group(1), m.group(2)
        elif _BARE.match(t):
            digits, token = t, ""
        else:
            return None
    markets = set()
    for tok in (token, ex):
        if tok:
            if tok not in EXCHANGES:
                return None
            markets.add(EXCHANGES[tok])
    if len(markets) > 1:
        return None
    if markets:
        return digits, markets.pop()
    bm = board_for_code(digits)
    return digits, (bm[1] if bm else "")


# --- dates ----------------------------------------------------------------------------------------------------------
# After the day only a time of day may follow (exchange time; +08:00 is the one offset accepted), as in the checker:
# "2024-03-01 XYZ" or "2024-03-01 or 2024-03-04" is not a date.
_TAIL = r"(?:[T ](?:\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?|\d{6})(?:\+08(?::?00)?)?)?"       # 09:31:00 or 093100
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})" + _TAIL + "$")
_YMD8 = re.compile(r"^(\d{4})(\d{2})(\d{2})" + _TAIL + "$")
_YEAR_FIRST = re.compile(r"^(\d{4})[/.-](\d{1,2})[/.-](\d{1,2})" + _TAIL + "$")
DATE_FORMATS = ("auto", "iso", "yyyymmdd")


def to_iso(value, fmt: str = "auto") -> str | None:
    """``YYYY-MM-DD`` from a date cell, or None. ``iso``: an ISO date or timestamp. ``yyyymmdd``: eight digits.
    ``auto``: either of those, or a year-first date with ``/`` ``.`` ``-`` (2020/1/2). A date object is accepted in
    every mode. Day-first and month-first spellings are never read: 03/04/2020 has no single meaning."""
    if isinstance(value, _dt.datetime):
        if value.utcoffset() is not None:
            value = value.astimezone(_dt.timezone(_dt.timedelta(hours=8)))
        value = value.date().isoformat()
    elif isinstance(value, _dt.date):
        value = value.isoformat()
    t = str(value if value is not None else "").strip()
    for name, rx in (("iso", _ISO), ("yyyymmdd", _YMD8), ("auto", _YEAR_FIRST)):
        if fmt not in ("auto", name):
            continue
        m = rx.match(t)
        if m:
            try:
                return _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
            except ValueError:
                return None
    return None


# --- formats --------------------------------------------------------------------------------------------------------
_BUY = ("buy", "b", "long", "买", "买入", "证券买入", "多")
_SELL = ("sell", "s", "short", "卖", "卖出", "证券卖出", "空")

FILL_FORMATS = {
    "generic": {
        "title": "any table: common column names, or name them with --map",
        "columns": {"date": ("date", "trade_date", "datetime", "trading_datetime", "trade_time", "time", "created_at",
                             "dt", "日期", "成交日期", "成交时间", "交易日期"),
                    "code": ("code", "symbol", "ts_code", "order_book_id", "vt_symbol", "security", "security_code",
                             "stock_code", "instrument", "sid", "证券代码", "股票代码", "标的"),
                    "exchange": ("exchange", "market", "交易所"),
                    "side": ("side", "direction", "action", "trade_side", "买卖", "买卖方向", "买卖标志", "交易类型",
                             "操作"),
                    "price": ("price", "last_price", "trade_price", "traded_price", "deal_price", "avg_price",
                              "成交价", "成交价格", "成交均价"),
                    "quantity": ("quantity", "qty", "volume", "amount_shares", "shares", "last_quantity",
                                 "traded_volume", "filled", "成交数量", "成交量"),
                    "turnover": ("turnover", "total_money", "traded_amount", "trade_value", "成交金额", "成交额"),
                    "fee": ("fee", "fees", "transaction_cost", "total_fee", "trading_fee", "cost", "手续费", "费用",
                            "交易费用", "总费用"),
                    "commission": ("commission", "佣金"),
                    "tax": ("tax", "stamp_tax", "stamp_duty", "印花税"),
                    "transfer_fee": ("transfer_fee", "过户费"),
                    "prev_close": ("prev_close", "pre_close", "preclose", "前收盘", "前收盘价", "昨收", "昨收价"),
                    "day_high": ("day_high",), "day_low": ("day_low",),
                    "st": ("st", "st_status", "is_st", "isst"),
                    "list_date": ("list_date", "listed_date", "ipo_date", "ipodate", "上市日期"),
                    "scope": ("scope",), "board": ("board",), "decimals": ("decimals",),
                    **{k: (k,) for k in CONTEXT_FIELDS}},
        "side_values": {"buy": _BUY, "sell": _SELL},
        "basis": "column-name conventions only; say --map / --side-values when a table differs",
        "notes": ("a fee is taken from one total-fee column, or from commission + tax (+ transfer fee) when both a "
                  "commission and a tax column exist; a commission column alone is not a total and is left out",),
    },
    "rqalpha": {
        "title": "RQAlpha sys_analyser: trades.csv of --report, or result['trades']",
        "columns": {"date": ("datetime",), "code": ("order_book_id",), "side": ("side",), "price": ("last_price",),
                    "quantity": ("last_quantity",), "fee": ("transaction_cost",)},
        "side_values": {"buy": ("buy",), "sell": ("sell",)},
        "basis": "rqalpha 6.5.0, rqalpha/mod/rqalpha_mod_sys_analyser/mod.py (_to_trade_record) and report/report.py",
        "notes": ("transaction_cost is the engine's own commission + tax, so FEE_BELOW_STATUTORY tests the engine's "
                  "fee model", "last_price is the engine's matching price; it must be on the same unadjusted basis "
                  "as the bars joined to it"),
    },
    "vnpy": {
        "title": "vn.py TradeData rows (symbol, exchange, direction, price, volume, datetime), e.g. from get_all_trades()",
        "columns": {"date": ("datetime",), "code": ("symbol", "vt_symbol"), "exchange": ("exchange",),
                    "side": ("direction",), "price": ("price",), "quantity": ("volume",)},
        "side_values": {"buy": ("long", "多", "direction.long"), "sell": ("short", "空", "direction.short")},
        "basis": "vnpy 4.5.0, vnpy/trader/object.py (TradeData) and vnpy/trader/constant.py (Direction, Exchange)",
        "notes": ("TradeData carries no fee: FEE_BELOW_STATUTORY cannot be checked",
                  "vn.py has no fill export of its own; write the TradeData attributes to a table yourself"),
    },
    "backtrader": {
        "title": "backtrader Transactions analyzer rows: date, amount, price, sid, symbol, value",
        "columns": {"date": ("date", "datetime"), "code": ("symbol",), "price": ("price",), "quantity": ("amount",)},
        "side_from_sign": "amount",
        "basis": "backtrader 1.9.78.123, backtrader/analyzers/transactions.py",
        "notes": ("the analyzer nets every fill of one data feed within a bar into one row: a buy and a sell in the "
                  "same bar cancel, and the price is the net position's price, not a fill price",
                  "no fee column: FEE_BELOW_STATUTORY cannot be checked",
                  "symbol is the data feed's name; it must be a security code"),
    },
    "gm": {
        "title": "掘金 gm execution reports (ExecRpt): symbol, side, price, volume, amount, created_at",
        "columns": {"date": ("created_at",), "code": ("symbol",), "side": ("side",), "price": ("price",),
                    "quantity": ("volume",), "turnover": ("amount",)},
        "side_values": {"buy": ("1", "orderside_buy"), "sell": ("2", "orderside_sell")},
        "basis": "myquant.cn API documentation (ExecRpt, OrderSide), read 2026-11-14",
        "notes": ("no fee field: FEE_BELOW_STATUTORY cannot be checked",),
    },
}

BAR_FORMATS = {
    "generic": {
        "title": "any daily table: common column names",
        "columns": {"code": ("code", "ts_code", "symbol", "order_book_id", "证券代码", "股票代码"),
                    "date": ("date", "trade_date", "日期", "交易日期"),
                    "prev_close": ("prev_close", "pre_close", "preclose", "前收盘", "前收盘价", "昨收", "昨收价"),
                    "day_high": ("high", "day_high", "最高", "最高价"), "day_low": ("low", "day_low", "最低", "最低价"),
                    "st": ("st", "st_status", "is_st", "isst")},
        "basis": "column-name conventions only; the table must be unadjusted and its previous close must be the "
                 "exchange's reference price on ex-rights days",
    },
    "tushare": {
        "title": "Tushare Pro daily: ts_code, trade_date, high, low, pre_close",
        "columns": {"code": ("ts_code",), "date": ("trade_date",), "prev_close": ("pre_close",),
                    "day_high": ("high",), "day_low": ("low",)},
        "date_format": "yyyymmdd",
        "basis": "tushare.pro documentation of daily, read 2026-11-14: unadjusted; pre_close is 昨收价【除权价】",
    },
    "baostock": {
        "title": "baostock query_history_k_data_plus: date, code, high, low, preclose [, isST, adjustflag]",
        "columns": {"code": ("code",), "date": ("date",), "prev_close": ("preclose",), "day_high": ("high",),
                    "day_low": ("low",), "st": ("isst",), "adjustflag": ("adjustflag",)},
        "date_format": "iso",
        "basis": "baostock documentation (mirror), read 2026-11-14: preclose on an ex-rights day is the price the "
                 "exchange computes and publishes; adjustflag 3 = unadjusted; isST 1 = ST",
    },
    "rqdata": {
        "title": "RQData get_price (adjust_type='none') written as a table: order_book_id, date, high, low, prev_close",
        "columns": {"code": ("order_book_id",), "date": ("date",), "prev_close": ("prev_close",),
                    "day_high": ("high",), "day_low": ("low",)},
        "basis": "ricequant.com RQData documentation, read 2026-11-14: prev_close is the previous close as disclosed "
                 "by the exchange and is not affected by the adjust type; get_price adjusts by default "
                 "(adjust_type='pre') — the table must have been fetched with adjust_type='none'",
    },
}

LISTING_FORMATS = {
    "generic": {"title": "any table with a code and a listing date",
                "columns": {"code": ("code", "ts_code", "symbol", "order_book_id", "证券代码", "股票代码"),
                            "list_date": ("list_date", "listed_date", "ipo_date", "ipodate", "上市日期")},
                "basis": "column-name conventions only"},
    "tushare": {"title": "Tushare Pro stock_basic: ts_code, list_date",
                "columns": {"code": ("ts_code",), "list_date": ("list_date",)},
                "basis": "tushare.pro documentation of stock_basic, read 2026-11-14 (list_date as YYYYMMDD)"},
    "baostock": {"title": "baostock query_stock_basic: code, ipoDate",
                 "columns": {"code": ("code",), "list_date": ("ipodate",)},
                 "basis": "baostock documentation (mirror), read 2026-11-14"},
    "rqdata": {"title": "RQData instruments: order_book_id, listed_date",
               "columns": {"code": ("order_book_id",), "list_date": ("listed_date",)},
               "basis": "ricequant.com RQData documentation, read 2026-11-14"},
}

ST_FORMATS = {
    "generic": {"title": "one row per (code, date) on which the security was ST; an optional st column gives the value",
                "columns": {"code": ("code", "ts_code", "symbol", "order_book_id", "证券代码", "股票代码"),
                            "date": ("date", "trade_date", "日期", "交易日期"), "st": ("st", "st_status", "is_st", "isst")},
                "basis": "column-name conventions only"},
    "tushare": {"title": "Tushare Pro stock_st: ts_code, trade_date (every row is an ST security on that day)",
                "columns": {"code": ("ts_code",), "date": ("trade_date",)},
                "basis": "tushare.pro documentation of stock_st, read 2026-11-14"},
}

# exactly the spellings the adapters converted before 1.2.0 (a float column exported by pandas writes 1.0 / 0.0)
BOOLEAN_ALIASES = {"1": "true", "1.0": "true", "t": "true", "true": "true", "y": "true", "yes": "true",
                   "0": "false", "0.0": "false", "f": "false", "false": "false", "n": "false", "no": "false"}


# --- helpers --------------------------------------------------------------------------------------------------------
def _key(name) -> str:
    return str(name if name is not None else "").strip().lstrip("﻿").lower()


def _cell(v) -> str:
    return "" if v is None else str(v).strip()


def _num(v):
    try:
        x = float(_cell(v))
    except ValueError:
        return None
    return x if x == x and abs(x) != float("inf") else None


def _fmt(x: float) -> str:
    text = format(x, 'f')
    if '.' in text:
        return text.rstrip('0').rstrip('.')
    return text


def _bool(v) -> str:
    t = _cell(v).lower()
    return BOOLEAN_ALIASES.get(t, "")


def _same(a, b) -> bool:
    """Two readings of one field (numbers within rounding noise, anything else equal)."""
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))
    return a == b


def _twins(header: list, spec: dict, cols: dict, mapping: dict | None) -> dict:
    """field → the header's other columns that carry the same field: another of the format's names for it (``st``
    and ``is_st``, ``date`` and ``trade_date``, ``price`` and ``trade_price``) or the chosen name in another case or
    with other white space (``prev_close`` and ``PREV_CLOSE``). The adapter reads the first; a row where another
    one says something else is refused, not settled. A field the caller named with ``--map`` has no twins: the
    caller has said which column it is."""
    out = {}
    for field, col in cols.items():
        if field in (mapping or {}):
            continue
        names = set(spec.get(field, ())) | {_key(col)}
        others = [h for h in header if h != col and _key(h) in names]
        if others:
            out[field] = others
    return out


def _refuse(row: dict, counter: dict, reason: str, text: str, i: int) -> None:
    row["row_error"] = (row["row_error"] + "; " if row["row_error"] else "") + text
    _bump(counter, reason, i)


def _resolve_columns(header: list, spec: dict, mapping: dict | None, what: str) -> dict:
    """field → the header's own column name, from ``--map`` first, then the format's names in order."""
    by_key = {}
    for h in header:
        by_key.setdefault(_key(h), h)
    out = {}
    for field, col in (mapping or {}).items():
        if _key(col) not in by_key:
            raise ValueError(f"{what}: --map {field}={col}: no column {col!r}; columns are {', '.join(map(str, header))}")
        out[field] = by_key[_key(col)]
    for field, names in spec.items():
        if field not in out:
            for n in names:
                if n in by_key:
                    out[field] = by_key[n]
                    break
    return out


def _need(cols: dict, fields: tuple, what: str, header: list, fmt: str) -> None:
    missing = [f for f in fields if f not in cols]
    if missing:
        raise ValueError(f"{what} (format {fmt}): no column found for {', '.join(missing)}; columns are "
                         f"{', '.join(map(str, header))} — name it with --map {missing[0]}=COLUMN, or pick another format")


def _header(rows: list) -> list:
    seen: dict = {}
    for r in rows:
        for k in r:
            if k is not None:
                seen.setdefault(k, None)
    return list(seen)


def _bump(counter: dict, reason: str, row: int) -> None:
    c = counter.setdefault(reason, {"rows": 0, "first_rows": []})
    c["rows"] += 1
    if len(c["first_rows"]) < 10:
        c["first_rows"].append(row)


# --- the adapter -----------------------------------------------------------------------------------------------------
def adapt_rows(fills, fmt: str = "generic", *, bars=None, bars_format: str = "generic", listing=None,
               listing_format: str = "generic", st=None, st_format: str = "generic", mapping: dict | None = None,
               side_values: dict | None = None, side_from_sign: str | None = None,
               date_format: str | None = None) -> tuple:
    """(rows for ``check_rows``, report). ``fills`` / ``bars`` / ``listing`` / ``st``: iterables of dicts (a
    ``csv.DictReader``, ``DataFrame.to_dict("records")``). See the module docstring; a bad option or a table without
    the columns its format needs raises ValueError."""
    for name, table, known in ((fmt, "fill", FILL_FORMATS), (bars_format, "bar", BAR_FORMATS),
                               (listing_format, "listing", LISTING_FORMATS), (st_format, "ST", ST_FORMATS)):
        if name not in known:
            raise ValueError(f"unknown {table} format {name!r}; known: {', '.join(known)}")
    if date_format is not None and date_format not in DATE_FORMATS:
        raise ValueError(f"--date-format must be one of {', '.join(DATE_FORMATS)}, got {date_format!r}")
    spec = FILL_FORMATS[fmt]
    conversions = {}
    def converted(kind, n=1):
        conversions[kind] = conversions.get(kind, 0) + n

    def trimmed(source):
        if source is None:
            return None
        result = []
        for raw in source:
            row = dict(raw)
            for key, value in row.items():
                if isinstance(value, str) and value != value.strip():
                    row[key] = value.strip()
                    converted('whitespace_trim')
            result.append(row)
        return result

    fills, bars, listing, st = (trimmed(source) for source in (fills, bars, listing, st))
    header = _header(fills)
    for name in header:
        if _key(name) != name:
            converted('header_normalization')
    # Preserve explicit event/reform facts in every engine format, including CSV output.
    spec = dict(spec, columns={**{k: (k,) for k in standard_columns()}, **spec["columns"]})
    cols = _resolve_columns(header, spec["columns"], mapping, "fills")
    context_signatures = {column_signature(k): k for k in registry.context_names()}
    for name in header:
        signature = column_signature(name)
        if signature in context_signatures and name not in cols.values() and not any(
                _key(name) in spec['columns'][key] for key in cols if key in spec['columns']):
            raise ValueError(f"fills: context column {name!r} cannot map to {context_signatures[signature]!r}")
    if fills:
        _need(cols, ("date", "code", "price"), "fills", header, fmt)
    sign_col = None
    sign_name = side_from_sign or spec.get("side_from_sign")
    if sign_name:
        sign_col = _resolve_columns(header, {"x": (_key(sign_name),)}, None, "fills").get("x")
        if sign_col is None and fills:
            raise ValueError(f"fills: --side-from-sign {sign_name}: no such column; columns are {', '.join(map(str, header))}")
    elif "side" not in cols and fills:
        _need(cols, ("side",), "fills", header, fmt)
    values = {}
    for side, names in (side_values or spec.get("side_values") or {}).items():
        if side not in ("buy", "sell"):
            raise ValueError(f"--side-values: sides are buy and sell, got {side!r}")
        for n in names:
            values[_key(n)] = side
    dfmt = date_format or spec.get("date_format") or "auto"
    problems: dict = {}
    disagree: dict = {}
    twins = _twins(header, spec["columns"], cols, mapping)

    def read(field: str, cell: str):
        """A cell as the value of ``field``, or None when it cannot be read as one (then it is not compared: a
        ``market`` column holding 主板 is not an exchange, a ``symbol`` holding a name is not a code)."""
        if field in NUMERIC:
            return _num(cell)
        if field in CONTEXT_FIELDS:
            try:
                return parse_context_value(field, cell)
            except ValueError:
                return None
        if field == "st":
            return _bool(cell) or None
        if field == "date":
            return to_iso(cell, dfmt)
        if field == "list_date":
            return to_iso(cell)
        if field == "exchange":
            return EXCHANGES.get(cell.upper().rsplit(".", 1)[-1])
        if field == "code":
            sc = split_code(cell)
            return sc[0] if sc else None
        if field == "side":
            return values.get(_key(cell))
        return cell

    out, wanted = [], set()
    for i, r in enumerate(fills, start=1):
        row = dict.fromkeys(OUT_FIELDS, "")
        row["row_error"] = _cell(r.get("row_error")) if "row_error" in r else ""     # set by read_table
        for field, others in twins.items():
            mine = _cell(r.get(cols[field]))
            x = read(field, mine) if mine else None
            for o in others:
                theirs = _cell(r.get(o))
                y = read(field, theirs) if theirs else None
                if x is not None and y is not None and not _same(x, y):
                    _refuse(row, disagree, f"{field}_columns_disagree",
                            f"columns {cols[field]!r} and {o!r} give {field} two values ({mine!r}, {theirs!r}); "
                            f"say which one it is with --map {field}=COLUMN", i)
        raw_date = _cell(r.get(cols["date"]))
        day = to_iso(r.get(cols["date"]), dfmt)
        row["date"] = day or raw_date          # an unreadable date is passed through: the checker refuses it
        if day is None:
            _bump(problems, "date_not_read", i)
        sc = split_code(r.get(cols["code"]), r.get(cols["exchange"]) if "exchange" in cols else None)
        if sc is None:
            row["code"] = _cell(r.get(cols["code"]))
            _bump(problems, "code_not_read", i)
            alone = split_code(r.get(cols["code"]))
            ex_cell = _cell(r.get(cols["exchange"])) if "exchange" in cols else ""
            if alone is not None and EXCHANGES.get(ex_cell.upper().rsplit(".", 1)[-1]):
                _refuse(row, disagree, "code_and_exchange_disagree",
                        f"code {row['code']!r} and exchange {ex_cell!r} name different exchanges", i)
        else:
            row["code"], row["market"] = sc
            bm = board_for_code(sc[0])
            if bm and bm[1] == sc[1]:
                row["board"] = bm[0]
            elif bm and sc[1] and bm[1] != sc[1]:
                _bump(problems, "code_prefix_and_exchange_disagree", i)
            else:
                _bump(problems, "not_a_recognised_stock_code", i)
        qty_cell = _cell(r.get(cols["quantity"])) if "quantity" in cols else ""
        qty = _num(qty_cell) if qty_cell else None
        if sign_col is not None:
            s = _num(r.get(sign_col))
            row["side"] = "buy" if s is not None and s > 0 else "sell" if s is not None and s < 0 else ""
        else:
            row["side"] = values.get(_key(r.get(cols["side"])), "")
        if not row["side"]:
            row["side"] = _cell(r.get(sign_col if sign_col is not None else cols["side"]))
            _bump(problems, "side_not_read", i)
        row["price"] = _cell(r.get(cols["price"]))
        if _num(row["price"]) is None:
            _bump(problems, "price_not_a_number", i)
        # A cell that is present but cannot be read is passed through as written, like an unreadable date: the
        # checker refuses the row (ROW_INVALID). Dropping it would turn "fee: nan" into "no fee given", which passes.
        fee_cols = (["fee"] if "fee" in cols else
                    [k for k in ("commission", "tax", "transfer_fee") if k in cols] if "commission" in cols and "tax" in cols
                    else [])
        cells = [_cell(r.get(cols[k])) for k in fee_cols]
        t_cell = _cell(r.get(cols["turnover"])) if "turnover" in cols else ""
        if qty_cell and qty is None:
            _bump(problems, "quantity_not_a_number", i)
        if t_cell and _num(t_cell) is not None:
            row["turnover"] = t_cell
            # a turnover that is not price × quantity (in units, lots of 10 or lots of 100) contradicts the row: an
            # understated one would lower the statutory fee the row is held to
            pq = abs(qty) * _num(row["price"]) if qty is not None and _num(row["price"]) is not None else None
            if pq and not any(abs(abs(_num(t_cell)) - pq * k) <= TURNOVER_TOLERANCE * pq * k for k in LOT_SIZES):
                _refuse(row, disagree, "turnover_is_not_price_times_quantity",
                        f"turnover {t_cell!r} is not price × quantity ({row['price']} × {qty_cell}, in units or in "
                        "lots of 10 or 100)", i)
        elif t_cell:
            row["turnover"] = t_cell
            _bump(problems, "turnover_not_a_number", i)
        elif qty is not None and _num(row["price"]) is not None:
            with localcontext() as ctx:
                ctx.prec = max(28, len(qty_cell) + len(row['price']) + 8)
                row["turnover"] = _fmt(abs(Decimal(qty_cell)) * Decimal(row["price"]))
            converted('turnover_product')
        elif qty_cell and qty is None and any(cells):
            # the turnover would have come from this cell: without it the fee check is dropped, so the row is refused
            _refuse(row, disagree, "turnover_cannot_be_formed",
                    f"quantity {qty_cell!r} is not a number, so no turnover can be formed for the fee check", i)
        unread = [x for x in cells if x and _num(x) is None]
        if unread:
            row["fee"] = unread[0]
            _bump(problems, "fee_not_a_number", i)
        elif cells and all(cells):                      # an empty part: no total can be formed, no fee is taken
            if len(cells) == 1:
                row["fee"] = cells[0]
            elif len(cells) > 1:
                with localcontext() as ctx:
                    ctx.prec = max(28, sum(len(x) for x in cells) + 8)
                    row["fee"] = _fmt(sum(Decimal(x) for x in cells))
                converted('fee_sum')
            else:
                raise AssertionError('empty fee cells')
        for k in ("prev_close", "day_high", "day_low"):
            if k in cols:
                row[k] = _cell(r.get(cols[k]))
        if "st" in cols:
            row["st"] = _bool(r.get(cols["st"])) or _cell(r.get(cols["st"]))
            if row["st"] not in ("", "true", "false"):
                _bump(problems, "st_not_read", i)
        if "list_date" in cols:
            row["list_date"] = to_iso(r.get(cols["list_date"])) or _cell(r.get(cols["list_date"]))
            if row["list_date"] and to_iso(row["list_date"]) is None:
                _bump(problems, "list_date_not_read", i)
        # Keep explicit scope/board and event/reform facts; the checker validates their values.
        for k in ("scope", "board", "decimals") + tuple(k for k in registry.context_names() if k not in ("board", "st")):
            if k in cols and _cell(r.get(cols[k])):
                row[k] = _cell(r.get(cols[k]))
                if k in registry.context_names() and registry.context_key(k).type == 'bool':
                    flag = _bool(row[k])
                    if flag:
                        row[k] = flag
        for field, kind in (('date', 'date_respell'), ('list_date', 'date_respell'),
                            ('side', 'side_alias'), ('code', 'code_split')):
            if field in cols and row[field] and row[field] != _cell(r.get(cols[field])):
                converted(kind)
        for field in registry.context_names():
            if registry.context_key(field).type == 'bool' and field in cols:
                if row[field] != _cell(r.get(cols[field])):
                    converted('boolean_alias')
        if sign_col is not None and row['side'] in ('buy', 'sell'):
            converted('side_from_sign')
        if sc is not None:
            if 'board' not in cols and row['board']:
                converted('code_allocation')
            if 'exchange' in cols:
                if row['market'] != _cell(r.get(cols['exchange'])):
                    converted('exchange_alias')
            elif sc[1]:
                converted('exchange_from_code')
        if day and sc:
            wanted.add((sc[0], day))
        out.append(row)
    report = {"format": fmt, "basis": spec["basis"], "notes": list(spec.get("notes", ())), "rows": len(out),
              "columns_used": dict(cols, **({"side_from_sign": sign_col} if sign_col else {})),
              "date_format": dfmt, "cells_not_read": problems, "rows_refused": disagree,
              "columns_not_used": [str(h) for h in header if h not in set(cols.values()) and h != sign_col
                                   and h != "row_error"]}
    if "commission" in cols and "fee" not in cols and "tax" not in cols:
        report["notes"].append(f"column {cols['commission']!r} is a commission, not a total fee: no fee was taken")
    codes = {c for c, _ in wanted}
    if bars is not None:
        report["bars"] = _join_bars(out, bars, bars_format, wanted, disagree, converted)
    if st is not None:
        report["st"] = _join_st(out, st, st_format, wanted, disagree, converted)
    if listing is not None:
        report["listing"] = _join_listing(out, listing, listing_format, codes, disagree, converted)
    report["rows_without_prev_close"] = sum(1 for r in out if not r["prev_close"])
    report["rows_without_st"] = sum(1 for r in out if not r["st"] and not r.get("scope"))
    report["rows_without_list_date"] = sum(1 for r in out if not r["list_date"] and not r.get("scope"))
    report['conversions'] = dict(sorted(conversions.items()))
    report['source_sha256'] = {}
    table = read_records(out, provenance='adapted', header=OUT_FIELDS)
    refused_rows = [i for i, row in enumerate(table.to_records(), start=1) if row['row_error']]
    if refused_rows:
        disagree['row_error'] = {'rows': len(refused_rows), 'first_rows': refused_rows[:10],
                                 'row_numbers': refused_rows}
    return replace(table, adapter_report_json=json.dumps(report, ensure_ascii=False),
                   export_rows_json=json.dumps(out, ensure_ascii=False)), report


def _table_same(field: str, a: str, b: str) -> bool:
    """Does a fill's own cell say what the joined table says? Numbers as numbers, dates as dates, flags as flags;
    a cell that cannot be read that way is compared as text."""
    if field in NUMERIC:
        x, y = _num(a), _num(b)
    elif field == "list_date":
        x, y = to_iso(a), to_iso(b)
    elif field == "st":
        x, y = _bool(a) or None, _bool(b) or None
    else:
        x = y = None
    return _same(x, y) if x is not None and y is not None else a == b


def _table(rows, spec: dict, need: tuple, what: str, fmt: str, converted):
    """Resolve the union of columns over the entire joined table, consuming it once."""
    rows = list(rows)
    if not rows:
        return iter(()), {}, []
    header = _header(rows)
    cols = _resolve_columns(header, spec["columns"], None, what)
    _need(cols, need, what, header, fmt)
    for name in header:
        if _key(name) != name:
            converted('header_normalization')
    unused = [str(k) for k in header if k not in cols.values()]
    return iter(rows), cols, unused



def _count_join_conversions(row, cols, code, day, date_key, converted):
    if day is not None and day != _cell(row.get(cols[date_key])):
        converted('date_respell')
    if code is not None:
        if code[0] != _cell(row.get(cols['code'])):
            converted('code_split')
        if code[1]:
            converted('exchange_from_code')
    if 'st' in cols:
        flag = _bool(row.get(cols['st']))
        if flag and flag != _cell(row.get(cols['st'])):
            converted('boolean_alias')


def _join_bars(out: list, bars, fmt: str, wanted: set, disagree: dict, converted) -> dict:
    spec = BAR_FORMATS[fmt]
    it, cols, unused = _table(bars, spec, ("code", "date"), "bars", fmt, converted)
    dfmt = spec.get("date_format", "auto")
    found: dict = {}
    n = 0
    for b in it:
        n += 1
        sc = split_code(b.get(cols["code"]))
        day = to_iso(b.get(cols["date"]), dfmt)
        _count_join_conversions(b, cols, sc, day, 'date', converted)
        if sc is None or day is None or (sc[0], day) not in wanted:
            continue
        if "adjustflag" in cols and _cell(b.get(cols["adjustflag"])) not in ("", "3"):
            raise ValueError(f"bars (format {fmt}): row {n} has adjustflag {_cell(b.get(cols['adjustflag']))!r} — the "
                             "table is price-adjusted; fetch it unadjusted (adjustflag='3')")
        # one bar per security and day; the same six digits on two exchanges (000001.SH the index, 000001.SZ the
        # stock) are two securities
        mine = found.setdefault((sc[0], day), {})
        if sc[1] in mine:
            raise ValueError(f"bars (format {fmt}): two rows for {sc[0]} {sc[1]} on {day} (row {n}); one bar per "
                             "security and day")
        mine[sc[1]] = {k: _cell(b.get(cols[k])) for k in ("prev_close", "day_high", "day_low") if k in cols}
        if "st" in cols:      # an ST cell that cannot be read is passed through: the checker refuses the row
            mine[sc[1]]["st"] = _bool(b.get(cols["st"])) or _cell(b.get(cols["st"]))
    matched = 0
    for i, r in enumerate(out, start=1):
        cands = found.get((r["code"], r["date"])) or {}
        hit = (cands.get(r["market"]) if r["market"] in cands else cands.get("") if "" in cands
               else next(iter(cands.values())) if not r["market"] and len(cands) == 1 else None)
        if hit is None:
            continue
        matched += 1
        for k, v in hit.items():
            if v != "" and not r[k]:
                r[k] = v
                converted('join_value')
            elif v != "" and not _table_same(k, r[k], v):      # the fills and the bars say different things: refuse
                _refuse(r, disagree, f"{k}_differs_from_bars", f"{k} is {r[k]!r} in the fills and {v!r} in the bars", i)
    return {"format": fmt, "basis": spec["basis"], "columns_used": cols, "columns_not_used": unused, "rows_read": n,
            "fills_with_a_bar": matched, "fills_without_a_bar": len(out) - matched,
            "fields_joined": sorted({k for c in found.values() for h in c.values() for k, v in h.items() if v != ""})}


def _join_st(out: list, st, fmt: str, wanted: set, disagree: dict, converted) -> dict:
    spec = ST_FORMATS[fmt]
    it, cols, unused = _table(st, spec, ("code", "date"), "ST table", fmt, converted)
    days_covered, flagged = set(), {}
    n = 0
    for s in it:
        n += 1
        sc = split_code(s.get(cols["code"]))
        day = to_iso(s.get(cols["date"]))
        _count_join_conversions(s, cols, sc, day, 'date', converted)
        if sc is None or day is None:
            if not _cell(s.get(cols["code"])) and not _cell(s.get(cols["date"])):
                continue                                   # an empty line
            # "not ST" is concluded from a security's ABSENCE on a day the table covers: a row that cannot be read
            # could be the very row that lists it
            raise ValueError(f"ST table (format {fmt}): row {n} cannot be read (code "
                             f"{_cell(s.get(cols['code']))!r}, date {_cell(s.get(cols['date']))!r})")
        days_covered.add(day)
        flag = (_bool(s.get(cols["st"])) or _cell(s.get(cols["st"]))) if "st" in cols else "true"
        if flag not in ("true", "false"):
            raise ValueError(f"ST table (format {fmt}): row {n} has an ST value that cannot be read ({flag!r})")
        if flagged.setdefault((sc[0], day), flag) != flag:
            raise ValueError(f"ST table (format {fmt}): {sc[0]} on {day} is listed as ST and as not ST (row {n})")
    yes = no = unknown = 0
    for i, r in enumerate(out, start=1):
        if r["st"]:
            v = flagged.get((r["code"], r["date"])) or ("false" if r["date"] in days_covered and
                                                        (r["code"], r["date"]) not in flagged else "")
            if v and r["st"] in ("true", "false") and v != r["st"]:
                _refuse(r, disagree, "st_differs_from_st_table",
                        f"st is {r['st']!r} in the fills (or bars) and {v!r} in the ST table", i)
            continue
        v = flagged.get((r["code"], r["date"]))
        if v:
            r["st"] = v
            converted("join_value")
        elif r["date"] in days_covered and v is None:
            converted("st_absence")
            r["st"] = "false"          # the table covers this day and does not list the security
        yes += r["st"] == "true"; no += r["st"] == "false"; unknown += r["st"] == ""
    return {"format": fmt, "basis": spec["basis"], "columns_used": cols, "columns_not_used": unused, "rows_read": n, "days_covered": len(days_covered),
            "fills_st": yes, "fills_not_st": no, "fills_st_unknown": unknown,
            "rule": "not ST only on a day the table has rows for; a day it does not cover stays unknown"}


def _join_listing(out: list, listing, fmt: str, codes: set, disagree: dict, converted) -> dict:
    spec = LISTING_FORMATS[fmt]
    it, cols, unused = _table(listing, spec, ("code", "list_date"), "listing table", fmt, converted)
    dates: dict = {}
    n = 0
    for s in it:
        n += 1
        sc = split_code(s.get(cols["code"]))
        day = to_iso(s.get(cols["list_date"]))
        _count_join_conversions(s, cols, sc, day, 'list_date', converted)
        if sc is not None and day is not None and sc[0] in codes:
            if dates.setdefault(sc[0], day) != day:
                raise ValueError(f"listing table (format {fmt}): two listing dates for {sc[0]} ({dates[sc[0]]} and "
                                 f"{day}, row {n}); one row per security")
    hit = 0
    for i, r in enumerate(out, start=1):
        if not r["list_date"] and r["code"] in dates:
            r["list_date"] = dates[r["code"]]
            converted("join_value")
        elif r["code"] in dates and not _table_same("list_date", r["list_date"], dates[r["code"]]):
            _refuse(r, disagree, "list_date_differs_from_listing_table",
                    f"list_date is {r['list_date']!r} in the fills and {dates[r['code']]!r} in the listing table", i)
        hit += bool(r["list_date"])
    return {"format": fmt, "basis": spec["basis"], "columns_used": cols, "columns_not_used": unused, "rows_read": n,
            "fills_with_a_list_date": hit, "fills_without_a_list_date": len(out) - hit}


# --- files and the command line ---------------------------------------------------------------------------------------
def read_table(path: str, *, source_hashes=None) -> list:
    """Rows of a CSV / TSV file as dicts. UTF-8 (with or without BOM), else GB18030; the delimiter is sniffed."""
    with open(path, "rb") as fh:
        raw = fh.read()
    if source_hashes is not None:
        source_hashes[str(path)] = hashlib.sha256(raw).hexdigest()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("gb18030")
    head = text.split("\n", 1)[0]
    delim = "\t" if head.count("\t") > head.count(",") else ","
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delim))
    if not rows:
        return []
    names = rows[0]
    out = []
    for cells in rows[1:]:
        if not cells:
            continue
        d, clash = {}, []
        for k, name in enumerate(names):
            v = cells[k] if k < len(cells) else None
            if name in d and v is not None and d[name] is not None and v.strip() and d[name].strip() and \
                    v.strip() != d[name].strip():
                clash.append(name)
            d[name] = v if (name not in d or (v is not None and v.strip())) else d[name]
        if len(cells) > len(names):
            d[None] = cells[len(names):]
        if clash:     # the same column name twice with two values in this row: not one statement
            d["row_error"] = "; ".join(f"the file has two columns named {n!r} and their cells differ" for n in clash)
        reasons = []
        if len(cells) > len(names):
            reasons.append('overflow_cell')
        if len(cells) < len(names):
            reasons.append('short_row')
        if any(not name.strip() and cell != '' for name, cell in zip(names, cells)):
            reasons.append('unnamed_column')
        if reasons:
            from .read import export_row_error
            d['row_error'] = export_row_error(d.get('row_error'), reasons)
        out.append(d)
    return out


def dict_rows(reader, path: str) -> list:
    """The rows of a ``csv.DictReader``, after refusing a header that names a column twice: a dict keeps only the
    last of two cells, so ``fee,turnover,fee`` would silently drop the first fee. Used for the checker's own row
    format (``marina-check FILLS.csv``); an engine's export may repeat a name (RQAlpha writes ``datetime`` twice,
    as index and as column) and is read with ``read_table``, where the last column of a repeated name is the one read."""
    names = [n.strip() for n in (reader.fieldnames or []) if n is not None]
    twice = sorted({n for n in names if n and names.count(n) > 1})
    if twice:
        raise ValueError(f"{path}: the header names a column more than once ({', '.join(twice)}); "
                         "keep one column per name")
    return list(reader)


def formats_help() -> str:
    lines = []
    for title, table in (("fill formats (--format)", FILL_FORMATS), ("bar formats (--bars-format)", BAR_FORMATS),
                         ("listing formats (--listing-format)", LISTING_FORMATS), ("ST formats (--st-format)", ST_FORMATS)):
        lines.append(title)
        for name, spec in table.items():
            lines.append(f"  {name:<11}{spec['title']}")
            lines.append("             reads: " + "; ".join(f"{f} ← {' | '.join(n)}" for f, n in spec["columns"].items()))
            if spec.get("side_values"):
                lines.append("             side:  " + "; ".join(f"{s} ← {' | '.join(v)}" for s, v in spec["side_values"].items()))
            if spec.get("side_from_sign"):
                lines.append(f"             side:  sign of {spec['side_from_sign']} (positive = buy)")
            lines.append(f"             rests on: {spec['basis']}")
            for n in spec.get("notes", ()):
                lines.append(f"             note: {n}")
        lines.append("")
    lines.append("no format (use generic with --map, and send a real header): JoinQuant, RiceQuant platform, PTrade, QMT "
                 "— their exports could not be read from a primary source. Qlib: it writes no fill log and its prices "
                 "are adjusted. Zipline: no mainland securities.")
    return "\n".join(lines)


OPTIONS = ("--format", "--bars", "--bars-format", "--listing", "--listing-format", "--st", "--st-format", "--map",
           "--side-values", "--side-from-sign", "--date-format")
USAGE = ("usage: marina-rules adapt FILLS.csv [--format NAME] [--bars FILE [--bars-format NAME]]\n"
         "                          [--listing FILE [--listing-format NAME]] [--st FILE [--st-format NAME]]\n"
         "                          [--map FIELD=COLUMN …] [--side-values buy=A|B,sell=C] [--side-from-sign COLUMN]\n"
         "                          [--date-format auto|iso|yyyymmdd] [-o OUT.csv] [--report REPORT.json]\n"
         "       marina-rules adapt --list-formats")


def split_options(argv: list) -> tuple:
    """(adapter options as a dict, the remaining arguments). Raises ValueError on a malformed adapter option."""
    opts: dict = {"map": {}}
    rest = []
    seen = set()
    it = iter(argv)
    for a in it:
        name, eq, v = a.partition("=")
        if name not in OPTIONS:
            rest.append(a)
            continue
        if name != "--map" and name in seen:
            raise ValueError(f"option given more than once: {name}")
        seen.add(name)
        if not eq:
            v = next(it, None)
        if v is None or v == "" or v.startswith("--"):
            raise ValueError(f"{name} needs a value")
        if name == "--map":
            field, eq2, col = v.partition("=")
            if not eq2 or not field or not col:
                raise ValueError(f"--map needs FIELD=COLUMN, got {v!r}")
            if field not in set(FILL_FORMATS["generic"]["columns"]) | set(standard_columns()):
                raise ValueError(f"--map: unknown field {field!r}; fields are {', '.join(FILL_FORMATS['generic']['columns'])}")
            assigned = [part.partition("=")[0] for part in v.split(",") if "=" in part]
            if field in opts["map"] or len(assigned) != len(set(assigned)):
                raise ValueError("--map: duplicate field; use one FIELD=COLUMN per option")
            opts["map"][field] = col
        elif name == "--side-values":
            sv: dict = {}
            for part in v.split(","):
                side, eq2, names = part.partition("=")
                if not eq2 or side not in ("buy", "sell") or not names:
                    raise ValueError(f"--side-values needs buy=A|B,sell=C, got {v!r}")
                if side in sv:
                    raise ValueError(f"--side-values: duplicate field {side!r}")
                sv[side] = tuple(names.split("|"))
            opts["side_values"] = sv
        else:
            opts[name[2:].replace("-", "_")] = v
    return opts, rest


def adapt_files(fills_path: str, opts: dict) -> tuple:
    """``adapt_rows`` on files, with the options ``split_options`` returns."""
    kw = {"mapping": opts.get("map") or None, "side_values": opts.get("side_values"),
          "side_from_sign": opts.get("side_from_sign"), "date_format": opts.get("date_format"),
          "bars_format": opts.get("bars_format", "generic"), "listing_format": opts.get("listing_format", "generic"),
          "st_format": opts.get("st_format", "generic")}
    sources = {}
    for k in ("bars", "listing", "st"):
        if opts.get(k):
            kw[k] = read_table(opts[k], source_hashes=sources)
    table, report = adapt_rows(read_table(fills_path, source_hashes=sources), opts.get("format", "generic"), **kw)
    report['source_sha256'] = sources
    return replace(table, adapter_report_json=json.dumps(report, ensure_ascii=False)), report


from .cli import argument_parser, cli_errors, cli_value, CLIInputError


@cli_errors
def main(argv: list | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv in (["-h"], ["--help"]):
        print(USAGE + "\n\n" + __doc__)
        return 0
    opts, rest = cli_value(split_options, argv)
    parser = argument_parser("marina-rules adapt")
    parser.description = USAGE
    parser.add_argument("path", nargs="?")
    parser.add_argument("--list-formats", action="store_true")
    parser.add_argument("-o", "--output")
    parser.add_argument("--report")
    ns = parser.parse_args(rest)
    if ns.list_formats:
        if ns.path is not None or opts != {"map": {}}:
            raise CLIInputError("--list-formats takes no file or adapter options")
        print(formats_help())
        return 0
    if ns.path is None:
        raise CLIInputError("give exactly one fills file")
    out_path, report_path, paths = ns.output, ns.report, [ns.path]
    try:
        rows, report = adapt_files(paths[0], opts)
    except (ValueError, OSError) as e:
        print(f"marina-rules adapt: {e}\n{USAGE}", file=sys.stderr)
        return 2
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=OUT_FIELDS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows.to_records())
    if out_path:
        with open(out_path, "w", encoding="utf-8", newline="") as fh:
            fh.write(buf.getvalue())
    else:
        sys.stdout.write(buf.getvalue())
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if report_path:
        with open(report_path, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    else:
        print(text, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
