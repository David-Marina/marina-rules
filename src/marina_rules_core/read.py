"""The direct fill-checking input boundary. Bad cells are values, not exceptions.

ReadRow keeps admitted values separately from their historical stamp spelling.
Only this module interprets external cells; downstream arithmetic uses values.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
import numbers
import operator
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, DecimalException
from functools import lru_cache, wraps
from pathlib import Path
from threading import RLock
from types import MappingProxyType


@dataclass(frozen=True)
class Unread:
    column: str
    raw: str
    reason: str

    def __post_init__(self):
        object.__setattr__(self, "raw", _safe_raw(self.raw))


def _large_int(value):
    # Never ask Python to render an unbounded number of decimal digits.
    return isinstance(value, int) and int.__abs__(value) >= 10**64


def _type_name(value):
    cls = type(value)
    return type.__getattribute__(cls, "__module__") + "." + type.__getattribute__(cls, "__qualname__")


def _safe_raw(value):
    """Render only known base types; never dispatch to a caller's display methods."""
    cls = type(value)
    if value is None:
        return "None"
    if issubclass(cls, str):
        return str.__repr__(value)[:64]
    if cls is bool:
        return bool.__repr__(value)
    if issubclass(cls, int):
        if _large_int(value):
            return "<int with more than 64 digits>"
        return int.__repr__(value)[:64]
    if issubclass(cls, float):
        return float.__repr__(value)[:64]
    if issubclass(cls, Decimal):
        return Decimal.__repr__(value)[:64]
    if issubclass(cls, dt.date):
        # datetime repr can invoke tzinfo.__repr__; date's descriptor cannot.
        return dt.date.__repr__(dt.date(dt.date.year.__get__(value),
                                       dt.date.month.__get__(value), dt.date.day.__get__(value)))[:64]
    return _type_name(value)[:64]


def _bad_type(column, value):
    unread = Unread(column, None, "bad_type")
    object.__setattr__(unread, "raw", _type_name(value)[:64])
    return unread


def _base_value(x, accepted, column):
    """Admit explicit types before any operation on the value.

    Text subclasses use str.__str__ to avoid caller overrides.
    Numeric and calendar subclasses use only their base-class descriptors.
    None is the cell grammar's explicit missing value.
    """
    if x is None:
        return None
    cls = type(x)
    if issubclass(cls, str) and str in accepted:
        return str.__str__(x)
    if cls is bool and bool in accepted:
        return x
    if cls is not bool and issubclass(cls, int) and int in accepted:
        return int.__int__(x)
    if issubclass(cls, float) and float in accepted:
        return float.__float__(x)
    if issubclass(cls, Decimal) and Decimal in accepted:
        return Decimal(x)
    # Numeric ABC registration is the supported scalar protocol (e.g. numpy).
    if cls is not bool and int in accepted and isinstance(x, numbers.Integral):
        try:
            return operator.index(x)
        except Exception:
            return Unread(column, _type_name(x), "bad_number")
    if cls is not bool and float in accepted and isinstance(x, numbers.Real):
        try:
            return float(x)
        except Exception:
            return Unread(column, _type_name(x), "bad_number")
    if issubclass(cls, dt.datetime) and dt.datetime in accepted:
        return x
    if issubclass(cls, dt.date) and not issubclass(cls, dt.datetime) and dt.date in accepted:
        return x
    if cls is Unread and Unread in accepted:
        return x
    return _bad_type(column, x)


def _cell_reader(reason, column_index, default_column, accepted=(str,)):
    """Admit declared base types; contain input errors, propagate programmer bugs."""
    def decorate(fn):
        @wraps(fn)
        def read(*args, **kwargs):
            x = args[0] if args else kwargs["x"]
            column = args[column_index] if len(args) > column_index else kwargs.get("column", default_column)
            value = _base_value(x, accepted, column)
            if isinstance(value, Unread) and type(x) is not Unread:
                return value
            if args:
                args = (value,) + args[1:]
            elif not args:
                kwargs = dict(kwargs, x=value)
            else:
                raise AssertionError("invalid reader arguments")
            return fn(*args, **kwargs)
        return read
    return decorate


class InputUnreadable(ValueError):
    """A file/table cannot be read unambiguously."""


@_cell_reader("bad_text", 1, "text")
def _text(x, column, reason):
    if x is None:
        return None
    if not isinstance(x, str):
        return Unread(column, x, reason)
    if not x.isascii():
        return Unread(column, x, "non_ascii")
    t = x.strip(" \t")
    if not t:
        return None
    return t


def _object_date(x, column, query=False):
    from zoneinfo import ZoneInfo
    year, month, day = (dt.date.year.__get__(x), dt.date.month.__get__(x), dt.date.day.__get__(x))
    if issubclass(type(x), dt.datetime):
        zone = dt.datetime.tzinfo.__get__(x)
        # User-defined tzinfo methods are executable code, not a readable offset.
        if zone is not None and type(zone) not in (dt.timezone, ZoneInfo):
            return _bad_type(column, zone) if query else Unread(column, x, "bad_date")
        value = dt.datetime(year, month, day, dt.datetime.hour.__get__(x), dt.datetime.minute.__get__(x),
                            dt.datetime.second.__get__(x), dt.datetime.microsecond.__get__(x),
                            tzinfo=zone, fold=dt.datetime.fold.__get__(x))
        if zone is not None:
            offset = value.utcoffset()
            if query and offset != dt.timedelta(hours=8):
                return Unread(column, x, "foreign_offset")
            if not query:
                try:
                    value = value.astimezone(dt.timezone(dt.timedelta(hours=8)))
                except (OverflowError, ValueError):
                    return Unread(column, x, "bad_date")
        return value.date().isoformat()
    if issubclass(type(x), dt.date):
        return dt.date(year, month, day).isoformat()
    raise TypeError("internal: expected date object")


def _calendar(t, x, column):
    try:
        return dt.date.fromisoformat(t).isoformat()
    except ValueError:
        return Unread(column, x, "bad_date")


@_cell_reader("bad_date", 1, "date", (str, dt.date, dt.datetime))
def read_trade_date(x, column="date", *, query=False):
    if isinstance(x, dt.date):
        return _object_date(x, column, query=query)
    t = _text(x, column, "bad_date")
    if t is None or isinstance(t, Unread):
        return t
    m = re.fullmatch(r"([0-9]{4}-[0-9]{2}-[0-9]{2})(.*)", t, re.DOTALL)
    if m is None:
        return Unread(column, x, "bad_date")
    day, tail = m.groups()
    day = _calendar(day, x, column)
    if isinstance(day, Unread):
        return day
    if not tail:
        return day
    if tail[0] not in ("T", " "):
        return Unread(column, x, "trailing_text")
    time = re.fullmatch(r"[T ]([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]{1,6}))?)?(.*)", tail, re.DOTALL)
    if time is None:
        return Unread(column, x, "bad_time")
    hh, mm, ss, fraction, offset = time.groups()
    if int(hh) > 23 or int(mm) > 59 or (ss is not None and int(ss) > 59):
        return Unread(column, x, "bad_time")
    if fraction is not None and offset[:1].isdigit():
        return Unread(column, x, "bad_time")
    if offset in ("", "+08:00", "+0800", "+08"):
        return day
    # Read the whole offset token before deciding whether trailing text is present.
    zone = re.match(r"(?:[+-][0-9]{2}(?::[0-9]{2}|[0-9]{2})?|[Zz])", offset)
    if zone is not None and zone.group() in ("+08:00", "+0800", "+08"):
        return Unread(column, x, "trailing_text")
    if offset.startswith(("+", "-", "Z", "z")):
        return Unread(column, x, "foreign_offset")
    return Unread(column, x, "trailing_text")


@_cell_reader("bad_date", 1, "list_date", (str, dt.date, dt.datetime))
def read_plain_date(x, column="list_date"):
    if isinstance(x, dt.date):
        return _object_date(x, column)
    t = _text(x, column, "bad_date")
    if t is None or isinstance(t, Unread):
        return t
    m = re.fullmatch(r"([0-9]{4})([0-9]{2})([0-9]{2})", t)
    if m is not None:
        return _calendar("-".join(m.groups()), x, column)
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", t):
        return _calendar(t, x, column)
    prefix = re.match(r"(?:([0-9]{4})-([0-9]{2})-([0-9]{2})|([0-9]{4})([0-9]{2})([0-9]{2}))", t)
    if prefix is not None:
        day = _calendar("-".join(part for part in prefix.groups() if part is not None), x, column)
        if isinstance(day, Unread):
            return day
        return Unread(column, x, "trailing_text")
    return Unread(column, x, "bad_date")


def _decimal_conversion(value, raw, column):
    try:
        return Decimal(value)
    except (DecimalException, OverflowError, ValueError):
        return Unread(column, raw, "bad_number")


@_cell_reader("bad_number", 4, "number", (str, int, float, Decimal))
def read_decimal(x, lo, hi, lo_open=True, column="number", *, integer_digits=12):
    if x is None:
        return None
    if isinstance(x, str):
        t = _text(x, column, "bad_number")
        if t is None or isinstance(t, Unread):
            return t
        if not re.fullmatch(rf"(0|[1-9][0-9]{{0,{integer_digits - 1}}})(\.[0-9]{{1,8}})?", t):
            return Unread(column, x, "bad_number")
        value = _decimal_conversion(t, x, column)
    elif isinstance(x, bool):
        return Unread(column, x, "bad_number")
    elif isinstance(x, Decimal):
        value = _decimal_conversion(x, x, column)
    elif isinstance(x, int):
        if x > hi or x < lo or (lo_open and x == lo):
            return Unread(column, x, "out_of_range")
        value = _decimal_conversion(x, x, column)
    elif isinstance(x, float):
        value = _decimal_conversion(repr(x), x, column)
    else:
        return Unread(column, x, "bad_number")
    if isinstance(value, Unread):
        return value
    if not value.is_finite():
        return Unread(column, x, "bad_number")
    if value > hi or value < lo or (lo_open and value == lo):
        return Unread(column, x, "out_of_range")
    return value


@_cell_reader("bad_integer", 3, "integer", (str, int))
def read_int(x, lo, hi, column="integer"):
    if x is None:
        return None
    if isinstance(x, bool):
        return Unread(column, x, "bad_integer")
    if isinstance(x, int):
        value = int(x)
    elif isinstance(x, str):
        t = _text(x, column, "bad_integer")
        if t is None or isinstance(t, Unread):
            return t
        if not re.fullmatch(r"(0|[1-9][0-9]{0,4})", t):
            return Unread(column, x, "bad_integer")
        value = int(t)
    else:
        return Unread(column, x, "bad_integer")
    if not lo <= value <= hi:
        return Unread(column, x, "out_of_range")
    return value


@_cell_reader("bad_enum", 2, "enum")
def read_enum(x, values, column="enum", reason="bad_enum"):
    t = _text(x, column, reason)
    if t is None or isinstance(t, Unread):
        return t
    t = t.lower()
    if t in values:
        return t
    return Unread(column, x, reason)


@_cell_reader("bad_bool", 1, "bool", (str, bool))
def read_bool(x, column="bool"):
    if isinstance(x, bool):
        return x
    t = read_enum(x, ("true", "false"), column, "bad_bool")
    if t is None or isinstance(t, Unread):
        return t
    if t == "true":
        return True
    if t == "false":
        return False
    raise AssertionError("unhandled boolean")


@_cell_reader("bad_side", 1, "side")
def read_side(x, column="side"):
    return read_enum(x, ("buy", "sell"), column, "bad_side")


@_cell_reader("bad_code", 1, "code", (str, int))
def read_code(x, column="code"):
    from .equity import _EXCHANGE_TOKENS
    if isinstance(x, int) and not isinstance(x, bool):
        if 100000 <= x <= 999999:
            return str(x)
        return Unread(column, x, "bad_code")
    t = _text(x, column, "bad_code")
    if t is None or isinstance(t, Unread):
        return t
    m = re.fullmatch(r"(?:([A-Za-z]+)[.:]?)?([0-9]{6})(?:\.([A-Za-z]+))?", t)
    if m is None or any(token is not None and token.upper() not in _EXCHANGE_TOKENS
                        for token in (m.group(1), m.group(3))):
        return Unread(column, x, "bad_code")
    return t   # historical stamp commits to the code's spelling, including case


def read_unsupported_code(x, column="code"):
    """Uninterpreted foreign ticker, rendered safely for the finding only."""
    if isinstance(x, str):
        value = str.__str__(x)
        if not value.strip(" \t"):
            return ""  # Base's empty code is missing, hence ROW_INVALID.
        return value.strip(" \t")  # Keep full identity until the finding is rendered.
    if isinstance(x, int) and type(x) is not bool:
        value = int.__int__(x)
        if _large_int(value):
            return value  # Keep exact identity; render only in spelling/findings.
        return int.__repr__(value)
    if x is None:
        return None  # Base's missing code is ROW_INVALID.
    return _bad_type(column, x)


def display_code(value):
    """Bound/escape finding text after checking; never truncate a row's code identity."""
    if not isinstance(value, str):
        raise TypeError("internal: finding code must be admitted text")
    return str.__repr__(value)[1:-1][:64]


@_cell_reader("bad_market", 1, "market")
def read_market_text(x, column="market"):
    t = _text(x, column, "bad_market")
    if t is None or isinstance(t, Unread):
        return t
    if not re.fullmatch(r"[A-Za-z]+(?:\+[A-Za-z]+)*", t):
        return Unread(column, x, "bad_market")
    parts = t.upper().split("+")
    if len(parts) != len(set(parts)):
        return Unread(column, x, "bad_market")
    return "+".join(parts)


@lru_cache(maxsize=None)
def _context_specs():
    from . import registry
    return {key: ("str" if registry.context_key(key).type == "enum" else registry.context_key(key).type,
                  frozenset(registry.context_key(key).values))
            for key in registry.context_names('cn') if key != 'contract'}


def read_context(key, x):
    kind, values = _context_specs()[key]
    if kind == "bool":
        return read_bool(x, key)
    if kind == "int":
        from . import registry
        info = registry.context_key(key)
        return read_int(x, info.minimum, info.maximum, key)
    if kind == "str":
        return read_enum(x, values, key)
    raise AssertionError("unhandled context type: " + kind)


RANGES = {"price": (0, 10**7, True), "prev_close": (0, 10**7, True),
          "day_high": (0, 10**7, True), "day_low": (0, 10**7, True),
          "turnover": (0, 10**13, True), "fee": (0, 10**11, False)}
READERS = {"date": read_trade_date, "list_date": read_plain_date, "code": read_code,
           "side": read_side, "market": read_market_text}


@dataclass(frozen=True)
class ReadRow(Mapping):
    """Immutable admitted cells and spelling for unchanged CANON_VERSION 2/3 hashes."""
    cells: Mapping
    spelling: Mapping
    unread: tuple
    clashes: tuple

    def __post_init__(self):
        object.__setattr__(self, "cells", MappingProxyType(dict(self.cells)))
        object.__setattr__(self, "spelling", MappingProxyType(dict(self.spelling)))
        object.__setattr__(self, "unread", tuple(self.unread))
        object.__setattr__(self, "clashes", tuple(self.clashes))

    def __getitem__(self, key):
        return self.cells[key]

    def __iter__(self):
        return iter(self.cells)

    def __len__(self):
        return len(self.cells)


@_cell_reader("bad_text", 1, "text", (str, int, float, Decimal, bool, dt.date, dt.datetime))
def _spelling(value, column="text"):
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip(" \t")
    if _large_int(value):
        return Unread(column, value, "out_of_range")
    if isinstance(value, Decimal) and not value.is_finite():
        return Unread(column, value, "bad_text")
    if isinstance(value, (dt.date, dt.datetime)):
        return _object_date(value, column)
    if type(value) in (int, float, Decimal, bool):
        return str(value)  # normalized exact base types, never caller methods
    raise AssertionError("unhandled spelling type")


@_cell_reader("bad_cell", 1, "cell", (str, int, float, Decimal, bool, dt.date, dt.datetime, Unread))
def _read_cell(raw, key, unsupported):
    if isinstance(raw, Unread):
        return raw
    elif key == "code" and unsupported:
        return read_unsupported_code(raw, key)
    elif isinstance(raw, str) and len(raw) > 4096:
        return Unread(key, raw, "cell_too_long")
    elif key in RANGES:
        return read_decimal(raw, *RANGES[key], column=key)
    elif key in READERS:
        return READERS[key](raw, key)
    elif key == "decimals":
        return read_int(raw, 0, 8, key)
    elif key in _context_specs():
        return read_context(key, raw)
    elif key == "scope":
        return _text(raw, key, "bad_enum")
    elif key == "row_error" and isinstance(raw, float) and raw != raw:
        # Existing free-text DataFrame sentinel; never applies to parsed cells.
        return ""
    elif key == "row_error" or key not in (set(RANGES) | set(READERS) |
                                             set(_context_specs()) | {"decimals", "scope"}):
        # Explicit free-text/ignored-column case: not interpreted as a rule input.
        return _spelling(raw, key)
    else:
        raise AssertionError("unhandled column " + key)


def _read_record(row):
    if not isinstance(row, Mapping):
        raise InputUnreadable("each row must be a mapping")
    out, spelling, unread, clashes = {}, {}, [], []
    # Determine whether the checker covers the row before applying its A-share code grammar.
    from . import _market_prefix_for_impl as market_prefix_for, _scopes_impl as scopes
    unsupported = False
    for key, raw in row.items():
        if isinstance(key, str) and str.__str__(key).strip().lower() == "market":
            market = read_market_text(raw)
            if not isinstance(market, Unread) and market_prefix_for(market) != "cn":
                unsupported = True
        if isinstance(key, str) and str.__str__(key).strip().lower() == "scope":
            scope = _text(raw, "scope", "bad_enum")
            if isinstance(scope, str) and (scope in scopes("hk") or scope in scopes("us")):
                unsupported = True
    for key, raw in row.items():
        if key is None:
            if not (raw is None or (type(raw) is str and raw == "") or (type(raw) is list and not raw)):
                unread.append(Unread("<overflow>", raw, "overflow_cell"))
            continue
        if not isinstance(key, str):
            raise InputUnreadable("column names must be strings")
        key = str.__str__(key).strip().lower()
        if not key:
            if raw is not None and not (type(raw) is str and raw == ""):
                unread.append(Unread("<unnamed>", raw, "unnamed_column"))
            continue
        if key not in (set(RANGES) | set(READERS) | set(_context_specs()) | {"decimals", "scope", "row_error"}):
            # Ignored columns are inventoried, never inspected (including display/comparison).
            out[key], spelling[key] = None, ""
            continue
        value = read_unsupported_code(raw, key) if key == "code" and unsupported else _read_cell(raw, key, unsupported)
        written = None
        if not isinstance(value, Unread):
            if key == "code" and unsupported and type(value) is int:
                written = _safe_raw(value)
            else:
                written = _spelling(value, key)
            if value is not None and (key in RANGES or key == "decimals"):
                written = _spelling(raw, key)
            if isinstance(written, Unread):
                value = written
        if isinstance(value, Unread):
            unread.append(value)
            value = None
            written = ""
        if key in out and out[key] is not None and out[key] != "" and value is not None and value != "" and out[key] != value:
            clashes.append(key)
        if key not in out or out[key] is None or out[key] == "":
            out[key] = value
            spelling[key] = written
    return ReadRow(out, spelling, tuple(unread), tuple(clashes))


_CSV_LOCK = RLock()


def _header(names):
    normalized = [str.__str__(name).strip().lower() for name in names]
    named = [name for name in normalized if name]
    if len(named) != len(set(named)):
        raise InputUnreadable("CSV header names a column more than once (" +
                              ", ".join(dict.fromkeys(n for n in named if named.count(n) > 1)) + ")")
    return normalized


def read_records(rows):
    """Consume an iterable exactly once, including DictReader's overflow/short rows."""
    with _CSV_LOCK:
        old_limit = csv.field_size_limit()
        csv.field_size_limit(max(old_limit, 2**31 - 1))
        try:
            if isinstance(rows, csv.DictReader):
                if rows.restkey is not None or rows.restval is not None:
                    raise InputUnreadable("pass a DictReader with the default restkey/restval, or the path / bytes")
                if rows.fieldnames is None:
                    return []
                names = _header(rows.fieldnames)
                out = []
                # DictReader's dict would overwrite repeated empty headers. Inspect the underlying
                # cells first, retaining all of them and the original row width.
                for cells in rows.reader:
                    rows.line_num = rows.reader.line_num
                    if not cells:
                        continue  # csv.DictReader also skips physical blank lines.
                    errors = []
                    if len(cells) > len(names):
                        errors.append(Unread("<overflow>", cells[len(names):], "overflow_cell"))
                    if len(cells) < len(names):
                        errors.append(Unread(names[len(cells)] or "<unnamed>", None, "short_row"))
                    row = {}
                    for name, cell in zip(names, cells):
                        if name:
                            row[name] = cell
                        elif cell != "":
                            errors.append(Unread("<unnamed>", cell, "unnamed_column"))
                    admitted = _read_record(row)
                    out.append(ReadRow(admitted.cells, admitted.spelling,
                                       admitted.unread + tuple(errors), admitted.clashes))
                return out
            return [row if isinstance(row, ReadRow) else _read_record(row) for row in rows]
        except csv.Error as exc:
            raise InputUnreadable(str(exc)) from exc
        finally:
            csv.field_size_limit(old_limit)


def read_csv_table(path_or_bytes):
    """UTF-8, comma CSV. Syntax/encoding/header errors are file-level failures."""
    if isinstance(path_or_bytes, bytes):
        data = path_or_bytes
    elif isinstance(path_or_bytes, (str, Path)):
        data = Path(path_or_bytes).read_bytes()
    else:
        raise InputUnreadable("expected a path or CSV bytes")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError as exc:
        raise InputUnreadable("CSV must be UTF-8") from exc
    return read_records(csv.DictReader(io.StringIO(text, newline=""), delimiter=",", strict=True))


# Query arguments share the cell grammar, but required values cannot be empty.
def require(value):
    if isinstance(value, Unread):
        hint = ""
        if value.reason == "bad_side":
            hint = " (side must be 'buy' or 'sell')"
        elif value.reason == "bad_number":
            hint = " (must be a number: finite plain decimal)"
        elif value.reason == "bad_type" and value.column in ARGUMENT_RANGES:
            hint = " (must be a number: int, float or Decimal; not bool)"
        elif value.reason == "unknown_registry":
            from . import DATA_DIR
            hint = " (unknown registry; choose " + ", ".join(_registry_prefixes(DATA_DIR)) + ")"
        elif value.reason == "out_of_range" and value.column in ARGUMENT_RANGES:
            lo, hi, lo_open = ARGUMENT_RANGES[value.column]
            if lo_open:
                hint = f" (must be greater than {lo} and at most {hi})"
            elif not lo_open:
                hint = f" (must be at least {lo} and at most {hi})"
            else:
                raise AssertionError("invalid range boundary")
        elif value.column in ("date", "trade_date", "as_of", "start", "end") or value.reason == "bad_date":
            hint = " (expected ISO date 'YYYY-MM-DD')"
            text = value.raw.strip("'\"")
            match = re.fullmatch(r"([0-9]{4})([-/.]?)([0-9]{1,2})\2([0-9]{1,2})", text)
            if match is not None and (match[2] or len(text) == 8):
                try:
                    day = dt.date(int(match[1]), int(match[3]), int(match[4]))
                    hint += f" — did you mean '{day.isoformat()}'?"
                except ValueError:
                    pass  # Optional diagnostic suggestion; no value is admitted.
        message = f"{value.column}: {value.reason}{hint}; raw={value.raw}"
        raise ValueError(message)
    return value


@lru_cache(maxsize=8192)
def _argument_date_text(text, column):
    return read_trade_date(text, column, query=True)


def read_argument_date(x, column="date", optional=False):
    if x is None and optional:
        return None
    if isinstance(x, str):
        result = _argument_date_text(str.__str__(x), column)
    elif issubclass(type(x), dt.date):
        result = read_trade_date(x, column, query=True)
    elif x is None:
        return Unread(column, x, "bad_date")
    else:
        return _bad_type(column, x)
    if result is None:
        return Unread(column, x, "bad_date")
    return result


def read_argument_bool(x, column="strict"):
    if type(x) is bool:
        return x
    return _bad_type(column, x)


ARGUMENT_RANGES = dict(RANGES, turnover=(0, 10**15, False), amount=(0, 10**15, False),
                       par_value=(0, 10**13, True), x=(-10**15, 10**15, False),
                       band_tolerance_pct=(0, 10**13, False))


def read_argument_number(x, column):
    original = _base_value(x, (str, int, float, Decimal), column)
    if isinstance(original, Unread):
        return original
    digits = 16 if column in ("amount", "turnover", "x") else 12
    value = read_decimal(original, *ARGUMENT_RANGES[column], column=column, integer_digits=digits)
    if isinstance(value, Unread):
        return value
    if value is None:
        return Unread(column, x, "missing")
    # Calculators retain their historical float arithmetic after admission.
    number = float(value)
    if value != 0 and number == 0:
        return Unread(column, x, "out_of_range")  # Never silently underflow an admitted Decimal to zero.
    if column == "band_tolerance_pct":
        return number  # Report options historically spell tolerance as a float.
    if type(original) is int:
        return original  # Preserve zero-rate fee amount's historical integer JSON spelling.
    return number


@lru_cache(maxsize=None)
def _registry_prefixes(data_dir):
    # Like the loaded registries, inventory is cached per dataset; scopes.cache_clear resets both.
    from . import registry
    return registry.prefixes(data_dir)


def read_argument(x, column, *, optional=False):
    if x is None and optional:
        return None
    if column in ("date", "trade_date", "as_of", "start", "end"):
        return read_argument_date(x, column)
    if column in ("strict", "require_tracked", "short", "tick", "per_row", "assume_seasoned", "assume_not_st", "intervals"):
        return read_argument_bool(x, column)
    if column in ARGUMENT_RANGES:
        return read_argument_number(x, column)
    if column == "context":
        return read_context_mapping(x)
    if column == "side":
        value = read_side(x, column)
    elif column == "market":
        value = read_market_text(x, column)
    elif column == "market_prefix":
        from . import DATA_DIR
        registries = _registry_prefixes(DATA_DIR)
        value = read_enum(x, registries, column, "unknown_registry")
    elif column == "decimals":
        value = read_int(x, 0, 8, column)
    elif column == "top_codes":
        value = read_int(x, 0, 99999, column)
    else:
        raise AssertionError("no argument reader for " + column)
    if value is None:
        return Unread(column, x, "missing")
    return value


def argument_text(value):
    """Normalize admitted text subclasses; names keep their existing lookup semantics."""
    if isinstance(value, str):
        return str.__str__(value)
    return value


def read_rounding_decimals(raw):
    value = _base_value(raw, (int,), "decimals")
    if value is None:
        return Unread("decimals", raw, "missing")
    if isinstance(value, Unread):
        return value
    return read_int(value, -12, 12, "decimals")


def read_context_mapping(value, column="context"):
    if value is None:
        return None
    if not isinstance(value, Mapping):
        return _bad_type(column, value)
    result = {}
    for key, item in value.items():
        if not isinstance(key, str):
            return _bad_type("context key", key)
        key = str.__str__(key)
        if not key or any(c.isspace() for c in key):
            return Unread("context key", key, "bad_key")
        from . import registry
        registry.context_key(key)  # Unknown keys are parameter errors, including at CLI/MCP boundaries.
        result[key] = item
    return result


def read_cli_context(text):
    """Only parse CLI transport syntax; existing context semantics remain unchanged."""
    out = {}
    for item in text.split(","):
        key, eq, value = item.partition("=")
        if not eq or not key or not value or key in out:
            raise ValueError("context: expected unique key=value pairs")
        require(read_context_mapping({key: value}))
        if value.lower() in ("true", "false"):
            out[key] = require(read_bool(value, key))
        elif re.fullmatch(r"-?[0-9]+", value):
            out[key] = require(read_int(value, 1 if key in _context_specs() and _context_specs()[key][0] == "int" else 0, 99999, key))
        else:
            out[key] = value  # Context enum/string; resolve retains its existing unknown-key handling.
    return out


@lru_cache(maxsize=256)
def market_selection(admitted):
    """Turn an already-admitted market spelling into its semantic value.

    This reader-owned conversion is also used for MICs supplied by the registry;
    no implementation parses market-selection text.
    """
    from .markets import Unspecified, One, Joint
    if isinstance(admitted, (Unspecified, One, Joint)):
        return admitted
    if admitted is None or admitted == "":
        return Unspecified()
    parts = admitted.split('+')
    if len(parts) == 1:
        return One(parts[0])
    if len(parts) > 1:
        return Joint(frozenset(parts))
    raise AssertionError('empty admitted market')
