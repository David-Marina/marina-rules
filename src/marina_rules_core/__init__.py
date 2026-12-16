"""Marina rules — point-in-time trading rules for financial markets, as data. This is the code (``marina-rules-core``);
import it under its usual name, ``marina_rules``, which the dataset package (``marina-rules``) provides.

    >>> import marina_rules as mr
    >>> mr.rule_at("stamp_duty_sell", "2023-08-28")
    0.0005
    >>> mr.limit_price(10.00, "chinext", "2021-03-01")
    (12.0, 8.0)
    >>> mr.citation()
    'rules: marina-rules@<data version> sha256:<16 hex> code: marina-rules-core@<code version>'

Where to start (nothing here needs the network):
  * ``mr.skill_text()`` — the usage notes shipped with the package (the path to follow, when to stop).
  * ``mr.scopes()`` / ``mr.rules_for(scope, market)`` — which scopes exist and which rule names each one has.
    Ask for a rule by the exact name listed there; a name that is absent cannot be answered.
  * ``marina_rules.contract.resolve(...)`` — one decision dict per question, never raises for data reasons.
  * ``mr.statutory_fee_floor(turnover, side, date, market)`` — stamp duty + transfer fee of one A-share fill.
  * Command line: ``python -m marina_rules`` (or ``marina-rules``) lists the subcommands.

Design rules (do not relax):
  * Lookups that find no effective record raise ``KeyError``. There are no defaults.
  * Every record carries a ``verification`` level; ``strict=True`` refuses ``unverified`` records.
  * Every source on a ``verified`` or ``single-source`` record carries ``content_sha256`` — the SHA-256
    of the document's extracted text for HTML, of the bytes for PDF/DOCX (see ``sourcehash``) — and a
    verbatim quote. Loading refuses a dataset that violates this; it is not advisory.
  * The dataset digest in ``citation()`` is computed over the data files only, so a result
    that cites it can be re-run against byte-identical rules. The tracking registries
    (``data/<prefix>/tracking.yaml``: how far the sources were checked) are not rules and are excluded.

Two packages: ``marina-rules`` (the dataset, date versions: ``VERSION`` = ``DATA_VERSION``; released whenever the data
changes, usually weekly) and this one, ``marina-rules-core`` (the code, semantic versions: ``__version__``; released
when the code changes). ``marina-rules`` depends on ``marina-rules-core`` and holds both the rule files and the module
``marina_rules``, which forwards to this one. A source checkout reads the repository's ``data/`` instead.
``citation()`` names both versions and the dataset digest.
"""
from __future__ import annotations

import hashlib
import math
import os
import re as _re
from dataclasses import dataclass
from functools import lru_cache
from .read import read_argument, read_rounding_decimals, argument_text, require, read_argument_date
from typing import Any, Iterable

import yaml

__all__ = ["rule_at", "record_at", "records", "scopes", "known_gaps", "gaps_for", "coverage", "market_prefix_for", "limit_price", "tick_size", "tick_family", "lookup_scope", "min_tick_band", "round_half_up",
           "citation", "dataset_digest", "DATA_DIR", "VERSION", "DATA_VERSION", "MIN_DATA_VERSION", "DATA_SCHEMAS",
           "DataNotInstalled", "IncompatibleData", "Record", "RuleConflict", "MarketRequired", "NotYetPublished",
           "PublicationUnknown", "ContractRequired", "parse_contract", "contract_matches", "tracked_through", "tracked_scopes",
           "tracking_registry", "tracking_state", "BeyondTracking", "rules_for", "statutory_fee_floor",
           "statutory_fee_components", "skill_text", "markets_recorded"]

__version__ = "1.2.1"            # this package, the code (marina-rules-core); semantic versioning
MIN_DATA_VERSION = "2026.12.14"  # release-date lower bound; the manifest schema must also be accepted
DATA_SCHEMAS = (1.3,)  # accepted dataset manifests (data/SCHEMA)
# The newest released marina-rules-core that reads datasets older than MIN_DATA_VERSION (checked from PyPI:
# marina-rules 2026.12.07 with marina-rules-core 1.1.0). Datasets up to 2026.12.07 accept any core below 2, so
# pinning only such a dataset installs this core, which refuses it; the error names this version as the way back.
OLDER_DATA_CORE = "1.1.0"
_RECORD_SCHEMAS = (1, 1.1, 1.2) + DATA_SCHEMAS  # unchanged records retain their historical file grammar


class DataNotInstalled(ImportError):
    """Neither a source checkout's data/ nor the marina-rules package (the dataset) is there."""


class IncompatibleData(ImportError):
    """The installed dataset and this code do not fit together; the message says which package to upgrade."""


_VERSION_RE = _re.compile(r"^(\d{4})\.(\d{2})\.(\d{2})(?:\.(\d+))?$")


def _version_key(v: str) -> tuple:
    """'2026.11.13' → (2026, 11, 13, 0); '2026.11.13.2' → (2026, 11, 13, 2). Raises ValueError for anything else."""
    m = _VERSION_RE.match(v)
    if not m:
        raise ValueError(f"not a dataset version (YYYY.MM.DD or YYYY.MM.DD.N): {v!r}")
    return tuple(_version_integer(x or "0") for x in m.groups())


def _locate_data() -> str:
    """Where the dataset is: a source checkout's data/ (this module at <root>/src/marina_rules_core, with
    <root>/pyproject.toml and <root>/data/VERSION), else the data/ directory of the installed package ``marina_rules``
    (the marina-rules distribution). The package is located, not imported: importing it imports this module. An
    installed copy is never taken for a checkout because some data/ directory happens to sit two levels up (``pip
    install --target X/lib`` beside the user's own X/data)."""
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.normpath(os.path.join(here, "..", ".."))
    checkout = os.path.join(root, "data")
    if (os.path.basename(os.path.dirname(here)) == "src" and os.path.isfile(os.path.join(root, "pyproject.toml"))
            and os.path.isfile(os.path.join(checkout, "VERSION"))):
        return checkout
    import importlib.util
    try:
        spec = importlib.util.find_spec("marina_rules")
    except (ImportError, ValueError):
        spec = None
    for d in (spec.submodule_search_locations or []) if spec is not None else []:
        if os.path.isdir(os.path.join(d, "data")):
            return os.path.join(d, "data")
    raise DataNotInstalled(
        "marina_rules: the dataset is not installed. It is the package marina-rules, which depends on this one "
        "(marina-rules-core, the code): pip install marina-rules")


_PRE_SPLIT = ("it is a marina-rules release from before the code and the data were split (2026.11.16 or earlier), "
              "which carries its own code. Upgrade the data: pip install -U marina-rules")


def _read_data_meta(data_dir: str, name: str) -> str:
    try:
        with open(os.path.join(data_dir, name), encoding="ascii") as fh:
            return fh.read().strip()
    except FileNotFoundError:
        raise IncompatibleData(f"marina_rules: the dataset in {data_dir} has no {name} file: {_PRE_SPLIT}") from None
    except (OSError, UnicodeDecodeError) as e:
        raise IncompatibleData(f"marina_rules: the dataset in {data_dir} has no readable {name} file ({e}); "
                               "reinstall it: pip install --force-reinstall marina-rules") from None


# Keep this small parser identical in the independently released data and core packages.
_VERSION_PATTERN = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
_MIN_CODE_PATTERN = _VERSION_PATTERN + r"\n"


def _version_integer(text):
    """Convert validated digits without the interpreter's large-int string limit."""
    value = 0
    for start in range(0, len(text), 9):
        chunk = text[start:start + 9]
        value = value * 10 ** len(chunk) + int(chunk)
    return value


def _parse_code_version(text, name="version", *, file=False):
    import re
    pattern = _MIN_CODE_PATTERN if file else _VERSION_PATTERN
    if not isinstance(text, str) or re.fullmatch(pattern, str.__str__(text)) is None:
        raise IncompatibleData(f"{name}: expected X.Y.Z integers" + (" and one newline" if file else ""))
    return tuple(_version_integer(part) for part in str.__str__(text).rstrip("\n").split("."))


def _check_code_version(data_dir, installed):
    from pathlib import Path
    path = Path(data_dir) / "MIN_CODE_VERSION"
    try:
        # Read bytes so universal-newline translation cannot admit CRLF.
        content = path.read_bytes().decode("ascii")
    except FileNotFoundError:
        return  # Explicit legacy case: absence means no minimum was declared.
    except (OSError, UnicodeError) as exc:
        raise IncompatibleData(f"unreadable MIN_CODE_VERSION: {exc}") from None
    minimum = _parse_code_version(content, "MIN_CODE_VERSION", file=True)
    if _parse_code_version(installed, "installed core version") < minimum:
        data_version = (Path(data_dir) / "VERSION").read_text(encoding="ascii").strip()
        raise IncompatibleData(
            f"marina-rules {data_version} needs marina-rules-core >= {content[:-1]}; installed {installed}. "
            "Run: pip install -U marina-rules-core")


def _older_data_hint(version: str) -> str:
    """The second way out for a dataset older than this code reads: keep it, and install the code it was released
    with. Only the citation of an earlier result names that exactly; without one, only a checked pairing is offered."""
    return (f" - or keep the dataset {version} and install the code it was released with: the citation of your earlier "
            f"result names it (code: marina-rules-core@X.Y.Z), pip install \"marina-rules-core==X.Y.Z\"; without a "
            f"citation, marina-rules-core {OLDER_DATA_CORE} reads datasets before {MIN_DATA_VERSION}: "
            f"pip install \"marina-rules=={version}\" \"marina-rules-core=={OLDER_DATA_CORE}\"")


def _check_data(data_dir: str) -> str:
    """The version of the dataset in ``data_dir`` after checking that this code can read it (data/VERSION is at least
    MIN_DATA_VERSION, data/SCHEMA is one of DATA_SCHEMAS). Raises IncompatibleData naming the package to upgrade."""
    _check_code_version(data_dir, __version__)
    version, schema = _read_data_meta(data_dir, "VERSION"), _read_data_meta(data_dir, "SCHEMA")
    try:
        key = _version_key(version)
    except ValueError as e:
        raise IncompatibleData(f"marina_rules: the dataset in {data_dir}: {e}") from None
    if key < _version_key(MIN_DATA_VERSION):
        raise IncompatibleData(
            f"marina_rules: marina-rules-core {__version__} needs the dataset marina-rules {MIN_DATA_VERSION} or later; "
            f"the installed dataset is {version}. Upgrade the data: pip install -U marina-rules"
            + _older_data_hint(version))
    num = float(schema) if _re.match(r"^\d+(\.\d+)?$", schema) else None
    if num is None or num not in DATA_SCHEMAS:
        newer = num is not None and num > max(DATA_SCHEMAS)
        raise IncompatibleData(
            f"marina_rules: the dataset marina-rules {version} is written in data schema {schema}; marina-rules-core "
            f"{__version__} (the code) reads schema {', '.join(str(x) for x in DATA_SCHEMAS)}. "
            + ("The data is newer than this code. Upgrade the code: pip install -U marina-rules-core" if newer else
               "The data is older than this code reads. Upgrade the data: pip install -U marina-rules"
               + _older_data_hint(version) if num in (1, 1.1, 1.2) else "Reinstall the data: pip install --force-reinstall marina-rules"))
    return version


DATA_DIR = _locate_data()
DATA_VERSION = _check_data(DATA_DIR)   # not part of dataset_digest()
VERSION = DATA_VERSION                 # the same: the version of the marina-rules package (the code is __version__)

_LEVELS = ("verified", "single-source", "unverified")
_SHA_RE = _re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class Record:
    id: str
    market: str
    scope: str
    rule: str
    value: Any
    effective_from: str
    effective_to: str | None
    verification: str
    sources: tuple
    notes: str
    file: str
    published_at: str | None = None   # official publication date of the notice (None = not located)
    recorded_at: str | None = None    # date this record entered Marina (never a proxy for "known at")
    unit: str | None = None           # for absolute values: CNY / USD / HKD; None for fractions and flags
    contracts: Any = None             # futures contract selector (schema 1.2); None = every contract of the scope

    record_ids: tuple = ()           # derived common answer only; never serialized for stored records

    def active_on(self, date: str) -> bool:
        return self.effective_from <= date and (self.effective_to is None or date < self.effective_to)

    def applies_to(self, contract: str | None, date: str) -> bool:
        """Does this record cover ``contract`` on ``date``? No selector → every contract (and the no-contract query)."""
        if self.contracts is None:
            return True
        return contract is not None and _contract_matches_impl(self.contracts, contract, date, self.scope)


# The tracking registry (data/<prefix>/tracking.yaml, see tracking_registry()) is NOT part of the rules: it says up to
# which date the maintainer has checked the official sources, and moving that date forward must not change the
# dataset digest. _iter_files() therefore skips it by name; it is loaded separately.
TRACKING_FILE = "tracking.yaml"


def _is_digest_path(path):
    return path.endswith((".yaml", ".yml")) and os.path.basename(path) != TRACKING_FILE


def _iter_files(data_dir: str | None = None) -> Iterable[str]:
    # Sorted by path relative to the data directory across directories: os.walk's directory order is
    # filesystem-dependent, and the dataset digest must not depend on it once data/ has more than one market directory.
    base = DATA_DIR if data_dir is None else data_dir
    paths = [os.path.join(root, f) for root, _, files in os.walk(base) for f in files
             if _is_digest_path(f)]
    yield from sorted(paths, key=lambda p: os.path.relpath(p, base))


def _iso_dates(v):
    """Recursively replace date/datetime objects (YAML parses unquoted dates) with ISO strings, so every
    Record — value, sources, evidence — is JSON-serialisable. Applied at load time to every record."""
    import datetime as _dt
    if isinstance(v, (_dt.date, _dt.datetime)):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: _iso_dates(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return type(v)(_iso_dates(x) for x in v)
    return v


# Rules whose value is a list of price bands [{gt | ge, le, tick}, ...] (docs/SCHEMA.md, Hong Kong section).
_BAND_TABLE_RULES = frozenset({"tick_size_table"})


def _is_number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _check_band_table(bands, where: str = "band table") -> None:
    """Validate a price-band table: a non-empty list of ``{gt | ge, le, tick}`` in ascending order.

    A price p falls in the band with ``gt < p <= le``; only the first band may use ``ge`` (``ge <= p <= le``) so
    that it includes the lowest permissible price. Each band must start exactly where the previous one ends
    (``gt`` == previous ``le``), so the table has no hole and no overlap; ``tick`` must be positive. Raises
    ``ValueError`` naming ``where`` otherwise."""
    if not isinstance(bands, list) or not bands:
        raise ValueError(f"{where}: band table must be a non-empty list")
    prev_le = None
    for i, b in enumerate(bands):
        if not isinstance(b, dict) or set(b) - {"gt", "ge", "le", "tick"} or len({"gt", "ge"} & set(b)) != 1 \
                or "le" not in b or "tick" not in b:
            raise ValueError(f"{where}: band #{i} must have exactly one of gt / ge, plus le and tick: {b!r}")
        lo_key = "ge" if "ge" in b else "gt"
        if lo_key == "ge" and i > 0:
            raise ValueError(f"{where}: band #{i}: only the first band may use ge")
        lo, hi, tick = b[lo_key], b["le"], b["tick"]
        if not (_is_number(lo) and _is_number(hi) and _is_number(tick)):
            raise ValueError(f"{where}: band #{i}: bounds and tick must be finite numbers: {b!r}")
        if not (lo < hi if lo_key == "gt" else lo <= hi) or lo < 0 or tick <= 0:
            raise ValueError(f"{where}: band #{i}: need 0 <= lower < le and tick > 0: {b!r}")
        if prev_le is not None and lo != prev_le:
            raise ValueError(f"{where}: band #{i} starts at {lo_key} {lo}, but the previous band ends at le {prev_le}: "
                             "bands must meet end to end (no hole, no overlap)")
        prev_le = hi


# Rules whose value is a LULD tier map {tier_*: [segments], hours: [start, end]} (docs/SCHEMA.md, US section).
_LULD_RULES = frozenset({"luld_band"})
# Rules whose value is a group map {<group>: [segments], hours: [start, end], lookback_minutes: n} (same section).
_PAUSE_RULES = frozenset({"single_stock_pause_pct"})
_HHMM_RE = _re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_GROUP_RE = _re.compile(r"^[a-z][a-z0-9_]*$")
_LULD_SEGMENT_KEYS = frozenset({"gt", "ge", "lt", "le", "pct", "abs_cap", "doubled"})
_PAUSE_SEGMENT_KEYS = frozenset({"gt", "ge", "lt", "le", "pct"})


def _check_window(w, where: str) -> None:
    """A half-open time window ``[start, end]``: two ``HH:MM`` strings with start < end."""
    if not (isinstance(w, list) and len(w) == 2 and all(isinstance(x, str) and _HHMM_RE.match(x) for x in w)
            and w[0] < w[1]):
        raise ValueError(f"{where}: need a window ['HH:MM', 'HH:MM'] with start < end: {w!r}")


def _check_price_brackets(segs, where: str, keys: frozenset, required: tuple, check_segment=None) -> None:
    """Validate a list of price brackets that must cover every positive price exactly once.

    Each bracket is a mapping with keys from ``keys`` only, every key in ``required``, at most one lower bound (``gt``
    exclusive / ``ge`` inclusive; none = from 0 exclusive), at most one upper bound (``lt`` exclusive / ``le``
    inclusive; none = unbounded) and a percentage ``pct`` > 0. The brackets, in any order, meet end to end with exactly
    one side of each shared bound inclusive (``le`` / ``gt`` or ``lt`` / ``ge``); the lowest has no lower bound (or
    ``gt: 0``) and the highest no upper bound. ``check_segment(bracket, label)`` runs any further per-bracket check.
    Raises ``ValueError`` naming ``where`` otherwise."""
    if not isinstance(segs, list) or not segs:
        raise ValueError(f"{where}: must be a non-empty list of price brackets")
    ivs = []
    for i, s in enumerate(segs):
        if not isinstance(s, dict) or set(s) - keys or any(k not in s for k in required) \
                or len({"gt", "ge"} & set(s)) > 1 or len({"lt", "le"} & set(s)) > 1:
            raise ValueError(f"{where}: bracket #{i} needs {' and '.join(required)}, at most one of gt / ge and one of "
                             f"lt / le, and no key outside {sorted(keys)}: {s!r}")
        lo_key = "ge" if "ge" in s else "gt" if "gt" in s else None
        hi_key = "le" if "le" in s else "lt" if "lt" in s else None
        lo, hi = (s[lo_key] if lo_key else 0.0), (s[hi_key] if hi_key else math.inf)
        if not (_is_number(lo) and (hi_key is None or _is_number(hi))):
            raise ValueError(f"{where}: bracket #{i}: bounds must be finite numbers: {s!r}")
        if lo < 0 or (lo_key == "ge" and lo <= 0) or not lo < hi:
            raise ValueError(f"{where}: bracket #{i}: need a non-empty range of positive prices: {s!r}")
        if not (_is_number(s["pct"]) and s["pct"] > 0):
            raise ValueError(f"{where}: bracket #{i}: pct must be a number > 0: {s!r}")
        if check_segment is not None:
            check_segment(s, f"{where}: bracket #{i}")
        ivs.append((lo, lo_key == "ge", hi, hi_key == "le", i))
    ivs.sort(key=lambda t: (t[0], not t[1]))
    if ivs[0][0] != 0:
        raise ValueError(f"{where}: the lowest bracket must start above 0 (no lower bound, or gt: 0)")
    for a, b in zip(ivs, ivs[1:]):
        if a[2] != b[0] or a[3] == b[1]:
            raise ValueError(f"{where}: brackets #{a[4]} and #{b[4]} leave a hole or overlap at {a[2]} "
                             "(adjacent brackets must share a bound, inclusive on exactly one side)")
    if ivs[-1][2] != math.inf:
        raise ValueError(f"{where}: the highest bracket must have no upper bound")


def _check_luld_band(value, where: str = "luld_band") -> None:
    """Validate a LULD tier map: ``{hours: [start, end], tier_<name>: [segment, ...], ...}``.

    Each segment is a price bracket (see ``_check_price_brackets``) with a percentage parameter ``pct`` > 0, an
    optional absolute cap ``abs_cap`` > 0, and ``doubled``: the windows (each inside ``hours``) in which the parameters
    are doubled. Within a tier the brackets must cover every positive price exactly once. Raises ``ValueError`` naming
    ``where`` otherwise."""
    if not isinstance(value, dict) or "hours" not in value:
        raise ValueError(f"{where}: luld_band value must be a mapping with 'hours' and at least one tier_* key")
    _check_window(value["hours"], f"{where}: hours")
    h0, h1 = value["hours"]
    tiers = {k: v for k, v in value.items() if k != "hours"}
    if not tiers or not all(isinstance(k, str) and k.startswith("tier_") for k in tiers):
        raise ValueError(f"{where}: keys besides 'hours' must be tier_* (got {sorted(map(str, tiers))})")

    def check(s, w):
        if "abs_cap" in s and not (_is_number(s["abs_cap"]) and s["abs_cap"] > 0):
            raise ValueError(f"{w}: abs_cap must be a number > 0: {s!r}")
        if not isinstance(s["doubled"], list):
            raise ValueError(f"{w}: doubled must be a list of windows: {s!r}")
        for d in s["doubled"]:
            _check_window(d, f"{w}: doubled")
            if not (h0 <= d[0] and d[1] <= h1):
                raise ValueError(f"{w}: doubled window {d} is outside hours {value['hours']}")

    for name, segs in tiers.items():
        _check_price_brackets(segs, f"{where}: {name}", _LULD_SEGMENT_KEYS, ("pct", "doubled"), check)


def _check_single_stock_pause(value, where: str = "single_stock_pause_pct") -> None:
    """Validate a trading-pause group map: ``{hours: [start, end], lookback_minutes: n, <group>: [segment, ...], ...}``.

    ``hours`` is the monitoring window, ``lookback_minutes`` a positive integer, and every other key a lower-case
    snake_case security group (membership is the caller's) whose segments are price brackets ``{gt | ge, lt | le,
    pct}`` covering every positive price exactly once (see ``_check_price_brackets``; a group without price brackets is
    one ``{gt: 0.0, pct}``). Raises ``ValueError`` naming ``where`` otherwise."""
    if not isinstance(value, dict) or "hours" not in value or "lookback_minutes" not in value:
        raise ValueError(f"{where}: single_stock_pause_pct value must be a mapping with 'hours', 'lookback_minutes' "
                         "and at least one group")
    _check_window(value["hours"], f"{where}: hours")
    lb = value["lookback_minutes"]
    if not (isinstance(lb, int) and not isinstance(lb, bool) and lb > 0):
        raise ValueError(f"{where}: lookback_minutes must be a positive integer: {lb!r}")
    groups = {k: v for k, v in value.items() if k not in ("hours", "lookback_minutes")}
    if not groups or not all(isinstance(k, str) and _GROUP_RE.match(k) for k in groups):
        raise ValueError(f"{where}: need at least one group besides 'hours' / 'lookback_minutes', each a lower-case "
                         f"snake_case name (got {sorted(map(str, groups))})")
    for name, segs in groups.items():
        _check_price_brackets(segs, f"{where}: {name}", _PAUSE_SEGMENT_KEYS, ("pct",))


# Rule short_sale_price_test, per market (docs/SCHEMA.md). US (XNYS / XNAS / XNYS+XNAS): the string 'none' or a mapping
# of a decline fraction and three enumerated terms (US section). Hong Kong (XHKG): a mapping {restriction, duration} of
# two enumerated terms (Hong Kong section). Only the values defined there are accepted; no other market has the rule.
_SHORT_SALE_RULES = frozenset({"short_sale_price_test"})
_SHORT_SALE_US_MARKETS = frozenset({"XNYS", "XNAS", "XNYS+XNAS"})
_SHORT_SALE_ENUMS = {"reference": frozenset({"prior_close"}),
                     "restriction": frozenset({"above_national_best_bid"}),
                     "duration": frozenset({"rest_of_day_and_next_day"})}
_SHORT_SALE_HK_ENUMS = {"restriction": frozenset({"not_below_best_ask", "exempt"}),
                        "duration": frozenset({"always"})}
# Rule pattern_day_trader_min_equity: {min_equity, day_trades, window_business_days} + unit (same section).
_PDT_RULES = frozenset({"pattern_day_trader_min_equity"})
# Plain fractions with a load-time range check: rule -> (low, low inclusive, high). The upper bound is exclusive.
# Hong Kong section of docs/SCHEMA.md: a levy may be 0 (a sourced suspension); a price band may not; both below 1.
# Futures exchange fees as a fraction of turnover (CFFEX / SHFE sections): [0, 0.01); 0 is a sourced waiver.
_FRACTION_RULES = {"investor_compensation_levy_each_side": (0, True, 1),
                   "opening_auction_limit_pct": (0, False, 1),
                   "closing_auction_limit_pct": (0, False, 1),
                   "trans_fee_rate": (0, True, 0.01),
                   "close_today_fee_rate": (0, True, 0.01)}
# Futures exchange fees in a currency per lot (CFFEX / SHFE sections): need `unit: CNY` and a number >= 0.
_PER_LOT_FEE_RULES = frozenset({"trans_fee_per_lot", "close_today_fee_per_lot"})
_PER_LOT_FEE_UNITS = frozenset({"CNY"})
# Order-entry price controls, Hong Kong only (docs/SCHEMA.md, Hong Kong section): order_spread_limit is
# {max_spreads, wider_pct, reference} and order_price_multiple_limit is {max_multiple, reference}; `reference` is one of
# the enumerated values defined there. Any other market is refused.
_ORDER_LIMIT_MARKETS = frozenset({"XHKG"})
_ORDER_SPREAD_RULES = frozenset({"order_spread_limit"})
_ORDER_SPREAD_REFERENCES = frozenset({"same_side_best_or_rule_fallback"})
_ORDER_MULTIPLE_RULES = frozenset({"order_price_multiple_limit"})
_ORDER_MULTIPLE_REFERENCES = frozenset({"nominal_or_previous_close_for_opening"})
# Boolean flags (docs/SCHEMA.md, "China A-share investor suitability"): the value must be YAML true or false — not 0/1,
# not a string. retail_risk_disclosure_required: must an ordinary investor have signed the prescribed risk disclosure
# statement before the broker may accept orders in the scope's securities.
_BOOL_RULES = frozenset({"retail_risk_disclosure_required"})


def _check_fraction(rule: str, value, where: str = "fraction") -> None:
    """Validate a plain fraction rule from ``_FRACTION_RULES``: a finite number in [low, high) where the low end is
    inclusive, else in (low, high). Raises ``ValueError`` naming ``where`` otherwise."""
    lo, inclusive, hi = _FRACTION_RULES[rule]
    ok = _is_number(value) and (lo <= value if inclusive else lo < value) and value < hi
    if not ok:
        rng = f"[{lo}, {hi})" if inclusive else f"({lo}, {hi})"
        raise ValueError(f"{where}: {rule} must be a number in {rng}: {value!r}")


def _check_per_lot_fee(rule: str, value, unit, where: str = "per-lot fee") -> None:
    """Validate a per-lot exchange fee from ``_PER_LOT_FEE_RULES``: ``unit`` one of ``_PER_LOT_FEE_UNITS`` and the value
    a finite number >= 0. Raises ``ValueError`` naming ``where`` otherwise."""
    if unit not in _PER_LOT_FEE_UNITS:
        raise ValueError(f"{where}: {rule} needs unit {' or '.join(sorted(_PER_LOT_FEE_UNITS))} (the currency per lot): "
                         f"{unit!r}")
    if not (_is_number(value) and value >= 0):
        raise ValueError(f"{where}: {rule} must be a number >= 0: {value!r}")


def _check_short_sale_price_test(value, where: str = "short_sale_price_test", market: str = "XNYS+XNAS") -> None:
    """Validate a short-sale price test for ``market``.

    US markets: ``'none'`` (no price test) or ``{trigger_decline_pct, reference, restriction, duration}`` with exactly
    these keys, ``0 < trigger_decline_pct < 1`` and each of the other three one of the defined enumeration values.
    ``XHKG``: exactly ``{restriction, duration}``, ``restriction`` ``not_below_best_ask`` | ``exempt`` and ``duration``
    ``always`` (no ``'none'``). Any other market is refused. Raises ``ValueError`` naming ``where`` otherwise."""
    if market == "XHKG":
        keys = set(_SHORT_SALE_HK_ENUMS)
        if not isinstance(value, dict) or set(value) != keys:
            raise ValueError(f"{where}: XHKG short_sale_price_test value must be a mapping with exactly the keys "
                             f"{sorted(keys)}: {value!r}")
        for k, allowed in _SHORT_SALE_HK_ENUMS.items():
            if not (isinstance(value[k], str) and value[k] in allowed):
                raise ValueError(f"{where}: {k} must be one of {sorted(allowed)}: {value[k]!r}")
        return
    if market not in _SHORT_SALE_US_MARKETS:
        raise ValueError(f"{where}: short_sale_price_test is defined only for "
                         f"{sorted(_SHORT_SALE_US_MARKETS | {'XHKG'})}, not market {market!r}")
    if value == "none":
        return
    keys = {"trigger_decline_pct", *_SHORT_SALE_ENUMS}
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError(f"{where}: short_sale_price_test value must be 'none' or a mapping with exactly the keys "
                         f"{sorted(keys)}: {value!r}")
    t = value["trigger_decline_pct"]
    if not (_is_number(t) and 0 < t < 1):
        raise ValueError(f"{where}: trigger_decline_pct must be a number in (0, 1): {t!r}")
    for k, allowed in _SHORT_SALE_ENUMS.items():
        if not (isinstance(value[k], str) and value[k] in allowed):
            raise ValueError(f"{where}: {k} must be one of {sorted(allowed)}: {value[k]!r}")


def _check_order_limit_market(rule: str, where: str, market: str) -> None:
    if market not in _ORDER_LIMIT_MARKETS:
        raise ValueError(f"{where}: {rule} is defined only for {sorted(_ORDER_LIMIT_MARKETS)}, not market {market!r}")


def _check_order_spread_limit(value, where: str = "order_spread_limit", market: str = "XHKG") -> None:
    """Validate a continuous-trading quotation spread limit for ``market`` (``XHKG`` only): exactly
    ``{max_spreads, wider_pct, reference}`` with ``max_spreads`` a positive integer, ``wider_pct`` ``None`` (spreads
    only) or a number in (0, 1) (the percentage alternative; the wider of the two applies) and ``reference`` one of the
    defined enumeration values. Raises ``ValueError`` naming ``where`` otherwise."""
    _check_order_limit_market("order_spread_limit", where, market)
    keys = {"max_spreads", "wider_pct", "reference"}
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError(f"{where}: order_spread_limit value must be a mapping with exactly the keys {sorted(keys)}: "
                         f"{value!r}")
    if not _is_pos_int(value["max_spreads"]):
        raise ValueError(f"{where}: max_spreads must be a positive integer: {value['max_spreads']!r}")
    w = value["wider_pct"]
    if w is not None and not (_is_number(w) and 0 < w < 1):
        raise ValueError(f"{where}: wider_pct must be null or a number in (0, 1): {w!r}")
    if not (isinstance(value["reference"], str) and value["reference"] in _ORDER_SPREAD_REFERENCES):
        raise ValueError(f"{where}: reference must be one of {sorted(_ORDER_SPREAD_REFERENCES)}: "
                         f"{value['reference']!r}")


def _check_order_price_multiple_limit(value, where: str = "order_price_multiple_limit", market: str = "XHKG") -> None:
    """Validate an order-price multiple check for ``market`` (``XHKG`` only): exactly ``{max_multiple, reference}``
    with ``max_multiple`` a number > 1 and ``reference`` one of the defined enumeration values. Raises ``ValueError``
    naming ``where`` otherwise."""
    _check_order_limit_market("order_price_multiple_limit", where, market)
    keys = {"max_multiple", "reference"}
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError(f"{where}: order_price_multiple_limit value must be a mapping with exactly the keys "
                         f"{sorted(keys)}: {value!r}")
    m = value["max_multiple"]
    if not (_is_number(m) and m > 1):
        raise ValueError(f"{where}: max_multiple must be a number > 1: {m!r}")
    if not (isinstance(value["reference"], str) and value["reference"] in _ORDER_MULTIPLE_REFERENCES):
        raise ValueError(f"{where}: reference must be one of {sorted(_ORDER_MULTIPLE_REFERENCES)}: "
                         f"{value['reference']!r}")


def _check_pattern_day_trader(value, where: str = "pattern_day_trader_min_equity") -> None:
    """Validate a pattern-day-trader requirement: ``{min_equity, day_trades, window_business_days}`` with exactly these
    keys, ``min_equity`` a number > 0 (in the record's unit) and the other two positive integers. Raises ``ValueError``
    naming ``where`` otherwise."""
    keys = {"min_equity", "day_trades", "window_business_days"}
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError(f"{where}: pattern_day_trader_min_equity value must be a mapping with exactly the keys "
                         f"{sorted(keys)}: {value!r}")
    if not (_is_number(value["min_equity"]) and value["min_equity"] > 0):
        raise ValueError(f"{where}: min_equity must be a number > 0: {value['min_equity']!r}")
    for k in ("day_trades", "window_business_days"):
        if not _is_pos_int(value[k]):
            raise ValueError(f"{where}: {k} must be a positive integer: {value[k]!r}")


# ---------------------------------------------------------------------------------------- contract selectors
# A futures record (or known gap) may carry ``contracts``: it then covers only part of the product's contracts on
# each day. Grammar (docs/SCHEMA.md "Contract selectors"; files using it declare schema 1.2):
#   contracts: {any: [clause, ...]}    covers a contract iff at least one clause matches it
#   contracts: {none: [clause, ...]}   covers a contract iff no clause matches it
#   clause: {key: condition, ...}      every key must hold (AND)
#     code               {in | not_in: [codes]}            lower-case product + YYMM in data (au2506; CZCE SR605 → sr2605);
#                                                          a query may use either form, any case
#     delivery_month     {in | not_in: [1..12]}            the contract's delivery calendar month
#     months_to_delivery {min | max | in}                  (delivery year*12 + month) - (trade year*12 + month)
# Every feature is arithmetic on the code and the trade date; Marina never needs a contract calendar. Two records
# of one (scope, rule) in force on the same day must be disjoint for every contract; a record without a selector
# covers every contract, so it cannot share days with a selector record.
_SEL_OPS = {"code": ("in", "not_in"), "delivery_month": ("in", "not_in"), "months_to_delivery": ("min", "max", "in")}
_CODE_RE = _re.compile(r"^([A-Za-z]+)(\d{3,4})$")
_SCHEMA_SELECTORS = 1.2


class ContractRequired(KeyError):
    """The rule varies by futures contract on the date (records carry a ``contracts`` selector) and no contract was
    given. Marina does not pick a tier for the caller. Attributes: ``records`` (the in-force records)."""

    def __init__(self, msg: str, records: tuple = ()):
        self.records = records
        super().__init__(msg)

    def __str__(self):
        return self.args[0]


def _parse_contract_impl(code: str, trade_date: str, scope: str | None = None) -> tuple:
    """Implementation of parse_contract for already-read arguments."""
    m = _CODE_RE.match(str(code or ""))
    if not m:
        raise ValueError(f"contract {code!r} is not a futures contract code (letters + YYMM, or YMM for CZCE)")
    prod, digits = m.group(1).lower(), m.group(2)
    if scope is not None:
        want = _scope_product(scope)
        if want is None:
            raise ValueError(f"scope {scope!r} is not a single futures product scope; a contract cannot be given")
        if prod != want:
            raise ValueError(f"contract {code!r} is product {prod!r}, but scope {scope!r} is product {want!r}")
    month = int(digits[-2:])
    if not 1 <= month <= 12:
        raise ValueError(f"contract {code!r}: month {month:02d} is not 01-12")
    ty, tm = int(trade_date[:4]), int(trade_date[5:7])
    if len(digits) == 4:
        year = 2000 + int(digits[:2])
    else:
        y = int(digits[0])
        year = next(c for c in range(ty, ty + 11) if c % 10 == y and c * 12 + month >= ty * 12 + tm - 0)
    return prod, year, month


def _canonical(code: str, date: str) -> str:
    """'SR605' on 2026-03-02 → 'sr2605': product + YYMM, so CZCE three-digit codes compare like the others."""
    prod, year, month = _parse_contract_impl(code, date)
    return f"{prod}{year % 100:02d}{month:02d}"


def _clause_holds(clause: dict, code: str, year: int, month: int, date: str) -> bool:
    ty, tm = int(date[:4]), int(date[5:7])
    feats = {"code": _canonical(code, date), "delivery_month": month,
             "months_to_delivery": (year * 12 + month) - (ty * 12 + tm)}
    for key, cond in clause.items():
        v = feats[key]
        if key == "code":
            if "in" in cond and v not in {_canonical(x, date) for x in cond["in"]}:
                return False
            if "not_in" in cond and v in {_canonical(x, date) for x in cond["not_in"]}:
                return False
            continue
        if "in" in cond and v not in cond["in"]:
            return False
        if "not_in" in cond and v in cond["not_in"]:
            return False
        if "min" in cond and v < cond["min"]:
            return False
        if "max" in cond and v > cond["max"]:
            return False
    return True


def _contract_matches_impl(selector: dict, contract: str, date: str, scope: str | None = None) -> bool:
    """Implementation of contract_matches for already-read arguments."""
    d = date
    _, year, month = _parse_contract_impl(contract, d, scope)
    if "any" in selector:
        return any(_clause_holds(c, contract, year, month, d) for c in selector["any"])
    return not any(_clause_holds(c, contract, year, month, d) for c in selector["none"])


def _check_contracts(sel, scope: str, where: str) -> dict:
    """Validate a selector's shape; return it with codes lower-cased. Bad data → ValueError (refuse to load)."""
    prod = _scope_product(scope)
    if prod is None:
        raise ValueError(f"{where}: contracts selector needs a single futures product scope (<exchange>_<product>), "
                         f"not {scope!r}")
    if not isinstance(sel, dict) or len(sel) != 1 or next(iter(sel)) not in ("any", "none"):
        raise ValueError(f"{where}: contracts must be {{any: [...]}} or {{none: [...]}}")
    mode, clauses = next(iter(sel.items()))
    if not isinstance(clauses, list) or not clauses:
        raise ValueError(f"{where}: contracts.{mode} must be a non-empty list of clauses")
    out = []
    for c in clauses:
        if not isinstance(c, dict) or not c:
            raise ValueError(f"{where}: each contracts clause must be a non-empty mapping")
        oc = {}
        for key, cond in c.items():
            if key not in _SEL_OPS:
                raise ValueError(f"{where}: unknown contracts key {key!r} (allowed: {sorted(_SEL_OPS)})")
            if not isinstance(cond, dict) or not cond or set(cond) - set(_SEL_OPS[key]):
                raise ValueError(f"{where}: {key} takes a mapping of {_SEL_OPS[key]}")
            oc[key] = {}
            for op, v in cond.items():
                if op in ("in", "not_in"):
                    if not isinstance(v, list) or not v:
                        raise ValueError(f"{where}: {key}.{op} must be a non-empty list")
                    if key == "code":
                        for x in v:
                            m = _CODE_RE.match(str(x))
                            if not m or m.group(1) != prod or len(m.group(2)) != 4 or not 1 <= int(str(x)[-2:]) <= 12:
                                raise ValueError(f"{where}: code {x!r} must be a lower-case {prod}YYMM code "
                                                 "(CZCE three-digit codes are written with four digits in data)")
                    elif key == "delivery_month":
                        if not all(_is_pos_int(x) and x <= 12 for x in v):
                            raise ValueError(f"{where}: delivery_month values must be integers 1-12")
                    elif not all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in v):
                        raise ValueError(f"{where}: months_to_delivery values must be integers >= 0")
                else:
                    if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                        raise ValueError(f"{where}: months_to_delivery.{op} must be an integer >= 0")
                oc[key][op] = v
            if "min" in oc[key] and "max" in oc[key] and oc[key]["min"] > oc[key]["max"]:
                raise ValueError(f"{where}: months_to_delivery min > max")
        out.append(oc)
    return {mode: out}


def _selector_overlap(a: dict, b: dict, scope: str, start: str, end: str | None) -> str | None:
    """A contract both selectors cover on some day of [start, end), or None if they are disjoint.

    Features change only at month boundaries, so one probe per calendar month is exact. Probes are the codes
    with months_to_delivery 0..60 that month plus every code either selector names. An open end is checked to
    24 months past the later of start and the last named code's delivery (after that nothing changes)."""
    prod = _scope_product(scope)
    named = [x for s in (a, b) for c in next(iter(s.values())) for x in (c.get("code", {}).get("in", []) +
                                                                          c.get("code", {}).get("not_in", []))]
    if end is None:
        last = max([start[:7]] + [f"20{c[-4:-2]}-{c[-2:]}" for c in (_canonical(x, start) for x in named)])
        y, m = int(last[:4]) + 2, int(last[5:7])
        end = f"{y:04d}-{m:02d}-01"
    for day in _month_iter(start, end):
        ty, tm = int(day[:4]), int(day[5:7])
        probes = {_canonical(x, day) for x in named}
        for k in range(61):
            idx = ty * 12 + tm - 1 + k
            probes.add(f"{prod}{(idx // 12) % 100:02d}{idx % 12 + 1:02d}")
        for code in sorted(probes):
            if _contract_matches_impl(a, code, day) and _contract_matches_impl(b, code, day):
                return f"{code} on {day}"
    return None


@lru_cache(maxsize=None)
def records() -> tuple[Record, ...]:
    """All records across all data files. Loading validates the schema; a bad file raises.

    An installed package reads the precompiled copy (``_compiled``) when it matches the YAML byte for byte; it was
    produced by the same loader below, so the same checks ran when it was built. Otherwise the YAML is parsed."""
    c = _compiled()
    if c is not None:
        return c["records"]
    return _records_from_yaml(DATA_DIR)


def _schema_error(path: str, schema) -> str:
    """Why a data file's ``schema`` cannot be read; for a newer schema, which package to upgrade."""
    if isinstance(schema, (int, float)) and not isinstance(schema, bool) and schema > max(DATA_SCHEMAS):
        return (f"{path}: unsupported or missing schema version: schema {schema} is newer than marina-rules-core "
                f"{__version__} reads (up to {max(DATA_SCHEMAS)}). Upgrade the code: pip install -U marina-rules-core")
    return f"{path}: unsupported or missing schema version"


def _records_from_yaml(data_dir: str) -> tuple[Record, ...]:
    out: list[Record] = []
    references = []
    scope_markets = {}
    scope_specs = {}
    seen: set[str] = set()
    for path in _iter_files(data_dir):
        if os.path.basename(path) in registry.DOCUMENT_SCHEMAS:
            doc = registry.document(path)
            if os.path.basename(path) == 'scopes.yaml':
                scope_markets.update({name:spec['markets'] for name,spec in doc['scopes'].items()})
                scope_specs.update(doc['scopes'])
            if os.path.basename(path) == 'code_allocation.yaml':
                prefixes = [row['prefix'] for row in doc['allocation']]
                if len(prefixes) != len(set(prefixes)):
                    raise ValueError(f'{path}: duplicate code allocation prefix')
        else:
            with open(path, encoding="utf-8") as fh:
                doc = yaml.safe_load(fh) or {}
        registry.check_top_keys(path, doc)
        references.extend(registry.record_references(path, doc))
        if doc.get("schema") not in _RECORD_SCHEMAS:
            raise ValueError(_schema_error(path, doc.get("schema")))
        if "records" not in doc:
            continue  # scope registry / known gaps, handled by scopes() / known_gaps()
        default_market = doc.get("market")
        for i, r in enumerate(doc.get("records") or []):
            for req in ("id", "scope", "rule", "value", "effective_from", "verification"):
                if req not in r:
                    raise ValueError(f"{path}: record #{i} missing '{req}'")
            if r["verification"] not in _LEVELS:
                raise ValueError(f"{path}: {r['id']}: verification must be one of {_LEVELS}")
            if r["id"] in seen:
                raise ValueError(f"{path}: duplicate id {r['id']}")
            seen.add(r["id"])
            if r["verification"] != "unverified":
                srcs = r.get("sources") or []
                if not srcs:
                    raise ValueError(f"{path}: {r['id']}: {r['verification']} requires at least one source")
                for s in srcs:
                    sha = str(s.get("content_sha256", ""))
                    if not _SHA_RE.match(sha):
                        raise ValueError(f"{path}: {r['id']}: source {s.get('url')} has no content_sha256 "
                                         f"(run: python scripts/hash_source.py <url>)")
                    if not str(s.get("quote", "")).strip():
                        raise ValueError(f"{path}: {r['id']}: source {s.get('url')} has no verbatim quote")
            ef, et = _norm_date(r["effective_from"]), _norm_date(r.get("effective_to"))
            if et is not None and et <= ef:
                raise ValueError(f"{path}: {r['id']}: effective_to must be after effective_from")
            if r["rule"] in _BAND_TABLE_RULES:
                if not r.get("unit"):
                    raise ValueError(f"{path}: {r['id']}: {r['rule']} needs a unit (the currency of its prices)")
                _check_band_table(r["value"], f"{path}: {r['id']}")
            if r["rule"] in _LULD_RULES:
                if not r.get("unit"):
                    raise ValueError(f"{path}: {r['id']}: {r['rule']} needs a unit (the currency of its prices)")
                _check_luld_band(r["value"], f"{path}: {r['id']}")
            if r["rule"] in _PAUSE_RULES:
                if not r.get("unit"):
                    raise ValueError(f"{path}: {r['id']}: {r['rule']} needs a unit (the currency of its prices)")
                _check_single_stock_pause(r["value"], f"{path}: {r['id']}")
            if r["rule"] in _SHORT_SALE_RULES:
                _check_short_sale_price_test(r["value"], f"{path}: {r['id']}", r.get("market", default_market))
            if r["rule"] in _FRACTION_RULES:
                _check_fraction(r["rule"], r["value"], f"{path}: {r['id']}")
            if r["rule"] in _BOOL_RULES:
                _check_bool(r["rule"], r["value"], f"{path}: {r['id']}")
            if r["rule"] in _PER_LOT_FEE_RULES:
                _check_per_lot_fee(r["rule"], r["value"], r.get("unit"), f"{path}: {r['id']}")
            if r["rule"] in _ORDER_SPREAD_RULES:
                _check_order_spread_limit(r["value"], f"{path}: {r['id']}", r.get("market", default_market))
            if r["rule"] in _ORDER_MULTIPLE_RULES:
                _check_order_price_multiple_limit(r["value"], f"{path}: {r['id']}", r.get("market", default_market))
            if r["rule"] in _PDT_RULES:
                if not r.get("unit"):
                    raise ValueError(f"{path}: {r['id']}: {r['rule']} needs a unit (the currency of min_equity)")
                _check_pattern_day_trader(r["value"], f"{path}: {r['id']}")
            sel = None
            if r.get("contracts") is not None:
                if doc.get("schema") != _SCHEMA_SELECTORS:
                    raise ValueError(f"{path}: {r['id']}: a contracts selector needs schema: {_SCHEMA_SELECTORS} "
                                     "(older readers would ignore it and misread the record)")
                sel = _check_contracts(r["contracts"], r["scope"], f"{path}: {r['id']}")
            out.append(Record(
                id=r["id"], market=r.get("market", default_market), scope=r["scope"], rule=r["rule"],
                value=_iso_dates(r["value"]), effective_from=ef, effective_to=et, verification=r["verification"],
                sources=tuple(_iso_dates(dict(x)) for x in (r.get("sources") or ())), notes=r.get("notes") or "",
                file=os.path.relpath(path, data_dir),
                published_at=_norm_date(r.get("published_at")), recorded_at=_norm_date(r.get("recorded_at")),
                unit=r.get("unit"), contracts=sel,
            ))
    _reject_overlaps(out)
    registry.check_record_references(references, seen, out)
    registry.validate_candidates(scope_specs, out)
    for rec in out:
        if rec.scope in scope_markets and set(rec.market.split('+')) - set(scope_markets[rec.scope]):
            raise ValueError(f'{rec.id}: market {rec.market} outside scope {rec.scope}.markets')
    return tuple(out)


def _markets_intersect(a: str | None, b: str | None) -> bool:
    """Two market strings overlap if their SETS intersect ('XSHG+XSHE' and 'XSHE' do). None overlaps everything."""
    sa, sb = _market_set(a), _market_set(b)
    return sa is None or sb is None or bool(sa & sb)


def _reject_overlaps(recs: list) -> None:
    """Two records of one (scope, rule) whose market SETS intersect may not be in force on the same day.

    'XSHG+XSHE' and 'XSHE' intersect: a query for XSHE would see both. Data error → refuse to load.
    Exception: two records that both carry a ``contracts`` selector may share days when no contract is covered
    by both (checked exactly, month by month). A record without a selector covers every contract.
    """
    by: dict = {}
    for r in recs:
        by.setdefault((r.scope, r.rule), []).append(r)
    for key, rs in by.items():
        rs = sorted(rs, key=lambda r: r.effective_from)
        for i, a in enumerate(rs):
            a_end = a.effective_to or "9999-12-31"
            for b in rs[i + 1:]:
                if b.effective_from >= a_end:
                    break   # sorted by start: no later record can overlap a
                if _markets_intersect(a.market, b.market):
                    if a.contracts is not None and b.contracts is not None:
                        lo = max(a.effective_from, b.effective_from)
                        hi = min(x for x in (a.effective_to, b.effective_to) if x) if (a.effective_to or b.effective_to) else None
                        both = _selector_overlap(a.contracts, b.contracts, a.scope, lo, hi)
                        if both is None:
                            continue
                        raise ValueError(f"overlapping contract selectors for {key}: {a.id} and {b.id} both cover {both}")
                    raise ValueError(f"overlapping records for {key} (markets {a.market} / {b.market}): {a.id} "
                                     f"[{a.effective_from},{a_end}) and {b.id} from {b.effective_from}. Close the "
                                     "earlier record with effective_to, or make the market sets disjoint.")


# Markets whose scope registry and known gaps live in their own data/<prefix>/ directory. Every other market
# (A-share, Chinese futures) and ``market=None`` use data/cn/.
from . import registry

# Compatibility views: values are read exclusively from registry data.
_CN_FEE_RULES = registry.RuleSet("fee", "trading_fee")
_FAMILY_RULES = registry.RuleSet("fee", "trading_fee", "family")


def scopes(market_prefix: str = "cn") -> dict:
    """Read a dataset registry prefix and return its scope registry."""
    market_prefix = require(read_argument(market_prefix, 'market_prefix', optional=False))
    return _scopes_impl(market_prefix)


def _scopes_impl(market_prefix: str = "cn") -> dict:
    """Implementation of scopes for already-read arguments."""
    return _scopes(market_prefix)


@lru_cache(maxsize=None)
def _scopes(market_prefix: str = "cn") -> dict:
    """Scope registry: {scope: {description, requires, excludes, asserts, rule_asserts}} for one market family.

    ``asserts`` / ``rule_asserts`` are the declarative context constraints checked by contract.resolve
    (see the constraint grammar at the top of data/<market>/scopes.yaml)."""
    c = _compiled()
    if c is not None and market_prefix in c["scopes"]:
        return c["scopes"][market_prefix]
    return _scopes_from_yaml(DATA_DIR, market_prefix)   # also any prefix the precompiled copy does not list


def _clear_scopes():
    from .read import _registry_prefixes
    _scopes.cache_clear()
    _registry_prefixes.cache_clear()
    registry._load.cache_clear()


scopes.cache_clear = _clear_scopes
scopes.cache_info = _scopes.cache_info


def _scopes_from_yaml(data_dir: str, market_prefix: str) -> dict:
    path = os.path.join(data_dir, market_prefix, "scopes.yaml")
    doc = registry.document(path)
    out = {}
    for name, spec in (doc.get("scopes") or {}).items():
        out[name] = {"description": spec.get("description", ""),
                     "requires": tuple(spec.get("requires") or ()),
                     "excludes": tuple(spec.get("excludes") or ()),
                     "asserts": _iso_dates(spec.get("asserts") or {}),
                     "rule_asserts": _iso_dates(spec.get("rule_asserts") or {})}
    return out


class RuleConflict(LookupError):
    """More than one record of the same (market, scope, rule) is in force on the date.

    Marina does not pick one. Overlapping records are a data error (intervals of one key must be
    disjoint); report it rather than silently preferring the newest.
    """


class NotYetPublished(KeyError):
    """``as_of`` given, and the record in force on the date was officially published only AFTER ``as_of``.

    The answer was not knowable at ``as_of``. Marina does not fall back to the predecessor record: a backtest
    standing at ``as_of`` must not learn the future rule, and "what a trader at as_of believed" is a different
    question the caller decides. Attributes: ``record``, ``as_of``.
    """

    def __init__(self, record: "Record", as_of: str):
        self.record, self.as_of = record, as_of
        super().__init__(f"{record.id} (in force from {record.effective_from}) was published {record.published_at}, "
                         f"after as_of {as_of} — not knowable at as_of")

    def __str__(self):
        return self.args[0]


class PublicationUnknown(KeyError):
    """``as_of`` given, and the record in force on the date has ``published_at: null`` (the original notice's
    date was not located). Unknown, not absent: Marina cannot say whether it was public at ``as_of``.
    Attributes: ``record``, ``as_of``.
    """

    def __init__(self, record: "Record", as_of: str):
        self.record, self.as_of = record, as_of
        super().__init__(f"{record.id} (in force from {record.effective_from}) has no published_at — whether it was "
                         f"public on as_of {as_of} is unknown")

    def __str__(self):
        return self.args[0]


_ISO_RE = _re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def _gaps_from_yaml(data_dir: str, market_prefix: str) -> tuple:
    path = os.path.join(data_dir, market_prefix, "known_gaps.yaml")
    doc = registry.document(path)
    out = []
    for g in doc.get("gaps") or []:
        iv = g.get("interval") or {}
        g = {**g, "interval": {"from": _norm_date(iv.get("from")), "to": _norm_date(iv.get("to"))}}
        if g.get("contracts") is not None:
            if doc.get("schema") != _SCHEMA_SELECTORS:
                raise ValueError(f"{path}: {g.get('gap_id')}: a contracts selector needs schema: {_SCHEMA_SELECTORS}")
            g["contracts"] = _check_contracts(g["contracts"], g["scope"], f"{path}: {g.get('gap_id')}")
        out.append(g)
    return tuple(out)


# ------------------------------------------------------------------------------------------------- tracking registry
# data/<prefix>/tracking.yaml says, per market (and optionally per scope family), up to which date the maintainer has
# checked the official sources for rule changes (docs/SCHEMA.md "Tracking registry"). For a date <= tracked_through a
# record states what the sources said; for a later date its value is a carry-forward, not a finding (also when the
# record has an end date after tracked_through: the end is announced, not yet checked). A market without an entry is untracked: nothing is defaulted. Not part of dataset_digest().

_TRACKING_KEYS = frozenset({"market", "scopes", "tracked_through", "basis", "updated"})


def _strict_date(v, where: str) -> str:
    """A YAML date or an ISO 'YYYY-MM-DD' string → ISO string; anything else → ValueError."""
    import datetime as _dt
    if isinstance(v, _dt.date) and not isinstance(v, _dt.datetime):
        return v.isoformat()
    if isinstance(v, str) and _ISO_RE.match(v):
        try:
            return _dt.date.fromisoformat(v).isoformat()
        except ValueError:
            pass
    raise ValueError(f"{where}: need a date YYYY-MM-DD, got {v!r}")


def _expand_scopes(patterns, prefix: str, where: str, scopes_of=None) -> frozenset:
    """Scope names, or patterns ending in '*' (a scope family by name prefix, e.g. 'cffex_t*'), against the registry
    of ``prefix`` (``scopes_of(prefix)``, default ``scopes``). Every name must exist and every pattern must match at
    least one scope."""
    reg = (_scopes if scopes_of is None else scopes_of)(prefix)
    out: set = set()
    if not isinstance(patterns, list) or not patterns or not all(isinstance(p, str) and p for p in patterns):
        raise ValueError(f"{where}: scopes must be a non-empty list of scope names (or 'family_*' patterns)")
    for p in patterns:
        hit = {s for s in reg if s.startswith(p[:-1])} if p.endswith("*") else ({p} if p in reg else set())
        if not hit:
            raise ValueError(f"{where}: scope {p!r} is not in data/{prefix}/scopes.yaml")
        out |= hit
    return frozenset(out)


def _load_tracking(path: str, prefix: str, known_markets: frozenset, data_dir: str | None = None,
                   scopes_of=None) -> list:
    with open(path, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh) or {}
    if doc.get("schema") != 1:
        raise ValueError(f"{path}: unsupported or missing schema version (tracking registry is schema: 1)")
    entries = doc.get("tracking")
    if not isinstance(entries, list):
        raise ValueError(f"{path}: 'tracking' must be a list of entries")
    out = []
    for i, e in enumerate(entries):
        where = f"{path}: entry #{i}"
        if not isinstance(e, dict) or set(e) - _TRACKING_KEYS or not {"market", "tracked_through", "basis", "updated"} <= set(e):
            raise ValueError(f"{where}: needs market, tracked_through, basis, updated (optional scopes) and no other key")
        mkts = str(e["market"]).split("+")
        for m in mkts:
            if m not in known_markets:
                raise ValueError(f"{where}: market {m!r} has no record in data/{prefix}/")
        tt = _strict_date(e["tracked_through"], f"{where}: tracked_through")
        up = _strict_date(e["updated"], f"{where}: updated")
        if tt > up:
            raise ValueError(f"{where}: tracked_through {tt} is after updated {up} (sources cannot have been checked "
                             "beyond the day the entry was written)")
        if not (isinstance(e["basis"], str) and e["basis"].strip()):
            raise ValueError(f"{where}: basis must be a non-empty string (how the sources were checked)")
        sc = None if e.get("scopes") is None else _expand_scopes(e["scopes"], prefix, where, scopes_of)
        out.append({"market": str(e["market"]), "markets": tuple(mkts), "scopes": sc,
                    "scope_patterns": None if sc is None else tuple(e["scopes"]), "tracked_through": tt,
                    "basis": e["basis"].strip(), "updated": up,
                    "file": os.path.relpath(path, DATA_DIR if data_dir is None else data_dir)})
    return out


def _tracking_from_yaml(data_dir: str, recs, scopes_of) -> tuple:
    out: list = []
    missing = []
    for prefix in registry.prefixes(data_dir):
        path = os.path.join(data_dir, prefix, TRACKING_FILE)
        if not os.path.exists(path):
            missing.append(path)
            continue  # Validate present files first, then report missing required files.
        known = frozenset(m for r in recs if r.file.startswith(prefix + "/") for m in (r.market or "").split("+"))
        out += _load_tracking(path, prefix, known, data_dir, scopes_of)
    if missing:
        registry.document(missing[0])
    _check_tracking_overlaps(out)
    return tuple(out)


class BeyondTracking(KeyError):
    """``require_tracked=True`` and the answer would be for a date after the market's ``tracked_through`` (whether the
    record is open-ended or ends on a later date) — or from an untracked market with an open-ended record or a trade date after the dataset release day. The value would
    be a carry-forward, not a checked finding. Attributes: ``record``, ``date``, ``tracked_through`` (None = untracked),
    ``market`` (the exchange the answer was for, which may be one of several the record covers)."""

    def __init__(self, record: "Record", date: str, tracked: str | None, market: str):
        self.record, self.date, self.tracked_through, self.market = record, date, tracked, market
        why = (f"tracked only through {tracked}" if tracked else "not tracked (no entry in data/<prefix>/tracking.yaml)")
        end = "is open-ended" if record.effective_to is None else f"ends on {record.effective_to}, a date not yet checked,"
        super().__init__(f"{record.id} {end} and {date} is beyond what was checked: market {market} is "
                         f"{why}; the value would be a carry-forward, not a finding")

    def __str__(self):
        return self.args[0]


_ROUNDING = ("half_up_2dp", "toward_prev_close")   # values of limit_price_rounding; the decimals come from the tick


# ------------------------------------------------------------------------------------------ precompiled dataset
# The marina-rules wheel (the dataset) ships data/compiled.json (written by scripts/vendor_data.py through
# marina_rules_core._precompiled.build): the output of the YAML loaders above, so that the first records() call does not
# parse YAML. It is used only when it matches the YAML beside it byte for byte and was written by loader code of the
# same revision as this one (_precompiled.LOADER_REVISION); otherwise the YAML is loaded (and validated) as usual,
# with a warning. A source checkout has no such file and always reads the YAML.
def _compiled():
    return _compiled_for(DATA_DIR)


@lru_cache(maxsize=None)
def _compiled_for(data_dir: str):
    from . import _precompiled as pc
    path = os.path.join(data_dir, pc.FILE)
    if not os.path.isfile(path):
        return None
    try:
        return pc.load(path, data_dir)
    except pc.Rejected as e:
        import warnings
        warnings.warn(f"marina_rules: ignoring the precompiled dataset {path} ({e}); loading the YAML instead",
                      RuntimeWarning, stacklevel=4)
        return None

# Legacy private names retained as data-backed views for downstream introspection.
_CN_MEMBER_SCOPE = registry.MemberScopes()



# Re-export moved definitions; their runtime dependencies still belong to this package.
from ._contracts import (
    _scope_product,
    parse_contract,
    contract_matches,
    _month_iter,
)
from ._loading import (
    _norm_date,
    _is_pos_int,
    _check_bool,
    market_prefix_for,
    _market_prefix_for_impl,
    known_gaps,
    _notes,
    _skill_topics,
    skill_text,
    _digest_dir,
    dataset_digest,
    citation,
    _citation_impl,
)
from ._tracking import (
    _tracking_entries,
    _check_tracking_overlaps,
    tracking_registry,
    _tracked_one,
    tracked_through,
    _tracked_through_impl,
    tracked_scopes,
    _tracked_scopes_impl,
    tracking_state,
    _tracking_state_impl,
    _release_date,
    _release_date_for,
    _clear_release_date_cache,
    _untracked_answer,
    _require_tracked,
)
from ._lookup import (
    _market_set,
    _check_as_of,
    _check_date,
    publication_state,
    _require_published,
    _market_matches,
    gaps_for,
    _gaps_for_impl,
    _gaps_for,
    record_at,
    _record_at_impl,
    _record_one_impl,
    _conflicting,
    coverage,
    _coverage_impl,
    _coverage_one_impl,
    rule_at,
    _rule_at_impl,
    _rules_recorded,
    rules_for,
    _rules_for_impl,
    _market_codes,
    _scopes_recording,
    markets_recorded,
    _markets_recorded_impl,
    _family_scope,
    similar_names,
    _miss_hint,
)
from ._fees import (
    _transfer_fee_record,
    statutory_fee_components,
    _statutory_fee_components_impl,
    _statutory_fee_components_one,
    statutory_fee_floor,
    _statutory_fee_floor_impl,
)
from ._prices import (
    round_half_up,
    _round_half_up_impl,
    tick_family,
    _tick_family_impl,
    lookup_scope,
    _lookup_scope_impl,
    tick_size,
    _tick_size_impl,
    _tick_intervals,
    _rounding_tick,
    _min_tick_value,
    min_tick_band,
    _min_tick_band_impl,
    _rounding_record,
    _rounding_mode,
    _decimal,
    _round_limits,
    limit_price,
    _limit_price_impl,
    _limit_price_one,
    _limit_price_decimal,
)

from . import _contracts, _loading, _tracking, _lookup, _fees, _prices

# Keep public introspection and pickling under the original package name.
for _moved_module in (_contracts, _loading, _tracking, _lookup, _fees, _prices):
    for _moved_name, _moved_value in vars(_moved_module).items():
        if callable(_moved_value) and getattr(_moved_value, "__module__", None) == _moved_module.__name__:
            _moved_value.__module__ = __name__
            if hasattr(_moved_value, "__wrapped__"):
                _moved_value.__wrapped__.__module__ = __name__
del _moved_module, _moved_name, _moved_value


_records_cache_clear = records.cache_clear

def _clear_records():
    _release_date_for.cache_clear()
    _records_cache_clear()
    dataset_digest.cache_clear()
    known_gaps.cache_clear()
    read._context_specs.cache_clear()
    read._registry_prefixes.cache_clear()
    _compiled_for.cache_clear()
    registry._load.cache_clear()
    for fn in (_scopes, _rules_recorded, _market_codes, _scopes_recording,
               _tick_intervals, _tracking_entries):
        fn.cache_clear()
    # contract's record-id index is another derivation of the same records.
    import sys
    module = sys.modules.get(__name__ + '.contract')
    if module is not None:
        module._by_id.cache_clear()

records.cache_clear = _clear_records

from . import markets, read
from .markets import MarketRequired
TRACKING_PREFIXES = registry.RegistryPrefixes()
