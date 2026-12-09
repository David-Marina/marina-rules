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
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, DecimalException
from functools import lru_cache, wraps
from pathlib import Path
from threading import RLock
from types import MappingProxyType


# Unicode White_Space, deliberately excluding information separators U+001C–001F.
UNICODE_WHITE_SPACE = "\u0009\u000a\u000b\u000c\u000d\u0020\u0085\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
# Header identity, unnamed-column detection and context-key rejection retain the historical set.
# These are structural classifications, not adapter cell conversions.
_REJECT_SPACE = UNICODE_WHITE_SPACE + "\x1c\x1d\x1e\x1f"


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
    if issubclass(cls, dt.datetime):
        zone = dt.datetime.tzinfo.__get__(value)
        from zoneinfo import ZoneInfo
        if zone is None or type(zone) in (dt.timezone, ZoneInfo):
            plain = dt.datetime(dt.date.year.__get__(value), dt.date.month.__get__(value),
                                dt.date.day.__get__(value), dt.datetime.hour.__get__(value),
                                dt.datetime.minute.__get__(value), dt.datetime.second.__get__(value),
                                dt.datetime.microsecond.__get__(value), tzinfo=zone,
                                fold=dt.datetime.fold.__get__(value))
            return plain.isoformat()[:64]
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
        return dt.date(int(t[:4]), int(t[5:7]), int(t[8:10])).isoformat()
    except ValueError:
        return Unread(column, x, "bad_date")


@_cell_reader("bad_date", 1, "date", (str, dt.date, dt.datetime))
def read_trade_date(x, column="date", *, query=False, complete=False):
    if isinstance(x, dt.date):
        if complete and isinstance(x, dt.datetime):
            day = _object_date(x, column, query=query)
            if isinstance(day, Unread):
                return day
            value = dt.datetime(dt.date.year.__get__(x), dt.date.month.__get__(x), dt.date.day.__get__(x),
                                dt.datetime.hour.__get__(x), dt.datetime.minute.__get__(x),
                                dt.datetime.second.__get__(x), dt.datetime.microsecond.__get__(x),
                                tzinfo=dt.datetime.tzinfo.__get__(x), fold=dt.datetime.fold.__get__(x))
            zone = dt.timezone(dt.timedelta(hours=8))
            value = value.replace(tzinfo=zone) if value.tzinfo is None else value.astimezone(zone)
            return value.isoformat(timespec='microseconds')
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
        if complete:
            seconds = '00' if ss is None else ss
            micros = '000000' if fraction is None else fraction.ljust(6, '0')
            return f'{day}T{hh}:{mm}:{seconds}.{micros}+08:00'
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
def read_code(x, column="code", *, allow_aliases=False):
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
    from . import registry
    for token in (m.group(1), m.group(3)):
        if not allow_aliases and token is not None and registry.alias(token.upper()) != token.upper():
            return Unread(column, x, 'exchange_alias_requires_adapter')
    return t   # Keep legacy diagnostic spelling; canonical_cell folds MIC affixes.


def exchange_alias_remedy(raw):
    """Suggest a code spelling from a bounded Unread repr; never admit a cell."""
    from ast import literal_eval
    from . import registry
    try:
        text = literal_eval(raw)
    except (ValueError, SyntaxError):
        return None  # truncated or non-text diagnostic: only a general remedy is justified
    if not isinstance(text, str):
        return None
    match = re.fullmatch(r"(?:([A-Za-z]+)[.:]?)?([0-9]{6})(?:\.([A-Za-z]+))?",
                         text.strip(' \t'))
    if match is None or not (match.group(1) or match.group(3)):
        return None
    prefix, digits, suffix = match.groups()
    resolved = []
    unknown = []
    for token in (prefix, suffix):
        if token is None:
            continue
        try:
            resolved.append(registry.alias(token.upper()))
        except registry.RegistryGap:
            unknown.append(token)
    if unknown:
        return (f'nickname {", ".join(dict.fromkeys(unknown))!r} is not in the registry alias table; '
                f'write {digits} with market=<MIC> or {digits}.<MIC> using the correct MIC, '
                'or convert with marina-rules adapt')
    if len(resolved) == 2:
        if resolved[0] != resolved[1]:
            return ('the code names two exchanges: prefix and suffix disagree; '
                    'check the source and specify one exchange only')
        return ('the code names one exchange twice: prefix and suffix repeat; '
                'check the source and specify the exchange once')
    if len(resolved) == 1:
        mic = resolved[0]
        return f'write {digits} with market={mic}, write {digits}.{mic}, or convert with marina-rules adapt'
    raise AssertionError('unclassified exchange affixes')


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
            for key in registry.context_names()}


def read_context(key, x):
    kind, values = _context_specs()[key]
    if kind == "bool":
        return read_bool(x, key)
    if kind == "int":
        from . import registry
        info = registry.context_key(key)
        return read_int(x, info.minimum, info.maximum, key)
    if kind == "str":
        if not values:
            value = _text(x, key, 'bad_text')
            if isinstance(value, str) and any(c in value for c in '\x1c\x1d\x1e\x1f'):
                return Unread(key, x, 'bad_text')
            return value
        return read_enum(x, values, key)
    raise AssertionError("unhandled context type: " + kind)


RANGES = {"price": (0, 10**7, True), "prev_close": (0, 10**7, True),
          "day_high": (0, 10**7, True), "day_low": (0, 10**7, True),
          "turnover": (0, 10**13, True), "fee": (0, 10**11, False)}
READERS = {"date": read_trade_date, "list_date": read_plain_date, "code": read_code,
           "side": read_side, "market": read_market_text}

STANDARD_FIELDS = ('date', 'code', 'side', 'price', 'prev_close', 'market', 'scope',
                   'fee', 'turnover', 'day_high', 'day_low', 'list_date', 'decimals', 'row_error')


@lru_cache(maxsize=None)
def standard_columns():
    from . import registry
    return STANDARD_FIELDS + tuple(sorted(set(registry.context_names()) - set(STANDARD_FIELDS)))


@lru_cache(maxsize=2048)
def column_signature(name):
    """ASCII case fold; remove whitespace, '-' and '_'; remove one trailing s."""
    folded = name.translate(str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'))
    compact = ''.join(c for c in folded if c not in _REJECT_SPACE and c not in '-_')
    return compact[:-1] if compact.endswith('s') else compact


@lru_cache(maxsize=2048)
def _column_name(name):
    # Preserve the established header aliases, but retain every unknown name verbatim.
    normalized = str.__str__(name).strip(_REJECT_SPACE).lower()
    if normalized in standard_columns() or normalized == '':
        return normalized
    return str.__str__(name)


_context_cache_clear = _context_specs.cache_clear


def _clear_context_views():
    _context_cache_clear()
    standard_columns.cache_clear()
    _column_name.cache_clear()


_context_specs.cache_clear = _clear_context_views


def export_row_error(existing, reasons):
    """Combine an existing diagnostic with unique reader reason codes in lexical order."""
    suffix = '; '.join(sorted(set(reasons)))
    if not suffix:
        return existing
    return suffix if existing is None or existing == '' else existing + '; ' + suffix


@dataclass(frozen=True)
class Table(Sequence):
    """Immutable reader result. Every ReadRow retains its table's provenance.

    Iteration, indexing, slices, copies and serialization preserve provenance;
    mixed direct/adapted rows are refused. adapt -o (write and reread),
    to_records(), and [dict(r) for r in table] explicitly produce direct input.
    Both record exports are plain records re-read through the entire gate.
    A refused row exports row_error; nothing else is promised about how a refused cell is written.
    Every refusal contributes to row_error: unique reason codes sorted lexically,
    joined by "; ", appended to existing row_error with "; ". Re-reading refuses
    the row with ROW_INVALID. No export removes a reader refusal. Both exports
    preserve the full canonical trade timestamp used by the fingerprint; clean
    direct tables retain the same stamp string. Stamps concern the exported rows.
    Hand-constructed rows/tables, rather than reader results, are outside what
    a stamp vouches for. Provenance must be supplied explicitly at construction.
    """
    header: tuple
    rows: tuple
    provenance: str
    adapter_report_json: str = None
    export_rows_json: str = None

    def __post_init__(self):
        object.__setattr__(self, 'header', tuple(self.header))
        object.__setattr__(self, 'rows', tuple(self.rows))
        if self.provenance not in ('direct', 'adapted'):
            raise ValueError('unknown table provenance')
        if not all(isinstance(row, ReadRow) for row in self.rows):
            raise TypeError('Table requires read cells')
        _header(self.header)
        if any(row.provenance != self.provenance for row in self.rows):
            raise ValueError('mixed row/table provenance')
        names = set(self.header)
        if any(not names.issuperset(row.cells) for row in self.rows):
            raise InputUnreadable('table header omits read columns')

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        if isinstance(index, slice):
            import json
            exports = None if self.export_rows_json is None else json.dumps(
                json.loads(self.export_rows_json)[index], ensure_ascii=False)
            return Table(self.header, self.rows[index], self.provenance,
                         self.adapter_report_json, exports)
        return self.rows[index]

    def to_records(self):
        """Independent writable export records; converting explicitly discards provenance."""
        if self.export_rows_json is not None:
            import json
            records = json.loads(self.export_rows_json)
        else:
            # Keep admitted numeric objects by value: their precision can exceed
            # the text grammar. The mapping also retains Unread and full times.
            records = [{k: row[k] if k in row else '' for k in self.header} for row in self.rows]
        for row, record in zip(self.rows, records):
            if row._export_row_error() is not None:
                record['row_error'] = row._export_row_error()
        return records

    @property
    def columns_not_interpreted(self):
        return tuple(sorted(set(self.header) - set(standard_columns())))

    @property
    def ambiguous_columns(self):
        from .adapt import column_aliases
        known = {}
        for name, targets in column_aliases().items():
            known.setdefault(column_signature(name), set()).update(targets)
        for name in standard_columns():
            known.setdefault(column_signature(name), set()).add(name)
        return tuple((name, known[column_signature(name)]) for name in self.columns_not_interpreted
                     if column_signature(name) in known)


@dataclass(frozen=True)
class ReadRow(Mapping):
    """Immutable admitted cells, diagnostic spelling, timestamp and required provenance.

    Rows constructed by hand rather than by the readers are outside what a
    stamp vouches for; use read_records/read_csv_table for checked input.
    """
    cells: Mapping
    spelling: Mapping
    unread: tuple
    clashes: tuple
    trade_time: str
    raw_unknown: Mapping
    provenance: str

    def __post_init__(self):
        if self.provenance not in ('direct', 'adapted'):
            raise ValueError('unknown row provenance')
        object.__setattr__(self, "cells", MappingProxyType(dict(self.cells)))
        object.__setattr__(self, "spelling", MappingProxyType(dict(self.spelling)))
        object.__setattr__(self, "unread", tuple(self.unread))
        object.__setattr__(self, "clashes", tuple(self.clashes))
        unknown = {} if self.raw_unknown is None else dict(self.raw_unknown)
        object.__setattr__(self, 'raw_unknown', MappingProxyType(unknown))

    def __reduce__(self):
        return (ReadRow, (dict(self.cells), dict(self.spelling), self.unread,
                          self.clashes, self.trade_time, dict(self.raw_unknown), self.provenance))

    def _export_row_error(self):
        """One diagnostic for every export of a refused row, including named cells."""
        reasons = sorted({u.reason for u in self.unread})
        if not reasons:
            return None
        existing = self.cells.get('row_error')
        for refused in self.unread:
            if refused.column == 'row_error':
                existing = refused.raw
        return export_row_error(existing, reasons)

    def __getitem__(self, key):
        if key == 'row_error' and self._export_row_error() is not None:
            return self._export_row_error()
        value = self.cells[key]  # raise KeyError for absent columns
        for refused in self.unread:
            if refused.column == key:
                return refused  # dict(row) must not turn a refused cell into an empty one
        if key == 'date' and value is not None:
            return self.trade_time
        return self.raw_unknown[key] if key in self.raw_unknown else value

    def __iter__(self):
        yield from self.cells
        if 'row_error' not in self.cells and self._export_row_error() is not None:
            yield 'row_error'

    def __len__(self):
        return len(self.cells) + int('row_error' not in self.cells and self._export_row_error() is not None)


@_cell_reader("bad_text", 1, "text", (str, int, float, Decimal, bool, dt.date, dt.datetime))
def _spelling(value, column="text"):
    if value is None:
        return ""
    if isinstance(value, str):
        try:
            value.encode('utf-8')
        except UnicodeEncodeError:
            return Unread(column, value, 'bad_text')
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
def _read_cell(raw, key, unsupported, *, adapted=False):
    if isinstance(raw, Unread):
        return raw
    elif key == "code" and unsupported:
        return read_unsupported_code(raw, key)
    elif key == 'code':
        return read_code(raw, key, allow_aliases=adapted)
    elif isinstance(raw, str) and len(raw) > 4096:
        return Unread(key, raw, "cell_too_long")
    elif key in RANGES and isinstance(raw, Decimal) and raw.is_finite() and raw.as_tuple().exponent < -4096:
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


def _empty_cell(raw):
    return raw is None or (type(raw) is str and raw == "") or (type(raw) is list and not raw)


def unnamed_cell(key, raw):
    """The row-structure rule for one cell of a mapping row, shared by every entry that reads rows.

    None for a cell under a column name. A cell without one is not a column of the row: the cells
    csv.DictReader puts under the key None (more cells than the header) are ``overflow_cell``, and a cell
    under a header that is empty after the reader's trim is ``unnamed_column``. Either returns a tuple of
    the reasons it makes, empty when the cell itself is empty: under None, None, an empty string or an
    empty list (csv.DictReader's overflow list); under an unnamed header, only None or an empty string."""
    if key is None:
        return () if _empty_cell(raw) else (Unread("<overflow>", raw, "overflow_cell"),)
    if isinstance(key, str) and not str.__str__(key).strip(_REJECT_SPACE):
        return () if raw is None or (type(raw) is str and raw == "") else (Unread("<unnamed>", raw, "unnamed_column"),)
    return None


def _read_record(row, *, adapted=False):
    if not isinstance(row, Mapping):
        raise InputUnreadable("each row must be a mapping")
    out, spelling, unread, clashes, unknown = {}, {}, [], [], {}
    trade_time = ''
    _header([key for key in row if key is not None])
    # Determine whether the checker covers the row before applying its A-share code grammar.
    from . import _market_prefix_for_impl as market_prefix_for, _scopes_impl as scopes
    unsupported = False
    for key, raw in row.items():
        if isinstance(key, str) and str.__str__(key).strip(_REJECT_SPACE).lower() == "market":
            market = read_market_text(raw)
            if not isinstance(market, Unread) and market_prefix_for(market) != "cn":
                unsupported = True
        if isinstance(key, str) and str.__str__(key).strip(_REJECT_SPACE).lower() == "scope":
            scope = _text(raw, "scope", "bad_enum")
            if isinstance(scope, str) and (scope in scopes("hk") or scope in scopes("us")):
                unsupported = True
    for key, raw in row.items():
        structural = unnamed_cell(key, raw)
        if structural is not None:
            unread.extend(structural)
            continue
        if not isinstance(key, str):
            raise InputUnreadable("column names must be strings")
        key = _column_name(key)
        if key not in standard_columns():
            # Unknown text is opaque. It enters only the fingerprint, never rule evaluation.
            if isinstance(raw, str):
                try:
                    str.encode(raw, 'utf-8')
                except UnicodeEncodeError:
                    unread.append(Unread(key, raw, 'bad_text'))
                else:
                    unknown[key] = str.__str__(raw)
            elif raw is None:
                unknown[key] = ''
            elif type(raw) in (int, float, bool, Decimal, dt.date, dt.datetime):
                value = read_trade_date(raw, key, complete=True) if type(raw) is dt.datetime else _spelling(raw, key)
                if isinstance(value, Unread):
                    unread.append(value)
                else:
                    unknown[key] = value
            else:
                unread.append(_bad_type(key, raw))
            out[key], spelling[key] = None, ""
            continue
        if key == 'date':
            value = read_trade_date(raw, key, complete=True)
            if isinstance(value, str):
                trade_time = value
                value = value[:10]
        else:
            value = read_unsupported_code(raw, key) if key == "code" and unsupported else _read_cell(raw, key, unsupported, adapted=adapted)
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
    return ReadRow(out, spelling, tuple(unread), tuple(clashes), trade_time, unknown,
                   'adapted' if adapted else 'direct')


_CSV_LOCK = RLock()


def _header(names):
    if not all(isinstance(name, str) for name in names):
        raise InputUnreadable('column names must be strings')
    try:
        for name in names:
            str.encode(name, 'utf-8')
    except UnicodeEncodeError as exc:
        raise InputUnreadable('column names must be UTF-8-encodable') from exc
    normalized = [_column_name(name) for name in names]
    named = [column_signature(name) for name in normalized if name]
    if len(named) != len(set(named)):
        raise InputUnreadable("CSV header names a column more than once (" +
                              ", ".join(dict.fromkeys(n for n in named if named.count(n) > 1)) + ")")
    return normalized


def read_records(rows, *, provenance=None, header=None):
    """Consume an iterable exactly once, including DictReader's overflow/short rows."""
    if isinstance(rows, Table):
        if provenance is not None and provenance != rows.provenance:
            raise ValueError('mixed row/table provenance')
        return rows
    if provenance not in (None, 'direct', 'adapted'):
        raise ValueError('unknown table provenance')
    with _CSV_LOCK:
        old_limit = csv.field_size_limit()
        csv.field_size_limit(max(old_limit, 2**31 - 1))
        try:
            if isinstance(rows, csv.DictReader):
                provenance = 'direct' if provenance is None else provenance
                names, records = dictreader_structure(rows)
                out = []
                for row, errors in records:
                    admitted = _read_record(row, adapted=provenance == 'adapted')
                    out.append(ReadRow(admitted.cells, admitted.spelling,
                                       admitted.unread + tuple(errors), admitted.clashes,
                                       admitted.trade_time, admitted.raw_unknown, provenance))
                return Table(tuple(n for n in names if n), tuple(out), provenance)
            out = tuple(row if isinstance(row, ReadRow) else _read_record(row, adapted=provenance == 'adapted') for row in rows)
            origins = {row.provenance for row in out}
            if len(origins) > 1 or provenance is not None and origins - {provenance}:
                raise ValueError('mixed row/table provenance')
            if provenance is None:
                provenance = next(iter(origins)) if origins else 'direct'
            names = tuple(dict.fromkeys(k for row in out for k in row)) if header is None else tuple(n for n in _header(header) if n)
            _header(names)
            # A clean row carries even empty declared columns, so mapping export
            # (including a slice) retains the complete fingerprinted header.
            # Keep refused rows untouched: missing cells are non-keyed refusals.
            out = tuple(ReadRow(dict.fromkeys(names) | dict(row.cells),
                                dict.fromkeys(names, '') | dict(row.spelling),
                                row.unread, row.clashes, row.trade_time, row.raw_unknown,
                                provenance)
                        if not row.unread and set(names) - set(row.cells) else row for row in out)
            return Table(names, out, provenance)
        except csv.Error as exc:
            raise InputUnreadable('CSV contains NUL byte' if 'NUL' in str(exc) else str(exc)) from exc
        finally:
            csv.field_size_limit(old_limit)


def reject_csv_nul(data):
    raw = data.encode('utf-8') if isinstance(data, str) else data
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')) or (
            len(raw) >= 8 and any(all(raw[i] == 0 for i in range(offset, min(len(raw), 64), 2))
                                 for offset in (0, 1))):
        raise InputUnreadable("CSV is not UTF-8 (UTF-16?); export as UTF-8")
    if b'\x00' in raw:
        raise InputUnreadable("CSV contains NUL byte")


def csv_structure(reader, *, duplicate_columns=None):
    """Shared structural admission, retaining raw cells and row-width diagnostics."""
    if reader.fieldnames is None:
        return [], []
    reject_csv_nul(''.join(reader.fieldnames))
    names = reader.fieldnames
    duplicates = {}
    for name, count in (duplicate_columns or {}).items():
        positions = [i for i, value in enumerate(names) if value == name]
        if len(positions) == count:
            duplicates[name] = positions
    omitted = {i for positions in duplicates.values() for i in positions[1:]}
    admitted_names = [n for i, n in enumerate(names) if i not in omitted]
    _header(admitted_names)
    if len(names) == 1 and ('\t' in names[0] or ';' in names[0]):
        hint = ('the header contains tabs; use adapt --delimiter tab or marina-check --format NAME --delimiter tab'
                if '\t' in names[0] else 'the header contains semicolons; convert the file to comma-delimited CSV first')
        raise InputUnreadable('comma-delimited CSV required; ' + hint)
    records = []
    for cells in reader.reader:
        reject_csv_nul(''.join(cells))
        reader.line_num = reader.reader.line_num
        if not cells:
            continue
        errors = []
        if len(cells) > len(names):
            errors.append(Unread('<overflow>', cells[len(names):], 'overflow_cell'))
        if len(cells) < len(names):
            errors.append(Unread(names[len(cells)] or '<unnamed>', None, 'short_row'))
        for name, positions in duplicates.items():
            if any(i >= len(cells) for i in positions) or any(cells[i] != cells[positions[0]] for i in positions[1:]):
                errors.append(Unread(name, None, 'duplicate_datetime_disagrees'))
        row = {}
        for index, (name, cell) in enumerate(zip(names, cells)):
            if index in omitted:
                continue
            structural = unnamed_cell(name, cell)
            if structural is None:
                row[name] = cell
            else:
                errors.extend(structural)
        records.append((row, errors))
    return _header(admitted_names), records


def dictreader_structure(reader, *, duplicate_columns=None):
    """``csv_structure`` for a csv.DictReader handed in by a caller: it is read from its underlying rows, so short
    and long rows keep their width. Only the default restkey/restval are accepted; other values change what a
    row says."""
    if reader.restkey is not None or reader.restval is not None:
        raise InputUnreadable("pass a DictReader with the default restkey/restval, or the path / bytes")
    with _CSV_LOCK:
        old_limit = csv.field_size_limit()
        csv.field_size_limit(max(old_limit, 2**31 - 1))
        try:
            return csv_structure(reader, duplicate_columns=duplicate_columns)
        except csv.Error as exc:
            raise InputUnreadable('CSV contains NUL byte' if 'NUL' in str(exc) else str(exc)) from exc
        finally:
            csv.field_size_limit(old_limit)


def read_csv_source(path_or_bytes, *, encoding='utf-8', delimiter='comma'):
    """Explicit CSV transport (default UTF-8 comma), sharing syntax and header policy."""
    if isinstance(path_or_bytes, bytes):
        data = path_or_bytes
    elif isinstance(path_or_bytes, (str, Path)):
        data = Path(path_or_bytes).read_bytes()
    else:
        raise InputUnreadable("expected a path or CSV bytes")
    if encoding not in ('utf-8', 'gb18030'):
        raise InputUnreadable('encoding must be utf-8 or gb18030')
    if delimiter not in ('comma', 'tab'):
        raise InputUnreadable('delimiter must be comma or tab')
    reject_csv_nul(data)
    try:
        text = data.decode('utf-8-sig' if encoding == 'utf-8' else encoding)
    except UnicodeError as exc:
        raise InputUnreadable('CSV must be UTF-8; convert to UTF-8 first, or use adapt --encoding gb18030'
                              if encoding == 'utf-8' else 'CSV cannot be decoded as gb18030') from exc
    if encoding == 'gb18030' and text.startswith('\ufeff'):
        text = text[1:]
    return csv.DictReader(io.StringIO(text, newline=''), delimiter=',' if delimiter == 'comma' else '\t', strict=True)


def read_csv_table(path_or_bytes):
    """UTF-8, comma CSV. Syntax/encoding/header errors are file-level failures."""
    return read_records(read_csv_source(path_or_bytes))


def canonical_cell(row, name):
    if name in row.raw_unknown:
        return row.raw_unknown[name]
    value = row.get(name)
    if value is None:
        return ''
    if name == 'date':
        return row.trade_time
    if isinstance(value, Decimal):
        if value == 0:
            return '0'
        # Exact normalize-and-format, independent of the arithmetic context's precision.
        # Decimal.normalize() under the checker's precision would round long Python inputs.
        plain = format(value, 'f')
        return plain.rstrip('0').rstrip('.') if '.' in plain else plain
    if type(value) is bool:
        return 'true' if value else 'false'
    if type(value) is int:
        return str(value)
    if isinstance(value, str):
        if name == 'market':
            return '+'.join(sorted(value.split('+')))
        if name == 'code':
            return value.upper()
        return value
    raise TypeError('internal: unsupported canonical cell')


def escape_cell(text):
    return text.replace('\\', '\\\\').replace('\t', '\\t').replace('\n', '\\n').replace('\r', '\\r')


def canonical_table_bytes(table):
    if not isinstance(table, Table):
        raise TypeError('expected a read Table')
    known = standard_columns()
    header = tuple(k for k in known if k in table.header) + tuple(sorted(
        set(table.header) - set(known), key=lambda k: k.encode('utf-8')))
    lines = ['\t'.join(escape_cell(k) for k in header)]
    for row in table:
        if row.unread:
            raise ValueError('cannot fingerprint unread cells')
        lines.append('\t'.join(escape_cell(canonical_cell(row, k)) for k in header))
    return ('\n'.join(lines) + '\n').encode('utf-8')


# The single options table also declares which options relax a check.
CHECK_OPTIONS = {
    'strict': (False, None, 'checking'), 'tick': (True, False, 'checking'),
    'band_tolerance_pct': (0.0, 'positive', 'checking'),
    'per_row': (False, None, 'display'), 'assume_seasoned': (False, True, 'checking'),
    'top_codes': (20, None, 'display'), 'assume_not_st': (False, True, 'checking'),
}


@dataclass(frozen=True)
class CheckOptions:
    values: Mapping

    def __post_init__(self):
        if set(self.values) != set(CHECK_OPTIONS):
            raise TypeError('incomplete check options')
        object.__setattr__(self, 'values', MappingProxyType(dict(self.values)))

    def canonical_json(self):
        """Only checking options; numeric JSON tokens are normalized decimals."""
        import json
        fields = []
        for key in sorted(CHECK_OPTIONS):
            role = CHECK_OPTIONS[key][2]
            if role == 'display':
                continue
            if role != 'checking':
                raise AssertionError('unknown option role')
            value = self.values[key]
            if type(value) is bool:
                token = 'true' if value else 'false'
            elif type(value) in (int, float):
                number = Decimal(str(value))
                token = '0' if number == 0 else format(number.normalize(), 'f')
            else:
                raise TypeError('unread option value')
            fields.append(json.dumps(key) + ':' + token)
        return '{' + ','.join(fields) + '}'

    def relaxing(self, decimals_override):
        reasons = []
        for key, (_, rule, _) in CHECK_OPTIONS.items():
            value = self.values[key]
            if rule is None:
                continue
            elif type(rule) is bool:
                if value is rule:
                    reasons.append(key)
            elif rule == 'positive':
                if value > 0:
                    reasons.append(key)
            else:
                raise AssertionError('unknown relaxation rule')
        if decimals_override:
            reasons.append('decimals_override')
        return reasons


def read_check_options(**kwargs):
    if set(kwargs) - set(CHECK_OPTIONS):
        raise ValueError('unknown check options')
    return CheckOptions({key: require(_read_check_option(kwargs[key] if key in kwargs else default, key))
                         for key, (default, _, _) in CHECK_OPTIONS.items()})


def _read_check_option(value, key):
    # Checker-only options: do not broaden query/calculator input grammars.
    if key not in ('band_tolerance_pct', 'top_codes'):
        return read_argument(value, key, optional=False)
    raw = _base_value(value, (str, int, float, Decimal), key)
    if isinstance(raw, Unread):
        return raw
    if raw is None:
        return Unread(key, value, 'missing')
    if _large_int(raw):
        return Unread(key, value, 'out_of_range')
    # Text uses the cell readers' grammar; numeric objects are read by value.
    if isinstance(raw, str) and key == 'top_codes':
        value_read = read_int(raw, 0, 99999, column=key)
        return Unread(key, value, 'missing') if value_read is None else value_read
    number = read_decimal(raw, 0, 99999 if key == 'top_codes' else 10**13,
                          lo_open=False, column=key)
    if isinstance(number, Unread):
        return number
    if number is None:
        return Unread(key, value, 'missing')
    maximum = 99999 if key == 'top_codes' else 10**13
    if not number.is_finite() or number < 0 or number > maximum:
        return Unread(key, value, 'out_of_range')
    if key == 'top_codes':
        if number != number.to_integral_value():
            return Unread(key, value, 'bad_integer')
        return int(number)
    converted = float(number)
    if number != 0 and converted == 0:
        return Unread(key, value, 'out_of_range')
    return 0.0 if number == 0 else converted


# Query arguments share the cell grammar, but required values cannot be empty.
def require(value):
    if isinstance(value, Unread):
        hint = ""
        if value.column in ('band_tolerance_pct', 'top_codes') and value.reason in ('bad_number', 'bad_integer'):
            grammar = 'unsigned plain integer' if value.column == 'top_codes' else 'unsigned plain decimal'
            hint = f" (text must be an {grammar}; no sign, exponent, separators or leading zeros)"
        elif value.reason == 'bad_bool':
            hint = " (Python/MCP require bool; wrap numpy.bool_ with bool(x); CLI requires true or false)"
        elif value.reason == "bad_side":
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
        elif value.reason in ('bad_time', 'foreign_offset'):
            hint = " (expected a valid time with no offset or UTC+08:00)"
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


def read_argument_number(x, column, *, preserve_decimal=False):
    original = _base_value(x, (str, int, float, Decimal), column)
    if isinstance(original, Unread):
        return original
    digits = 16 if column in ("amount", "turnover", "x") else 12
    value = read_decimal(original, *ARGUMENT_RANGES[column], column=column, integer_digits=digits)
    if isinstance(value, Unread):
        return value
    if value is None:
        return Unread(column, x, "missing")
    # Admission is shared; limit prices keep the exact admitted Decimal.
    # Other calculators retain their historical numeric return types.
    number = float(value)
    if value != 0 and number == 0:
        return Unread(column, x, "out_of_range")  # Never silently underflow an admitted Decimal to zero.
    if preserve_decimal:
        return value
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


_CONTEXT_INTEGER_DIGITS = 4096
_CONTEXT_INTEGER_LIMIT = 10 ** _CONTEXT_INTEGER_DIGITS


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
        if not key or any(c in _REJECT_SPACE for c in key):
            return Unread("context key", key, "bad_key")
        from . import registry
        registry.context_key(key)  # Unknown keys are parameter errors, including at CLI/MCP boundaries.
        info = registry.context_key(key)
        if item is None:
            continue  # A null context value is an absent fact, before type validation.
        if info.type == 'bool' and type(item) is not bool:
            return Unread(key, item, 'bad_bool')
        if info.type == 'int':
            from numbers import Integral
            if isinstance(item, bool) or not isinstance(item, Integral):
                return Unread(key, item, 'bad_integer')
            item = int(item)
            if not -_CONTEXT_INTEGER_LIMIT < item < _CONTEXT_INTEGER_LIMIT:
                return Unread(key, item, 'out_of_range')
        if info.type == 'enum' and (not isinstance(item, str) or item not in info.values):
            return Unread(key, item, 'bad_enum')
        result[key] = item
    return result


def read_cli_context(text):
    """Parse context transport; boolean text is exactly true or false."""
    out = {}
    for item in text.split(","):
        key, eq, value = item.partition("=")
        if not eq or not key or not value or key in out:
            raise ValueError("context: expected unique key=value pairs")
        from . import registry
        kind = registry.context_key(key).type
        if kind == 'bool':
            if value not in ('true', 'false'):
                require(Unread(key, value, 'bad_bool'))
            out[key] = value == 'true'
        elif kind == 'int':
            if not re.fullmatch(r"-?[0-9]+", value):
                require(Unread(key, value, 'bad_integer'))
            digits = value.lstrip('-').lstrip('0') or '0'
            if len(digits) > _CONTEXT_INTEGER_DIGITS:
                require(Unread(key, value, 'out_of_range'))
            out[key] = int(digits) * (-1 if value.startswith('-') else 1)
        else:
            out[key] = value
    return require(read_context_mapping(out))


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
