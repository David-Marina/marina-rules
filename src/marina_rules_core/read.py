"""The direct fill-checking input boundary. Bad cells are values, not exceptions.

ReadRow keeps admitted values separately from their historical stamp spelling.
Only this module interprets external cells; downstream arithmetic uses values.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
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


def _safe_raw(value):
    """Diagnostics must survive even a broken user-defined repr or a huge int."""
    try:
        if _large_int(value):
            return "<int with more than 64 digits>"
        return repr(value)[:64]
    except Exception:
        return "<unrepresentable cell>"


def _cell_reader(reason, column_index, default_column):
    """Contain exceptions from cell objects, including subclasses of builtin types."""
    def decorate(fn):
        @wraps(fn)
        def read(*args, **kwargs):
            x = args[0] if args else kwargs["x"]
            column = args[column_index] if len(args) > column_index else kwargs.get("column", default_column)
            try:
                return fn(*args, **kwargs)
            except Exception:
                return Unread(column, x, reason)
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


def _object_date(x, column):
    try:
        if isinstance(x, dt.datetime):
            if x.tzinfo is not None:
                if x.utcoffset() is None:
                    return Unread(column, x, "bad_date")
                x = x.astimezone(dt.timezone(dt.timedelta(hours=8)))
            return x.date().isoformat()
        if isinstance(x, dt.date):
            return x.isoformat()
    except Exception:
        return Unread(column, x, "bad_date")
    raise TypeError("internal: expected date object")


def _calendar(t, x, column):
    try:
        return dt.date.fromisoformat(t).isoformat()
    except ValueError:
        return Unread(column, x, "bad_date")


@_cell_reader("bad_date", 1, "date")
def read_trade_date(x, column="date"):
    if isinstance(x, dt.date):
        return _object_date(x, column)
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
    if offset in ("", "+08:00", "+0800", "+08"):
        return day
    # Read the whole offset token before deciding whether trailing text is present.
    zone = re.match(r"(?:[+-][0-9]{2}(?::[0-9]{2}|[0-9]{2})?|[Zz])", offset)
    if zone is not None and zone.group() in ("+08:00", "+0800", "+08"):
        return Unread(column, x, "trailing_text")
    if offset.startswith(("+", "-", "Z", "z")):
        return Unread(column, x, "foreign_offset")
    return Unread(column, x, "trailing_text")


@_cell_reader("bad_date", 1, "list_date")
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


@_cell_reader("bad_number", 4, "number")
def read_decimal(x, lo, hi, lo_open=True, column="number"):
    if x is None:
        return None
    try:
        if isinstance(x, str):
            t = _text(x, column, "bad_number")
            if t is None or isinstance(t, Unread):
                return t
            if not re.fullmatch(r"(0|[1-9][0-9]{0,11})(\.[0-9]{1,8})?", t):
                return Unread(column, x, "bad_number")
            value = Decimal(t)
        elif isinstance(x, bool):
            return Unread(column, x, "bad_number")
        elif isinstance(x, Decimal):
            value = Decimal(x)
        elif isinstance(x, int):
            if x > hi or x < lo or (lo_open and x == lo):
                return Unread(column, x, "out_of_range")
            value = Decimal(x)
        elif isinstance(x, float):
            value = Decimal(repr(x))
        else:
            return Unread(column, x, "bad_number")
        if not value.is_finite():
            return Unread(column, x, "bad_number")
        if value > hi or value < lo or (lo_open and value == lo):
            return Unread(column, x, "out_of_range")
        return value
    except (DecimalException, ValueError, OverflowError):
        return Unread(column, x, "bad_number")


@_cell_reader("bad_integer", 3, "integer")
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


@_cell_reader("bad_bool", 1, "bool")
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


@_cell_reader("bad_code", 1, "code")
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
    from .equity import all_context_keys, context_kind, scopes, _entries
    specs = {}
    for key in all_context_keys():
        kind = context_kind(key)
        values = set()
        for scope in scopes().values():
            assertions = scope.get("asserts")
            if assertions is None or key not in assertions:
                continue
            for entry in _entries(assertions[key]):
                if "eq" in entry:
                    values.add(entry["eq"])
                for op in ("in", "not_in"):
                    if op in entry:
                        values.update(entry[op])
        if key == "fund_type":
            # The documented ordinary-fund category is the complement of the same-day types.
            values.add("other")
        specs[key] = (kind, frozenset(values))
    specs["st"] = specs["st_status"]
    return specs


def read_context(key, x):
    kind, values = _context_specs()[key]
    if kind == "bool":
        return read_bool(x, key)
    if kind == "int":
        return read_int(x, 1, 99999, key)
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


@_cell_reader("bad_text", 1, "text")
def _spelling(value, column="text"):
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip(" \t")
    if _large_int(value):
        return Unread(column, value, "out_of_range")
    if isinstance(value, Decimal) and not value.is_finite():
        return Unread(column, value, "bad_text")
    return str(value)


@_cell_reader("bad_cell", 1, "cell")
def _read_cell(raw, key, unsupported):
    if isinstance(raw, Unread):
        return raw
    elif key == "code" and unsupported:
        # Display only: unsupported markets/scopes never interpret this as an A-share code.
        return _spelling(raw, key)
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
    from . import market_prefix_for, scopes
    unsupported = False
    for key, raw in row.items():
        if isinstance(key, str) and key.strip().lower() == "market":
            market = read_market_text(raw)
            if not isinstance(market, Unread) and market_prefix_for(market) != "cn":
                unsupported = True
        if isinstance(key, str) and key.strip().lower() == "scope":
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
        key = key.strip().lower()
        if not key:
            if raw is not None and not (type(raw) is str and raw == ""):
                unread.append(Unread("<unnamed>", raw, "unnamed_column"))
            continue
        value = _read_cell(raw, key, unsupported)
        written = None
        if not isinstance(value, Unread):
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
    normalized = [name.strip().lower() for name in names]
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
