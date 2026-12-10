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
  * --encoding utf-8|gb18030 and --delimiter comma|tab apply to all input files, without guessing.
    --ignore COLUMN is repeatable: excluded unselected columns are outside the stamp and listed in columns_ignored.
  * No fill row is dropped. A cell that cannot be read is passed through as written and the checker reports the row as
    ROW_INVALID; the report counts every such cell by reason (``cells_not_read``), so row numbers still match the
    source file.
  * Nothing is settled by picking one of two values. When two columns of the fills can be read as the same field
    and differ — any two of a format's names for it (``st`` and ``is_st``, ``date`` and ``trade_date``, ``price`` and
    ``trade_price``, ``symbol`` and ``vt_symbol``) — when the fills and a joined table differ, when a code's suffix and the exchange column name different
    exchanges, when the turnover is not price × quantity, or when it would have to come from a quantity that cannot
    be read, the reason is written into the output column ``row_error``; the checker reports such a row as
    ROW_INVALID, and the report counts them under ``rows_refused``. ``--map field=COLUMN`` says which column a
    field is; leftover canonical columns can still refuse the file. Use --ignore COLUMN for an unselected alternative. The same value in another spelling (``0`` / ``false``, ``SSE`` /
    ``XSHG``) is not a difference. An unread alternative cell refuses the row. ``columns_not_used`` in the report lists the columns of the fills the
    adapter did not read. Duplicate normalized headers (prev_close / PREV_CLOSE) are file errors,
    except the rqalpha format's declared pair of identical datetime cells.
  * A joined table must itself say one thing: an ST table with a row that cannot be read or with two answers for
    one security and day, a listing table with two dates for one security and two bars for one security and day
    stop the run (ValueError; exit code 2), and so does any joined row whose code cannot be read as a security.
    Empty join rows, rows whose code is empty, and rows naming a security the stock tables do not cover (a ticker
    with an affix that is not a mainland stock exchange: 00700.HK, IF2406.CCFX; never one that could be a damaged
    mainland code, such as 6000000.HK, 600000A.X or SH600000.X) are counted and skipped (rows_skipped). A bars or listing row with a readable code but an unreadable day leaves that code
    unsettled (codes_unsettled): the table supplies it nothing, but its readable rows are still compared.
  * A date is a day, optionally followed by a time of day in exchange time (``2024-03-01 09:31:00``,
    ``20240301 093100``; ``+08:00`` is the one UTC offset accepted). Anything else after the day leaves the cell
    unread.
  * ``prev_close`` comes only from a column that the vendor documents as the previous close used for the day's
    price limit. It is never computed from other columns. Bars must be UNADJUSTED; a baostock table that says it is
    adjusted (``adjustflag`` other than 3) is refused.
  * ST: a baostock ``isST`` cell, or a matching row in an ``--st`` table. A security absent from that table stays
    unknown, even on a day with other rows. Unknown ST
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
from collections.abc import Mapping
import io
import json
import re
import sys
import hashlib
from decimal import Decimal, localcontext
from dataclasses import replace

from .equity import board_for_code, parse_context_value
from . import registry
from .read import (standard_columns, column_signature, read_records, InputUnreadable, UNICODE_WHITE_SPACE,
                   unnamed_cell, dictreader_structure)

ST_UNKNOWN_HINT = ("If your ST status came from a membership list, it contains positive cases only; absence does not mean not ST. "
                   "Provide daily true/false status rows, or check with --assume-not-st "
                   "(relaxed checking, no stamp).")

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
_SUFFIXED = re.compile(r"^([0-9]{6})\.([A-Z]+)$")          # 000001.SZ  000001.XSHE  000001.SZSE
_PREFIXED = re.compile(r"^([A-Z]+)\.?([0-9]{6})$")         # sz.000001  SHSE.600000  SZ000001
_BARE = re.compile(r"^[0-9]{6}$")


def _exchange_token(value, prefixes=()):
    token = _upper(_cell(value))
    if token.startswith('EXCHANGE.') and token[9:] in prefixes:
        return token[9:]
    return token


def split_code(text, exchange=None, *, exchange_prefixes=()) -> tuple | None:
    """(six-digit code, market) from one of the usual spellings, or None when it is not one of them.

    ``000001.SZ`` / ``000001.XSHE`` / ``000001.SZSE`` / ``sz.000001`` / ``SHSE.600000`` / ``SZ000001`` / ``000001``.
    ``exchange`` is a separate exchange cell (``SSE``); ``Exchange.SZSE`` needs an explicit format declaration. A bare code without an exchange takes its
    market only from an explicit exchange token; otherwise its market is empty. An exchange
    token that is not a mainland stock exchange gives None."""
    t = _upper(_cell(text))
    ex = _exchange_token(exchange, exchange_prefixes)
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
    return digits, ""


# --- dates ----------------------------------------------------------------------------------------------------------
# After the day only a time of day may follow (exchange time; +08:00 is the one offset accepted), as in the checker:
# "2024-03-01 XYZ" or "2024-03-01 or 2024-03-04" is not a date.
_TAIL = r"(?:[T ](?:[0-9]{1,2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]+)?)?|[0-9]{6})(?:\+08(?::?00)?)?)?"       # 09:31:00 or 093100
_ISO = re.compile(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})" + _TAIL + "$")
_YMD8 = re.compile(r"^([0-9]{4})([0-9]{2})([0-9]{2})" + _TAIL + "$")
_YEAR_FIRST = re.compile(r"^([0-9]{4})[/.-]([0-9]{1,2})[/.-]([0-9]{1,2})" + _TAIL + "$")
DATE_FORMATS = ("auto", "iso", "yyyymmdd")


def to_iso(value, fmt: str = "auto", *, complete=False) -> str | None:
    """``YYYY-MM-DD`` from a date cell, or None. ``iso``: an ISO date or timestamp. ``yyyymmdd``: eight digits.
    ``auto``: either of those, or a year-first date with ``/`` ``.`` ``-`` (2020/1/2). A date object is accepted in
    every mode. With ``complete=True``, preserve a supplied clock in canonical UTC+8 form.
    Day-first and month-first spellings are never read: 03/04/2020 has no single meaning."""
    if isinstance(value, _dt.datetime):
        if value.utcoffset() is not None:
            value = value.astimezone(_dt.timezone(_dt.timedelta(hours=8)))
        if complete:
            zone = _dt.timezone(_dt.timedelta(hours=8))
            return value.replace(tzinfo=zone).isoformat(timespec='microseconds')
        value = value.date().isoformat()
    elif isinstance(value, _dt.date):
        value = value.isoformat()
    t = _cell(value)
    for name, rx in (("iso", _ISO), ("yyyymmdd", _YMD8), ("auto", _YEAR_FIRST)):
        if fmt not in ("auto", name):
            continue
        m = rx.match(t)
        if m:
            try:
                day = _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
                tail = t[m.end(3):]
                if tail:
                    clock = re.fullmatch(r'[T ]([0-9]{1,2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]{1,6}))?)?(?:\+08(?::?00)?)?', tail)
                    compact = re.fullmatch(r'[T ]([0-9]{2})([0-9]{2})([0-9]{2})(?:\+08(?::?00)?)?', tail)
                    if clock:
                        hh, mm, ss, fraction = clock.groups()
                    elif compact:
                        hh, mm, ss = compact.groups()
                        fraction = None
                    else:
                        return None
                    moment = _dt.datetime(int(m[1]), int(m[2]), int(m[3]), int(hh), int(mm),
                                          int(ss or 0), int((fraction or '').ljust(6, '0')),
                                          tzinfo=_dt.timezone(_dt.timedelta(hours=8)))
                    return moment.isoformat(timespec='microseconds') if complete else day
                return day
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
        "columns": {"date": ("datetime", "trading_datetime"), "code": ("order_book_id",), "side": ("side",), "price": ("last_price",),
                    "quantity": ("last_quantity",), "fee": ("transaction_cost",)},
        "side_values": {"buy": ("buy",), "sell": ("sell",)},
        "duplicate_columns": {"datetime": 2},
        "basis": "from the RQAlpha source, not from a generated file: master, "
                 "rqalpha/mod/rqalpha_mod_sys_analyser/mod.py tear_down retains datetime when setting "
                 "pd.DatetimeIndex(trades['datetime']); report/report.py to_csv uses index=True and utf-8-sig",
        "notes": ("transaction_cost is the engine's own commission + tax, so FEE_BELOW_STATUTORY tests the engine's "
                  "fee model", "last_price is the engine's matching price; it must be on the same unadjusted basis "
                  "as the bars joined to it"),
    },
    "vnpy": {
        "title": "vn.py TradeData rows (symbol, exchange, direction, price, volume, datetime), e.g. from get_all_trades()",
        "columns": {"date": ("datetime",), "code": ("symbol", "vt_symbol"), "exchange": ("exchange",),
                    "side": ("direction",), "price": ("price",), "quantity": ("volume",)},
        "side_values": {"buy": ("long", "多", "direction.long"), "sell": ("short", "空", "direction.short")},
        "exchange_prefixes": ("SSE", "SZSE", "BSE"),
        "basis": "vnpy 4.5.0, vnpy/trader/object.py (TradeData) and vnpy/trader/constant.py (Direction, Exchange)",
        "notes": ("Exchange.SSE / Exchange.SZSE / Exchange.BSE enum strings are read case-insensitively",
                  "TradeData carries no fee: FEE_BELOW_STATUTORY cannot be checked",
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
    "generic": {"title": "one row per (code, date) on which the security was ST; an optional st column gives the value; absence is unknown",
                "columns": {"code": ("code", "ts_code", "symbol", "order_book_id", "证券代码", "股票代码"),
                            "date": ("date", "trade_date", "日期", "交易日期"), "st": ("st", "st_status", "is_st", "isst")},
                "basis": "column-name conventions only"},
    "tushare": {"title": "Tushare Pro stock_st: ts_code, trade_date (every row is an ST security on that day; absence is unknown)",
                "columns": {"code": ("ts_code",), "date": ("trade_date",)},
                "basis": "tushare.pro documentation of stock_st, read 2026-11-14"},
}

def column_readings():
    """Keep every declared meaning, including intermediate fields such as quantity."""
    readings = {}
    for option, formats in (('--format', FILL_FORMATS), ('--bars-format', BAR_FORMATS),
                            ('--listing-format', LISTING_FORMATS), ('--st-format', ST_FORMATS)):
        for fmt, spec in formats.items():
            for field, names in spec['columns'].items():
                target = 'market' if field == 'exchange' else field
                for name in names:
                    readings.setdefault(name, set()).add((option + ' ' + fmt, target))
    return {name: tuple(sorted(values)) for name, values in readings.items()}


def column_aliases():
    """Noncanonical aliases of standard fields, retaining every target."""
    standard = set(standard_columns())
    return {name: tuple(sorted({target for _, target in meanings}))
            for name, meanings in column_readings().items()
            if name.strip(UNICODE_WHITE_SPACE).lower() not in standard and any(target in standard for _, target in meanings)}


def column_name_hint(name):
    signature = column_signature(name)
    matches = [(alias, option, target) for alias, values in column_readings().items()
               if column_signature(alias) == signature for option, target in values]
    parts = sorted({(f"{option} reads it as {target!r}" if _key(alias) == _key(name)
                     else f"resembles {alias!r}, which {option} reads as {target!r}; rename to {alias!r}")
                    for alias, option, target in matches})
    canonical = [k for k in standard_columns() if column_signature(k) == signature]
    if canonical:
        parts.append('canonical spelling: ' + ', '.join(repr(k) for k in canonical))
    if signature == column_signature('time'):
        parts.append('a separate clock can be combined with the day in date (YYYY-MM-DDTHH:MM[:SS])')
    return (f"column {name!r}: " + '; '.join(parts) +
            '; use a canonical column only if that is its meaning, select the matching adapt / --format, '
            'or rename it to a name Marina does not use')


# exactly the spellings the adapters converted before 1.2.0 (a float column exported by pandas writes 1.0 / 0.0)
BOOLEAN_ALIASES = {"1": "true", "1.0": "true", "t": "true", "true": "true", "y": "true", "yes": "true",
                   "0": "false", "0.0": "false", "f": "false", "false": "false", "n": "false", "no": "false"}


# --- helpers --------------------------------------------------------------------------------------------------------
def _key(name) -> str:
    return _cell(name).lstrip("﻿").lower()


def _column_key(name):
    """Use the direct reader's column identity for matching and ambiguity checks."""
    return column_signature(name)


def _cell(v) -> str:
    if type(v) is int and abs(v) >= 10**64:
        return str(Decimal(v))
    if v is None:
        return ""
    raw = str(v)
    normalized = raw.strip(UNICODE_WHITE_SPACE)
    return normalized if normalized or not raw else raw


# The one number grammar the adapter reads: ASCII digits, an optional sign, fraction and exponent. float() and
# Decimal() alone would also take underscores (1_000) and other scripts' digits (full-width U+FF11 ...), which no
# format declares.
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_TO_UPPER = str.maketrans('abcdefghijklmnopqrstuvwxyz', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ')
_TO_LOWER = str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')


def _upper(text: str) -> str:
    """ASCII upper case only: str.upper() turns U+017F U+0068 (long s, h) into 'SH' and U+00DF into 'SS', which
    no format declares."""
    return text.translate(_TO_UPPER)


def _fold(v) -> str:
    """A cell value for matching a declared spelling: declared trim, then ASCII case folding only."""
    return _cell(v).translate(_TO_LOWER)


def _num(v):
    t = _cell(v)
    if not _NUMBER.fullmatch(t):
        return None
    try:
        x = float(t)
    except ValueError:
        return None
    return x if x == x and abs(x) != float("inf") else None


def _fmt(x: float) -> str:
    text = format(x, 'f')
    if '.' in text:
        return text.rstrip('0').rstrip('.')
    return text


def _bool(v) -> str:
    t = _fold(v)
    return BOOLEAN_ALIASES.get(t, "")


def _same(a, b) -> bool:
    """Two readings of one field (numbers within rounding noise, anything else equal)."""
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))
    return a == b


def _twins(header: list, spec: dict, cols: dict, mapping: dict | None) -> dict:
    """field → the header's other columns that carry the same field: another of the format's names for it (``st``
    and ``is_st``, ``date`` and ``trade_date``, ``price`` and ``trade_price``) or the chosen name in another case or
    with other white space. Duplicate normalized names are file-level errors. The adapter reads the first; a row where another
    one says something else is refused, not settled. A field the caller named with ``--map`` has no twins: the
    caller has said which column it is. Exchange/market always compare their other sources."""
    out = {}
    for field, col in cols.items():
        if field in (mapping or {}) and field != "exchange":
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
    from .read import _header as validate_header
    validate_header(header)
    by_key = {}
    for h in header:
        by_key.setdefault(_column_key(h), h)
    out = {}
    for field, col in (mapping or {}).items():
        if _column_key(col) not in by_key:
            raise ValueError(f"{what}: --map {field}={col}: no column {col!r}; columns are {', '.join(map(str, header))}")
        out[field] = by_key[_column_key(col)]
    for field, names in spec.items():
        if field not in out:
            for n in names:
                candidate = by_key.get(_column_key(n))
                # A signature match is not permission to invent a format spelling.
                # Unread near-misses are refused below; --map explicitly selects one.
                if candidate is not None and _key(candidate) == _key(n):
                    out[field] = candidate
                    break
    return out


def _validate_unused(header, spec, used, what):
    known = {n for names in spec.values() for n in names}
    if what == 'fills':
        known.update(standard_columns())
    else:
        known.update(spec)
        known.add('row_error')
    for name in header:
        matches = sorted(n for n in known if _column_key(n) == _column_key(name))
        if name not in used and matches:
            if _column_key(name) == _column_key('row_error'):
                if what == 'fills':
                    raise InputUnreadable(f"COLUMN_NAME_AMBIGUOUS: {what}: column {name!r} resembles 'row_error'; "
                                          "a source diagnostic column must be spelled row_error")
                raise InputUnreadable(f"COLUMN_NAME_AMBIGUOUS: {what}: column {name!r} resembles 'row_error'; "
                                      "joined tables do not take a row_error column; rename or remove it")
            remedy = ("use a declared spelling, --map, or --ignore COLUMN" if what == 'fills'
                      else "use a declared spelling or rename the unrelated column")
            raise InputUnreadable(f"COLUMN_NAME_AMBIGUOUS: {what} column {name!r} resembles "
                                  f"{', '.join(repr(n) for n in matches)} but is not read by the selected format; {remedy}")


class _ConsumedRow(dict):
    """Record semantic reads; resolution alone never counts as consumption."""
    def __init__(self, row):
        super().__init__(row)
        self.consumed = set()

    def get(self, key, default=None):
        if key in self:
            self.consumed.add(key)
        return super().get(key, default)

    def require_consumed(self, resolved):
        missing = set(resolved) - self.consumed
        if missing:
            raise AssertionError(f"resolved columns were not consumed: {sorted(missing)}")


def _fill_columns(spec):
    columns = {k: (k,) for k in standard_columns() if k != 'market'}
    columns.update(spec['columns'])
    columns['exchange'] = tuple(dict.fromkeys(columns.get('exchange', ()) + ('market', 'exchange')))
    # Canonical columns remain readings in every format, even alongside an engine alias.
    for field in standard_columns():
        if field != 'market':
            columns[field] = tuple(dict.fromkeys(columns.get(field, ()) + (field,)))
    return columns


def _need(cols: dict, fields: tuple, what: str, header: list, fmt: str, spec: dict) -> None:
    missing = [f for f in fields if f not in cols]
    if missing:
        # Point at the delimiter only when the header was evidently not split: one column holding a separator, or
        # not one column name the format knows. Otherwise the file was split and a named column is missing.
        known = {_key(n) for names in spec.values() for n in names}
        one_unsplit = len(header) == 1 and any(c in str(header[0]) for c in ',\t;')
        if one_unsplit:
            raise ValueError(f"{what} (format {fmt}): no column found for {', '.join(missing)}; the header is one "
                             f"column containing a separator ({header[0]!r}): check the file delimiter and "
                             "--delimiter comma|tab")
        if not any(_key(h) in known for h in header):
            raise ValueError(f"{what} (format {fmt}): no column found for {', '.join(missing)}; no header cell is a "
                             f"column name this format reads ({', '.join(map(repr, header))}): check the file "
                             "delimiter and --delimiter comma|tab, or pick another format")
        remedy = f"name it with --map {missing[0]}=COLUMN, or pick another format" if what == "fills" else "use a declared spelling or pick another format"
        raise ValueError(f"{what} (format {fmt}): no column found for {', '.join(missing)}; columns are "
                         f"{', '.join(map(str, header))} — {remedy}")


def _header(rows: list) -> list:
    seen: dict = {}
    for r in rows:
        for k in r:
            if k is not None:
                seen.setdefault(k, None)
    return list(seen)


class _RowCounts(dict):
    def __init__(self):
        super().__init__()
        self.seen = {}


def _bump(counter: dict, reason: str, row: int) -> None:
    if isinstance(counter, _RowCounts):
        seen = counter.seen.setdefault(reason, set())
        if row in seen:
            return
        seen.add(row)
    c = counter.setdefault(reason, {"rows": 0, "first_rows": []})
    c["rows"] += 1
    if len(c["first_rows"]) < 10:
        c["first_rows"].append(row)


# --- the adapter -----------------------------------------------------------------------------------------------------
def _ignore_names(ignore) -> tuple:
    """--ignore as a tuple of column names: one string is one column name, a list or tuple is its column names,
    None is none. Anything else (a number, bytes, a dict, a set) is not a column list and is refused."""
    if ignore is None:
        return ()
    if isinstance(ignore, str):
        return (ignore,)
    if not isinstance(ignore, (list, tuple)):
        raise ValueError(f"--ignore: expected a column name or a list of column names, got "
                         f"{type(ignore).__name__} {ignore!r}")
    return tuple(ignore)


def _validate_options(mapping=None, ignore=()) -> tuple:
    """Check --map / --ignore (and their Python equivalents) before any file is read; return the ignore tuple.

    row_error is the program's own diagnostic column: it can be neither the field nor the column of a --map, nor an
    --ignore, under any spelling with the same column signature."""
    fields = (set(FILL_FORMATS['generic']['columns']) | set(standard_columns())) - {'row_error'}
    if mapping is not None and not isinstance(mapping, dict):
        raise ValueError(f"--map: expected a dict of field to column name, got {type(mapping).__name__}")
    for field, column in (mapping or {}).items():
        if not isinstance(field, str) or _column_key(field) != _column_key('row_error'):
            if field not in fields:
                raise ValueError(f"--map: unknown field {field!r}; fields are {', '.join(FILL_FORMATS['generic']['columns'])}")
        else:
            raise ValueError('--map: row_error is written by the program, not specified by the user')
        if not isinstance(column, str) or not column:
            raise ValueError(f"--map {field}: the column must be a non-empty column name, got {column!r}")
        if _column_key(column) == _column_key('row_error'):
            raise ValueError(f"--map {field}={column}: row_error is written by the program, not specified by the user; "
                             "it cannot be read as another field")
    ignore = _ignore_names(ignore)
    for name in ignore:
        if not isinstance(name, str):
            raise ValueError(f"--ignore: column name must be a string, got {name!r}")
        if _column_key(name) == _column_key('row_error'):
            raise ValueError('--ignore: row_error is written by the program, not specified by the user')
    return ignore


# The reasons the structural reader writes into a row's row_error column (read.csv_structure, read.unnamed_cell).
_STRUCTURE_REASONS = frozenset({'overflow_cell', 'short_row', 'unnamed_column', 'duplicate_datetime_disagrees'})


class _SourceRow(dict):
    """Raw source columns. The reader's structural reasons are written into the row's own row_error cell (so a
    plain dict copy, JSON or a DataFrame keeps them); ``structure_errors`` repeats them only to avoid writing a
    reason twice."""
    def __init__(self, row, structure_errors=()):
        super().__init__(row)
        self.structure_errors = tuple(structure_errors)


def _source_rows(source, duplicate_columns=None) -> list:
    """The rows of one input table with the reader's row-structure reasons, from any entry.

    A csv.DictReader is read through the same structural reader as a file (its short and long rows keep their
    width). Every other row is a mapping: a cell without a column name (the key None, where csv.DictReader puts
    cells beyond the header, or a header that is empty after the reader's trim) is not a column of the row; when
    it has a value the row carries the same reason a file row would (overflow_cell, unnamed_column)."""
    if source is None:
        return None
    if isinstance(source, csv.DictReader):
        _, records = dictreader_structure(source, duplicate_columns=duplicate_columns)
        return [_SourceRow(row, [e.reason for e in errors]) for row, errors in records]
    out = []
    for raw in source:
        if not isinstance(raw, Mapping):
            raise InputUnreadable("each row must be a mapping")
        reasons = list(getattr(raw, 'structure_errors', ()))
        named = {}
        for key, value in raw.items():
            structural = unnamed_cell(key, value)
            if structural is None:
                named[key] = value
            else:
                reasons.extend(e.reason for e in structural)
        out.append(_SourceRow(named, dict.fromkeys(reasons)))
    return out


def _with_reasons(existing, reasons) -> str:
    """``existing`` followed by each reason it does not already list, in lexical order, joined by '; '."""
    existing = '' if existing is None else existing
    present = set(existing.split('; ')) if existing else set()
    added = [r for r in sorted(set(reasons)) if r not in present]
    return '; '.join(([existing] if existing else []) + added)


def adapt_rows(fills, fmt: str = "generic", *, bars=None, bars_format: str = "generic", listing=None,
               listing_format: str = "generic", st=None, st_format: str = "generic", mapping: dict | None = None,
               side_values: dict | None = None, side_from_sign: str | None = None,
               date_format: str | None = None, ignore=()) -> tuple:
    """(rows for ``check_rows``, report). ``fills`` / ``bars`` / ``listing`` / ``st``: iterables of dicts (a
    ``csv.DictReader``, ``DataFrame.to_dict("records")``). See the module docstring; a bad option or a table without
    the columns its format needs raises ValueError.

    Rows get the same row structure as a file: a ``csv.DictReader`` passed as it is keeps each row's width, and a
    value under the key None or under a column name empty after the trim refuses the row (``overflow_cell``,
    ``unnamed_column``).
    A dict has no width: None is an empty cell, so a short row of ``list(csv.DictReader(f))`` cannot be seen."""
    ignore = _validate_options(mapping, ignore)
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

    fills = _source_rows(fills, spec.get('duplicate_columns'))
    for row in fills or ():
        _count_trims(row, converted)
    # A joined table's trims are counted with its other conversions, on the rows it does not skip.
    bars, listing, st = (_source_rows(source) for source in (bars, listing, st))
    header = _header(fills)
    for name in header:
        if _key(name) != name:
            converted('header_normalization')
    # Preserve explicit event/reform facts in every engine format, including CSV output.
    spec = dict(spec, columns=_fill_columns(spec))
    mapping = dict(mapping or {})
    if 'market' in mapping:
        if 'exchange' in mapping and mapping['market'] != mapping['exchange']:
            raise ValueError('--map market and exchange name the same field; use one source column')
        mapping['exchange'] = mapping.pop('market')
    # Components are a reading only when they can supply a complete total fee.
    # Decide this from the declared header before resolving any source columns.
    fee_names = {field: next((h for h in header if _key(h) in names), None)
                 for field, names in spec['columns'].items()
                 if field in ('fee', 'commission', 'tax', 'transfer_fee')}
    fee_names.update({field: name for field, name in mapping.items()
                      if field in ('fee', 'commission', 'tax', 'transfer_fee')})
    omitted_components = {}
    if fee_names.get('fee') or not (fee_names.get('commission') and fee_names.get('tax')):
        for field in ('commission', 'tax', 'transfer_fee'):
            if field in mapping:
                raise InputUnreadable(f"--map {field}: a fee component needs commission and tax, without a total fee")
            if fee_names.get(field):
                omitted_components[field] = fee_names[field]
            spec['columns'].pop(field, None)
    cols = _resolve_columns(header, spec["columns"], mapping, "fills")
    sign_col = None
    sign_name = side_from_sign or spec.get("side_from_sign")
    if sign_name:
        sign_col = _resolve_columns(header, {"x": (_key(sign_name),)}, None, "fills").get("x")
        if sign_col is None and fills:
            raise ValueError(f"fills: --side-from-sign {sign_name}: no such column; columns are {', '.join(map(str, header))}")
    values = {"buy": "buy", "sell": "sell"}
    for side, names in (side_values or spec.get("side_values") or {}).items():
        if side not in ("buy", "sell"):
            raise ValueError(f"--side-values: sides are buy and sell, got {side!r}")
        for n in names:
            values[_fold(n)] = side
    dfmt = date_format or spec.get("date_format") or "auto"
    problems: dict = _RowCounts()
    disagree: dict = _RowCounts()
    ignored = set()
    for name in ignore:
        matches = [h for h in header if _key(h) == _key(name)]
        if not matches:
            raise ValueError(f"--ignore: no column {name!r}")
        column = matches[0]
        if column in cols.values() or column == sign_col:
            raise ValueError(f"--ignore: column {column!r} is read by the selected format")
        ignored.add(column)
    active_header = [h for h in header if h not in ignored]
    twins = _twins(active_header, spec["columns"], cols, mapping)
    resolved = set(cols.values()) | ({sign_col} if sign_col else set()) | {n for names in twins.values() for n in names}
    _validate_unused(active_header, spec['columns'], resolved, 'fills')
    if fills:
        _need(cols, ('date', 'code', 'price'), 'fills', header, fmt, spec['columns'])
        if sign_col is None:
            _need(cols, ('side',), 'fills', header, fmt, spec['columns'])

    def read(field: str, cell: str):
        """Read a comparison operand; a non-empty unread operand refuses the row."""
        if field in NUMERIC:
            return _num(cell)
        if field in CONTEXT_FIELDS:
            # Only the declared trim has been applied; any other padding or non-ASCII digit is not a reading.
            if not cell.isascii() or cell != cell.strip() or (
                    registry.context_key(field).type == 'int' and not re.fullmatch(r'[+-]?[0-9]+', cell)):
                return None
            try:
                return parse_context_value(field, cell)
            except ValueError:
                return None
        if field == "st":
            return _bool(cell) or None
        if field == "date":
            return to_iso(cell, dfmt, complete=True)
        if field == "list_date":
            return to_iso(cell)
        if field == "exchange":
            return EXCHANGES.get(_exchange_token(cell, spec.get('exchange_prefixes', ())))
        if field == "code":
            sc = split_code(cell)
            return sc[0] if sc else None
        if field == "side":
            return values.get(_fold(cell))
        return cell

    out, wanted = [], set()
    consumed = set()
    affixed_exchanges = {}
    for i, raw in enumerate(fills, start=1):
        r = _ConsumedRow(raw)
        row = dict.fromkeys(OUT_FIELDS, "")
        row["row_error"] = _cell(r.get(cols.get("row_error")))
        if row['row_error']:
            # The row's text stays in its row_error; the report counts it under source_row_error, apart from the
            # row-structure reasons the reader writes into that column (a copied row keeps them there).
            for reason in sorted({reason if reason in _STRUCTURE_REASONS else 'source_row_error'
                                  for reason in row['row_error'].split('; ')}):
                _bump(disagree, reason, i)
        listed = set(row['row_error'].split('; ')) if row['row_error'] else set()
        for reason in getattr(raw, 'structure_errors', ()):
            if reason not in listed:       # read_table already wrote it into the row's row_error cell
                _refuse(row, disagree, reason, reason, i)
                listed.add(reason)
        for field, others in twins.items():
            mine = _cell(r.get(cols[field]))
            x = read(field, mine) if mine else None
            for o in others:
                theirs = _cell(r.get(o))
                y = read(field, theirs) if theirs else None
                if theirs and not mine:
                    _refuse(row, disagree, f'{field}_columns_disagree',
                            f"column {cols[field]!r} is empty but {o!r} supplies {theirs!r}", i)
                if theirs and y is None:
                    _refuse(row, disagree, f'{field}_not_read',
                            f"column {o!r} cannot be read as {field}: {theirs!r}", i)
                if x is not None and y is not None and not _same(x, y):
                    _refuse(row, disagree, f"{field}_columns_disagree",
                            f"columns {cols[field]!r} and {o!r} give {field} two values ({mine!r}, {theirs!r}); " +
                            (f"exclude the unused source with --ignore {o}" if field == 'date'
                             else f"say which one it is with --map {field}=COLUMN"), i)
        raw_date = _cell(r.get(cols["date"]))
        day = to_iso(r.get(cols["date"]), dfmt)
        row["date"] = to_iso(r.get(cols["date"]), dfmt, complete=True) or raw_date          # an unreadable date is passed through: the checker refuses it
        if day is None:
            _bump(problems, "date_not_read", i)
        sc = split_code(r.get(cols["code"]), r.get(cols["exchange"]) if "exchange" in cols else None,
                        exchange_prefixes=spec.get("exchange_prefixes", ()))
        if sc is None:
            row["code"] = _cell(r.get(cols["code"]))
            _bump(problems, "code_not_read", i)
            alone = split_code(r.get(cols["code"]))
            ex_cell = r.get(cols['exchange']) if 'exchange' in cols else ''
            row['market'] = ex_cell or ''
            ex_cell = _cell(ex_cell)
            if alone is not None and EXCHANGES.get(_exchange_token(ex_cell, spec.get("exchange_prefixes", ()))):
                _refuse(row, disagree, "code_and_exchange_disagree",
                        f"code {row['code']!r} and exchange {ex_cell!r} name different exchanges", i)
        else:
            row["code"], row["market"] = sc
            if sc[1] and not ("exchange" in cols and _cell(r.get(cols["exchange"]))):
                affixed_exchanges[i] = sc[1]
            bm = board_for_code(sc[0])
            if bm and sc[1] and bm[1] != sc[1]:
                _bump(problems, "code_prefix_and_exchange_disagree", i)
            elif not bm:
                _bump(problems, "not_a_recognised_stock_code", i)
        qty_cell = _cell(r.get(cols["quantity"])) if "quantity" in cols else ""
        qty = _num(qty_cell) if qty_cell else None
        if sign_col is not None:
            s = _num(r.get(sign_col))
            row["side"] = "buy" if s is not None and s > 0 else "sell" if s is not None and s < 0 else ""
        else:
            row["side"] = values.get(_fold(r.get(cols["side"])), "")
        if sign_col is not None and 'side' in cols:
            side_cell = _cell(r.get(cols['side']))
            if side_cell and (read('side', side_cell) is None or read('side', side_cell) != row['side']):
                _refuse(row, disagree, 'side_columns_disagree',
                        f"side {side_cell!r} disagrees with or cannot be compared to quantity sign", i)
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
            _refuse(row, disagree, 'quantity_not_read',
                    f"quantity {qty_cell!r} cannot be compared with turnover", i)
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
        elif any(cells) and not all(cells):
            _refuse(row, disagree, 'fee_parts_incomplete',
                    "non-empty fee components cannot form a total because another component is empty", i)
        elif cells and all(cells):                      # every component of the declared total is present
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
        r.require_consumed(resolved & set(r))
        consumed.update(r.consumed)
        for field, kind in (('date', 'date_respell'), ('list_date', 'date_respell'),
                            ('side', 'side_alias'), ('code', 'code_split')):
            written = (row['code'] + '.' + affixed_exchanges[i]
                       if field == 'code' and i in affixed_exchanges else row[field])
            if field in cols and written and written != _cell(r.get(cols[field])):
                converted(kind)
        for field in registry.context_names():
            if registry.context_key(field).type == 'bool' and field in cols:
                if row[field] != _cell(r.get(cols[field])):
                    converted('boolean_alias')
        if sign_col is not None and row['side'] in ('buy', 'sell'):
            converted('side_from_sign')
        if sc is not None:
            if 'exchange' in cols:
                if row['market'] != _cell(r.get(cols['exchange'])):
                    converted('exchange_alias')
                    token = _upper(_cell(r.get(cols['exchange'])))
                    if token.startswith('EXCHANGE.') and token[9:] in spec.get('exchange_prefixes', ()):
                        converted('exchange_enum_prefix')
        if day and sc:
            wanted.add((sc[0], day))
        out.append(row)
    report = {"format": fmt, "basis": spec["basis"], "notes": list(spec.get("notes", ())), "rows": len(out),
              "columns_used": {k: v for k, v in dict(cols, **({"side_from_sign": sign_col} if sign_col else {})).items()
                               if v in consumed},
              "columns_compared": sorted({n for names in twins.values() for n in names} & consumed),
              "columns_ignored": [h for h in header if h in ignored],
              "date_format": dfmt, "cells_not_read": problems, "rows_refused": disagree,
              "columns_not_used": [str(h) for h in header if h not in consumed and h not in ignored]}
    if "commission" in omitted_components and "fee" not in cols and "tax" not in cols:
        report["notes"].append(f"column {omitted_components['commission']!r} is a commission, not a total fee: no fee was taken")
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
    # Keep an exchange written on a code on that code. Splitting it into a new
    # market cell would promote the direct check's absent-market basis.
    for index, exchange in affixed_exchanges.items():
        out[index - 1]['code'] += '.' + exchange
        out[index - 1]['market'] = ''
    table = read_records(out, provenance='adapted', header=OUT_FIELDS)
    for i, row in enumerate(table, start=1):
        for reason in sorted({u.reason for u in row.unread}):
            _bump(disagree, reason, i)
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
    # A joined table has no per-row refusal: a structural error in any row refuses the whole table.
    for n, row in enumerate(rows, start=1):
        if getattr(row, 'structure_errors', ()):
            raise InputUnreadable(f"{what}: row {n}: " + '; '.join(row.structure_errors))
    header = _header(rows)
    for name in header:
        if _key(name) == 'row_error':
            # Also where read_table wrote a structural reason and the rows were then copied to plain dicts.
            carried = next(((n, row.get(name)) for n, row in enumerate(rows, start=1) if _cell(row.get(name))), None)
            raise InputUnreadable(f"{what}: joined tables do not take a row_error column; remove it" +
                                  (f" (row {carried[0]}: {carried[1]!r})" if carried else ""))
    fields = {'bars': ('code', 'date', 'prev_close', 'day_high', 'day_low', 'st'),
              'listing table': ('code', 'list_date'), 'ST table': ('code', 'date', 'st')}[what]
    columns = {k: tuple(dict.fromkeys(spec['columns'].get(k, ()) + (k,))) for k in fields}
    columns.update({k: v for k, v in spec['columns'].items() if k not in columns})
    cols = _resolve_columns(header, columns, None, what)
    _validate_unused(header, columns, set(cols.values()), what)
    _need(cols, need, what, header, fmt, columns)
    for name in header:
        if _key(name) != name:
            converted('header_normalization')
    unused = [str(k) for k in header if k not in cols.values()]
    return iter(rows), cols, unused



# A security the joined stock tables do not cover: a ticker joined by one dot to an affix that is not a spelling of
# the three mainland stock exchanges (XSHG, XSHE, BJSE): 00700.HK, HK.00700, AAPL.O, BRK.B, IF2406.CFFEX,
# IF2406.CCFX (the mainland futures exchange), CI005001.WI, IO2406-C-3600.CCFX. The ticker is ASCII letters and
# digits, in parts joined by single hyphens; the affix is ASCII letters. Such a row cannot name a security a fill
# names. A ticker that could be a damaged mainland stock code is never one of these, as skipping the row could let
# another row of that security look settled: with hyphens removed, one run of six or more digits and otherwise
# only letters, where the letters are none (600000.XX, 6000000.HK, HK.600000, 600-000.HK), one letter (600000A.X,
# A600000.X, 600000-A.HK), a mainland exchange spelling before or after the digits (SH600000.X, X.SH600000,
# 600000SH.X), or such a spelling and one more letter (SH600000A.X, SHA600000.X, XSH600000.X).
_FOREIGN_SUFFIXED = re.compile(r"([0-9A-Z]+(?:-[0-9A-Z]+)*)\.([A-Z]+)")
_FOREIGN_PREFIXED = re.compile(r"([A-Z]+)\.([0-9A-Z]+(?:-[0-9A-Z]+)*)")
_ONE_DIGIT_RUN = re.compile(r"([A-Z]*)[0-9]{6,}([A-Z]*)")


def _mainland_like(ticker: str) -> bool:
    """Whether a ticker (hyphens removed) could be a damaged mainland stock code; see above."""
    m = _ONE_DIGIT_RUN.fullmatch(ticker)
    if not m:
        return False
    before, after = m.groups()
    if len(before) + len(after) <= 1:
        return True
    for letters, other in ((before, after), (after, before)):
        if letters in EXCHANGES and len(other) <= 1:
            return True
        if not other and (letters[1:] in EXCHANGES or letters[:-1] in EXCHANGES):
            return True
    return False


def _foreign_code(cell) -> bool:
    t = _upper(_cell(cell))
    m = _FOREIGN_SUFFIXED.fullmatch(t)
    if m:
        ticker, token = m.groups()
    else:
        m = _FOREIGN_PREFIXED.fullmatch(t)
        if not m:
            return False
        token, ticker = m.groups()
    if token in EXCHANGES:
        return False
    ticker = ticker.replace("-", "")
    return not _mainland_like(ticker)


def _join_code(row, cols, what, fmt, n):
    """(code, market) of a joined row; None for a row to skip (empty code, or a security of a market the adapter
    does not read). Any other code that cannot be read refuses the table: skipping it could let another row of the
    same security look settled."""
    sc = split_code(row.get(cols["code"]))
    if sc is not None:
        return sc
    text = _cell(row.get(cols["code"]))
    if not text.strip(UNICODE_WHITE_SPACE) or _foreign_code(text):
        return None
    raise ValueError(f"{what} (format {fmt}): row {n} has a code that cannot be read as a security "
                     f"({row.get(cols['code'])!r}); fix or remove the row")


def _count_trims(row, converted):
    for value in row.values():
        if isinstance(value, str) and value != _cell(value):
            converted('whitespace_trim')


def _count_join_conversions(row, cols, code, day, date_key, converted):
    _count_trims(row, converted)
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
    unsettled = {}
    n = 0
    skipped, consumed = _RowCounts(), set()
    for raw in it:
        b = _ConsumedRow(raw)
        n += 1
        sc = split_code(b.get(cols["code"]))
        day = to_iso(b.get(cols["date"]), dfmt)
        values = {k: _cell(b.get(cols[k])) for k in ('prev_close', 'day_high', 'day_low', 'st', 'adjustflag') if k in cols}
        b.require_consumed(set(cols.values()) & set(b))
        consumed.update(b.consumed)
        if not any(_cell(v) for v in raw.values()):
            _bump(skipped, 'empty_row', n)
            continue
        if sc is None and _join_code(b, cols, "bars", fmt, n) is None:
            _bump(skipped, 'code_not_read', n)
            continue
        if day is None:
            # A bar of this security whose day cannot be read: the table gives the security no facts at all.
            _bump(skipped, 'date_not_read', n)
            unsettled[sc[0]] = 'date_not_read'
            continue
        _count_join_conversions(b, cols, sc, day, 'date', converted)     # skipped rows convert nothing
        if (sc[0], day) not in wanted:
            continue
        if "adjustflag" in values and values["adjustflag"] not in ("", "3"):
            raise ValueError(f"bars (format {fmt}): row {n} has adjustflag {_cell(b.get(cols['adjustflag']))!r} — the "
                             "table is price-adjusted; fetch it unadjusted (adjustflag='3')")
        # one bar per security and day; the same six digits on two exchanges (000001.SH the index, 000001.SZ the
        # stock) are two securities
        mine = found.setdefault((sc[0], day), {})
        if sc[1] in mine:
            raise ValueError(f"bars (format {fmt}): two rows for {sc[0]} {sc[1]} on {day} (row {n}); one bar per "
                             "security and day")
        mine[sc[1]] = {k: v for k, v in values.items() if k != "adjustflag"}
        if "st" in cols:      # an ST cell that cannot be read is passed through: the checker refuses the row
            mine[sc[1]]["st"] = _bool(values["st"]) or values["st"]
    matched = 0
    for i, r in enumerate(out, start=1):
        cands = found.get((r["code"], to_iso(r["date"]))) or {}
        hit = (cands.get(r["market"]) if r["market"] in cands else cands.get("") if "" in cands
               else next(iter(cands.values())) if not r["market"] and len(cands) == 1 else None)
        if hit is None:
            continue
        # A fill of an unsettled code is compared with its bar but given nothing, and a bar whose cells are all
        # empty or blanks gives no fact: neither is a fill with a bar. (A blank value is still joined as written,
        # and the checker refuses it.)
        matched += r["code"] not in unsettled and any(v.strip(UNICODE_WHITE_SPACE) for v in hit.values())
        for k, v in hit.items():
            if v != "" and not r[k]:
                if r["code"] not in unsettled:
                    r[k] = v
                    converted('join_value')
            elif v != "" and not _table_same(k, r[k], v):      # the fills and the bars say different things: refuse
                _refuse(r, disagree, f"{k}_differs_from_bars", f"{k} is {r[k]!r} in the fills and {v!r} in the bars", i)
    return {"format": fmt, "basis": spec["basis"], "columns_used": {k: v for k, v in cols.items() if v in consumed}, "columns_not_used": unused, "rows_read": n,
            "rows_skipped": skipped, "codes_unsettled": dict(sorted(unsettled.items())),
            "fills_with_a_bar": matched, "fills_without_a_bar": len(out) - matched,
            "fields_joined": sorted({k for c in found.values() for h in c.values() for k, v in h.items() if v != ""})}


def _join_st(out: list, st, fmt: str, wanted: set, disagree: dict, converted) -> dict:
    spec = ST_FORMATS[fmt]
    it, cols, unused = _table(st, spec, ("code", "date"), "ST table", fmt, converted)
    days_covered, flagged = set(), {}
    n = 0
    skipped, consumed = _RowCounts(), set()
    for raw in it:
        s = _ConsumedRow(raw)
        n += 1
        sc = split_code(s.get(cols["code"]))
        day = to_iso(s.get(cols["date"]))
        flag = (_bool(s.get(cols["st"])) or _cell(s.get(cols["st"]))) if "st" in cols else "true"
        s.require_consumed(set(cols.values()) & set(s))
        consumed.update(s.consumed)
        if not any(_cell(v) for v in raw.values()):
            _bump(skipped, 'empty_row', n)
            continue
        _count_join_conversions(s, cols, sc, day, 'date', converted)
        if sc is None or day is None:
            # A malformed source row cannot establish a security's ST status.
            raise ValueError(f"ST table (format {fmt}): row {n} cannot be read (code "
                             f"{_cell(s.get(cols['code']))!r}, date {_cell(s.get(cols['date']))!r})")
        days_covered.add(day)
        if flag not in ("true", "false"):
            raise ValueError(f"ST table (format {fmt}): row {n} has an ST value that cannot be read ({flag!r})")
        if flagged.setdefault((sc[0], day), flag) != flag:
            raise ValueError(f"ST table (format {fmt}): {sc[0]} on {day} is listed as ST and as not ST (row {n})")
    yes = no = unknown = 0
    for i, r in enumerate(out, start=1):
        if r["st"]:
            v = flagged.get((r["code"], to_iso(r["date"])))
            if v and r["st"] in ("true", "false") and v != r["st"]:
                _refuse(r, disagree, "st_differs_from_st_table",
                        f"st is {r['st']!r} in the fills (or bars) and {v!r} in the ST table", i)
            continue
        v = flagged.get((r["code"], to_iso(r["date"])))
        if v:
            r["st"] = v
            converted("join_value")
        yes += r["st"] == "true"; no += r["st"] == "false"; unknown += r["st"] == ""
    return {"format": fmt, "basis": spec["basis"], "columns_used": {k: v for k, v in cols.items() if v in consumed}, "columns_not_used": unused, "rows_read": n,
            "rows_skipped": skipped, "days_covered": len(days_covered),
            "fills_st": yes, "fills_not_st": no, "fills_st_unknown": unknown,
            "rule": "only a matching source row supplies ST status; an absent security stays unknown",
            **({'hint': ST_UNKNOWN_HINT} if unknown else {})}


def _join_listing(out: list, listing, fmt: str, codes: set, disagree: dict, converted) -> dict:
    spec = LISTING_FORMATS[fmt]
    it, cols, unused = _table(listing, spec, ("code", "list_date"), "listing table", fmt, converted)
    dates: dict = {}
    unsettled = {}
    n = 0
    skipped, consumed = _RowCounts(), set()
    for raw in it:
        s = _ConsumedRow(raw)
        n += 1
        sc = split_code(s.get(cols["code"]))
        day = to_iso(s.get(cols["list_date"]))
        s.require_consumed(set(cols.values()) & set(s))
        consumed.update(s.consumed)
        if not any(_cell(v) for v in raw.values()):
            _bump(skipped, 'empty_row', n)
            continue
        if sc is None and _join_code(s, cols, "listing table", fmt, n) is None:
            _bump(skipped, 'code_not_read', n)
            continue
        if day is None:
            # No list_date is joined for this code; its readable dates are still compared with the fills' own.
            _bump(skipped, 'list_date_not_read', n)
            unsettled[sc[0]] = 'list_date_not_read'
            continue
        _count_join_conversions(s, cols, sc, day, 'list_date', converted)     # skipped rows convert nothing
        if sc[0] in codes:
            if dates.setdefault(sc[0], day) != day:
                raise ValueError(f"listing table (format {fmt}): two listing dates for {sc[0]} ({dates[sc[0]]} and "
                                 f"{day}, row {n}); one row per security")
    hit = 0
    for i, r in enumerate(out, start=1):
        if not r["list_date"] and r["code"] in dates:
            if r["code"] not in unsettled:
                r["list_date"] = dates[r["code"]]
                converted("join_value")
        elif r["code"] in dates and not _table_same("list_date", r["list_date"], dates[r["code"]]):
            _refuse(r, disagree, "list_date_differs_from_listing_table",
                    f"list_date is {r['list_date']!r} in the fills and {dates[r['code']]!r} in the listing table", i)
        hit += bool(r["list_date"])
    return {"format": fmt, "basis": spec["basis"], "columns_used": {k: v for k, v in cols.items() if v in consumed}, "columns_not_used": unused, "rows_read": n,
            "rows_skipped": skipped,
            "codes_unsettled": dict(sorted(unsettled.items())),
            "fills_with_a_list_date": hit, "fills_without_a_list_date": len(out) - hit}


# --- files and the command line ---------------------------------------------------------------------------------------
def read_table(path: str, *, source_hashes=None, encoding='utf-8', delimiter='comma', fmt='generic', mapping=None, ignore=()) -> list:
    """Raw CSV cells: explicit transport, shared structure, optional declared engine index."""
    _validate_options(mapping, ignore)
    from .read import read_csv_source, csv_structure, _CSV_LOCK
    with open(path, 'rb') as fh:
        raw = fh.read()
    if source_hashes is not None:
        source_hashes[str(path)] = hashlib.sha256(raw).hexdigest()
    with _CSV_LOCK:
        old_limit = csv.field_size_limit()
        csv.field_size_limit(max(old_limit, 2**31 - 1))
        try:
            reader = read_csv_source(raw, encoding=encoding, delimiter=delimiter)
            _, records = csv_structure(reader, duplicate_columns=FILL_FORMATS.get(fmt, {}).get('duplicate_columns'))
        except csv.Error as exc:
            raise InputUnreadable(str(exc)) from exc
        finally:
            csv.field_size_limit(old_limit)
    # A structural reason travels in the row itself: appended to the source's row_error column (any spelling with
    # the same column signature), or in a row_error key when the source has none. Copying a row keeps it.
    error_key = next((k for k in (reader.fieldnames or ())
                      if k and _column_key(k) == _column_key('row_error')), None)
    any_errors = any(errors for _, errors in records)
    out = []
    for row, errors in records:
        reasons = [e.reason for e in errors]
        source = _SourceRow(row, reasons)
        if error_key is not None:
            if reasons:
                source[error_key] = _with_reasons(source.get(error_key), reasons)
        elif any_errors:
            source['row_error'] = _with_reasons('', reasons)
        out.append(source)
    return out


def dict_rows(reader, path: str) -> list:
    """Legacy DictReader helper; repeated names cannot be represented by one mapping."""
    names = [n.strip(UNICODE_WHITE_SPACE) for n in (reader.fieldnames or []) if n is not None]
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
           "--side-values", "--side-from-sign", "--date-format", "--encoding", "--delimiter", "--ignore")
USAGE = ("usage: marina-rules adapt FILLS.csv [--format NAME] [--bars FILE [--bars-format NAME]]\n"
         "                          [--listing FILE [--listing-format NAME]] [--st FILE [--st-format NAME]]\n"
         "                          [--map FIELD=COLUMN …] [--side-values buy=A|B,sell=C] [--side-from-sign COLUMN]\n"
         "                          [--encoding utf-8|gb18030] [--delimiter comma|tab] [--ignore COLUMN …]\n"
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
        if name not in ("--map", "--ignore") and name in seen:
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
            _validate_options({field: col})
            assigned = [part.partition("=")[0] for part in v.split(",") if "=" in part]
            if field in opts["map"] or len(assigned) != len(set(assigned)):
                raise ValueError("--map: duplicate field; use one FIELD=COLUMN per option")
            opts["map"][field] = col
        elif name == "--ignore":
            opts.setdefault("ignore", []).append(v)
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
    _validate_options(opts.get('map'), opts.get('ignore', ()))
    return opts, rest


def adapt_files(fills_path: str, opts: dict | None = None, *, encoding=None, delimiter=None) -> tuple:
    """``adapt_rows`` on files, with the options ``split_options`` returns."""
    opts = dict(opts or {})
    opts['ignore'] = _validate_options(opts.get('map'), opts.get('ignore', ()))
    encoding = encoding if encoding is not None else opts.get('encoding', 'utf-8')
    delimiter = delimiter if delimiter is not None else opts.get('delimiter', 'comma')
    transport = dict(encoding=encoding, delimiter=delimiter)
    kw = {"mapping": opts.get("map") or None, "ignore": opts.get('ignore', ()), "side_values": opts.get("side_values"),
          "side_from_sign": opts.get("side_from_sign"), "date_format": opts.get("date_format"),
          "bars_format": opts.get("bars_format", "generic"), "listing_format": opts.get("listing_format", "generic"),
          "st_format": opts.get("st_format", "generic")}
    sources = {}
    for k in ("bars", "listing", "st"):
        if opts.get(k):
            kw[k] = read_table(opts[k], source_hashes=sources, **transport)
    table, report = adapt_rows(read_table(fills_path, source_hashes=sources, fmt=opts.get("format", "generic"), **transport), opts.get("format", "generic"), **kw)
    report['source_sha256'] = sources
    report['source_transport'] = {path: {'source_encoding': encoding, 'delimiter': delimiter} for path in sources}
    return replace(table, adapter_report_json=json.dumps(report, ensure_ascii=False)), report


from .cli import argument_parser, cli_errors, cli_value, CLIInputError, help_text


@cli_errors
def main(argv: list | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv in (["-h"], ["--help"]):
        print(help_text(USAGE + "\n\n" + __doc__))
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
    except InputUnreadable as e:
        print(f"marina-rules adapt: {e}", file=sys.stderr)
        return 2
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
