r"""``marina-check`` — verify a fill log against the rules in force on each day.

Input: CSV with columns  date, code, side, price, prev_close, scope  [, market, fee, turnover, decimals]
                          [, board, st, listing_day_index, list_date, … other scope context keys]
                          [, day_high, day_low]
  * price / prev_close   SAME PRICE BASIS: both unadjusted (as traded). ``prev_close`` is the exchange's reference
                price for the day's band — the previous close, or on an ex-rights / ex-dividend day the exchange's
                ex-rights reference price (除权除息参考价), never a back- or forward-adjusted close. A log whose
                ``price`` is adjusted and ``prev_close`` is not (or the reverse) is off by a constant factor per stock;
                see ``hints`` in the output.
  * side        buy | sell
  * market      XSHG | XSHE | BJSE …; needed where a rule differs by exchange (one-tick floor, B-share tick)
  * decimals    optional rounding override for the limit price; also used as the tick for PRICE_OFF_TICK. It is
                accepted as the exchange's grid only when 10^-decimals IS the tick recorded for the row's scope, date
                and market (an A-share stock before its first tick record, 2006-07-01: 0.01, the grid the limit
                prices are rounded at in that case, known gap G-0005). Any other value is the caller's own grid —
                always so for a fund, B share or convertible bond on a date with no usable tick record: the row is
                checked on it, but the run is relaxed and gets no stamp (``decimals_override`` counts such rows).
                Not an integer from 0 to 8: ROW_INVALID.
  * scope       a China A-share scope with a price-limit record (``--list-scopes`` prints them all from the registry:
                main_board, chinext, star, st_main, ipo_first5_main, …). When the cell is empty and the row carries
                scope context (columns named like the registry keys: ``board``, ``st`` or ``st_status``,
                ``listing_day_index``, ``issue_regime``, ``delisting_day_index`` …), the scope is chosen with
                ``marina_rules.equity.pick_scope`` from the registry's own asserts; without a ``board`` cell the board
                comes from ``board_for_code(code)`` (a code-prefix convenience, A-share stocks only). A row with
                neither scope nor context keeps the default ``stock``, which has no price-limit record: such a
                row is always RULE_MISSING — give a scope or context. A row that names a scope is checked
                for agreement with what the row itself says about the instrument: its context cells (any key a
                scope in the registry requires or asserts), ``list_date`` where it decides the listing-day index,
                and the kind of security its code is (the board of a recognised stock code; a B-share code; a
                fund or bond code under a stock scope). A contradiction (scope ``main_board`` with ``st`` true;
                an IPO scope of the main board on a ChiNext code) is SCOPE_CONTEXT_CONFLICT, as
                ``contract.resolve`` refuses such context. An asserted fact absent from both context and code is marked
                ``declared``: the fill is checked against the named scope, without verifying that fact.
                See ``scope_conflict`` and ``row_problems``.
  * listing_event / event_day_index / share_reform_completed are context cells. listing_event is
                resumed_listing or relisting; event_day_index is an integer >= 1 counting trading days since
                that event, independently of the original listing; share_reform_completed is true/false.
                Use resumed_listing_day1_main, relisted_day1_main, or s_unreformed_main (main board only).
                Marina cannot tell from a code that a stock is an S share or that a day is a relisting day.
                A row named main_board is checked against the ordinary band; nothing flags the special status
                unless the row carries the cell. Event day 1 / unreformed cells under a scope that does not
                assert that fact are SCOPE_CONTEXT_CONFLICT; an empty scope is SCOPE_UNDETERMINED with a hint.
                Named scopes without these cells are checked as declared; agreeing cells are supplied facts.
  * column names are read in any case and without surrounding white space (``Fee``, ``"fee "``); two columns that
                are the same name after normalization are a file-level error, whether their values agree or differ.
  * row_error   written by the adapter (``marina_rules.adapt``, ``--format``) when the input did not make one
                statement about a fill; a row whose ``row_error`` is not empty is ROW_INVALID. Leave it out of
                a log you write yourself unless reporting a refusal. It is known on every path, including after adapt -o.
  * list_date   optional listing date (YYYY-MM-DD or YYYYMMDD), used only when ``listing_day_index`` is empty. Marina
                has no trading calendar and never computes a trading-day index: a trade more than
                LIST_DATE_MARGIN_DAYS (60) calendar days after ``list_date`` is past every listing window (the
                registry's windows end within 5 trading days; 60 days exceeds that even across a three-week market
                closure); a trade on ``list_date`` itself is listing day 1; any other trade within the margin has
                no index, so a scope that depends on it stays SCOPE_UNDETERMINED unless ``listing_day_index`` is
                given. A stock suspended for weeks inside its own first five trading days needs
                ``listing_day_index``.
  * an engine's own export (RQAlpha, vn.py, backtrader, 掘金 …) is read with ``--format NAME`` and, for the previous
                close, ST status and listing dates, ``--bars`` / ``--st`` / ``--listing`` tables from a data vendor:
                see ``marina-rules adapt --help``. The rows checked are the adapted ones (never stamped); the output
                carries the adapter's report under ``adapter``.
  * day_high / day_low   optional, SAME PRICE BASIS as ``price``: the day's traded high and low. When both are given,
                the fill price must lie within them (PRICE_OUTSIDE_DAY_RANGE). This is a DATA-CONSISTENCY check, not
                an exchange rule: it catches a price-basis mismatch that stays inside a wide band. It says the fill price and the
                day's range disagree, not which of the two is wrong.
  * fee / turnover   optional; when both present on a row of an A-share stock scope, the fee is checked against
                     the day's statutory components (stamp duty of the fill's side, transfer fee on turnover) as a
                     *lower bound*. Funds, convertible bonds and B shares pay other charges: not checked.
                     A row without both has NO fee check: ``fee_check`` in the output counts the rows checked and
                     not checked, and a stamp says nothing about the fees of the latter. A cell that is present
                     but not a finite number (``nan``, ``inf``, text; a negative turnover) is ROW_INVALID.
                     A par-value transfer fee (SSE before 2015-08-01) is not computable from turnover and is
                     left out of the bound, never treated as a turnover rate. Supply ``market`` per row.

Checks (each produces a finding on failure):
  ROW_INVALID             missing date/code/side, or price / prev_close missing, not a finite number (nan, inf,
                          empty) or not greater than 0 — reported even when the band is unlimited; a fee, turnover,
                          decimals, list_date or scope-context cell that is present but cannot be read; two cells
                          of the row that state different things (``st`` and ``st_status``; a market or board
                          that is not the stock code's; a trade before its list_date; a listing_day_index the
                          calendar rules out next to list_date: not 1 on the listing date, above d + 1 d days
                          later); or a date that is not
                          YYYY-MM-DD (20200102, 2020/1/2; a time after the day is accepted): dates are compared
                          as ISO text, so another spelling would be checked against the wrong rule interval — the
                          row is refused, not guessed
  PRICE_OFF_TICK          price is not an integer multiple of the tick in force for the scope's instrument family
                          (tick_size: stock 0.01, fund 0.001, convertible 0.001 from 2022-08-01 …), compared in
                          Decimal on the price as written. Skipped when no tick is recorded for that date (in a
                          strict run: no record that is not ``unverified``); ``tick_check`` in the output counts
                          the rows checked and not checked, and a stamp says nothing about the grid of the latter.
                          Without a tick the limit prices of an A-share stock are rounded at 0.01 (dates before
                          2006-07-01, known gap G-0005); for any other instrument family the row is RULE_MISSING
                          unless it brings its own ``decimals`` (which makes the run relaxed).
  LIMIT_BUY_ABOVE_UP      buy price > limit-up price in force that day
  LIMIT_SELL_BELOW_DOWN   sell price < limit-down price
  PRICE_OUTSIDE_BAND      any fill outside [limit_down, limit_up]
  FEE_BELOW_STATUTORY     fee < statutory minimum (stamp + turnover-based transfer fee; commission excluded)
  RULE_MISSING            no rule in force for (scope, date) — the log cites a scope we do not cover
  MARKET_REQUIRED         the rule differs by exchange and the row does not name one: prev_close so low the band
                          rounds below one tick (the one-tick floor is exchange-specific: SZSE 2011-02-28, SSE
                          2023-04-10), or a tick that differs by exchange (B shares) with no market, or with
                          ``XSHG+XSHE``, on a code that does not say which
  MARKET_UNSUPPORTED      the row's market or scope is not a China A-share one (XHKG, hk_stock, hk_etf; XNYS,
                          XNAS, us_stock, us_etf): these checks are A-share only, so no other check is run on the row
  SCOPE_UNDETERMINED      the scope cell is empty and the row's context fits no scope, or several (never guessed);
                          no other check is run on the row
  SCOPE_CONTEXT_CONFLICT  the scope cell names a scope that the row itself contradicts: its context cells, its
                          list_date, or the board of its stock code (see ``scope``, above); no other check runs
                          on the row
  ROWS_DISAGREE           a row of the same code on the same day as an earlier row, with another previous close,
                          scope or market: one of the two is wrong, so the later one is refused
  PRICE_OUTSIDE_DAY_RANGE price outside [day_low, day_high] of the row (data consistency, not an exchange rule)
  DAY_RANGE_INVALID       day_high / day_low given but not both finite, positive and day_low <= day_high

Counting: ``counts`` counts findings, not rows. An out-of-band fill on the violating side gets BOTH
PRICE_OUTSIDE_BAND and LIMIT_BUY_ABOVE_UP / LIMIT_SELL_BELOW_DOWN: the LIMIT_* rows are a subset of the
PRICE_OUTSIDE_BAND rows. ``rows_with_findings`` counts rows. ``summary`` groups rows, rows with findings and findings
by code per scope, per year and per side. ``--rows`` adds ``row_status``: one entry per input row, in order, with its
1-based ``row`` index (the same index findings carry), the scope used and its status (ok | within_tolerance |
findings + the list of codes), to join back to the log. Band findings carry numbers too: limit_up, limit_down,
violated_limit, excess (price minus the violated limit, absolute, signed) and excess_pct (percent of that limit);
day-range findings carry day_high, day_low, violated_bound, excess and excess_pct the same way.
``summary.by_code`` lists the top TOP_CODES (20; ``--top-codes N``) codes by rows with findings (then rows within
tolerance), each with rows, rows_with_findings, within_tolerance and median_excess_pct (median |excess_pct| over the
code's rows outside the band or day range, flagged or tolerated); ``summary.codes_with_findings`` counts all such
codes. ``summary.within_tolerance_excess`` buckets every tolerated excess by |excess_pct|: <=0.1%, <=0.25%, <=0.5%,
<=1%, >1% (TOLERANCE_BUCKETS).

Model-price logs (backtests fill at quote ± slippage, not on the exchange grid):
  --no-tick                    skip PRICE_OFF_TICK (and the tick lookup)
  --band-tolerance-pct X       a fill outside the band (or the day's range) by at most X percent of the violated
                               bound is not a finding; it is counted in ``within_tolerance`` and shown in
                               ``row_status``. Default 0.
  --assume-seasoned            a row whose scope is derived and that has neither ``listing_day_index`` nor
                               ``list_date`` is treated as past every listing window; ``assumed_seasoned`` counts the
                               rows whose scope depended on it and ``row_status`` marks them.
  --assume-not-st              a row whose scope is derived and that carries no ``st`` / ``st_status`` cell is treated
                               as not ST / *ST when its scope cannot be chosen otherwise; ``assumed_not_st`` counts
                               the rows whose scope depended on it. An ST stock is then checked against the wider
                               ordinary band, so a fill beyond the ST band can pass unnoticed.
Any of these makes the run RELAXED: ``options`` in the output states what was used, ``rules_verified`` is false and
no stamp is issued (``stamp_withheld`` says why), because a stamp certifies a check with nothing relaxed. So does a row whose
``decimals`` cell is not the recorded tick (``decimals_override`` > 0): the caller changed the standard of the check.
The tolerance also absorbs small price-basis errors: rows of an affected stock that exceed a limit by less than the
tolerance pass. Read a relaxed run together with ``hints`` and ``summary.by_code``.

Exit codes: 0 = no findings under the options used (``clean``; in a relaxed run this is NOT a verification),
1 = findings, 2 = usage error (bad option, unreadable file). Scripts should read ``relaxed``, ``within_tolerance``
``assumed_seasoned`` and ``assumed_not_st`` from the JSON rather than rely on the exit code alone.

Tracking (not findings, never affect the stamp or the exit code): ``tracking`` counts the checked rows dated after
the ``tracked_through`` date of their market and scope (``rows_beyond_tracked_through``) and the rows whose market is not
tracked at all (``rows_untracked``; a row without a market counts here), and lists ``tracked_through`` per market seen.
Such rows were checked against rules carried forward past the date the official sources were last checked
for changes (docs/SCHEMA.md "Tracking registry"). Only rows the checks ran on are counted: not a row refused
before them (ROW_INVALID, MARKET_UNSUPPORTED, SCOPE_UNDETERMINED, SCOPE_CONTEXT_CONFLICT, ROWS_DISAGREE).

Hints (not findings, never affect the stamp): ``hints`` lists codes whose rows outside the band (source ``band``,
ratio = price / prev_close) or outside the day's range (source ``day_range``, ratio = price / violated day bound)
look like a price-basis mismatch, judged per code and source, whether the rows were flagged or tolerated:
  few_far          >= HINT_MIN_ROWS (3) rows beyond the bound by >= HINT_MIN_EXCESS_PCT (5%), all on one side;
  many_consistent  >= HINT_MANY_ROWS (20) rows on one side whose MEDIAN excess is >= HINT_MIN_MEDIAN_EXCESS_PCT (1.5%)
                   — catches small factors (1.05: the excess spreads from 0 to ~5%, median ~2.5%);
both also require the ratios to agree within a factor HINT_MAX_SPREAD (1.5, max / min). Slippage puts fills a few
tenths of a percent past a limit, so its median stays well under 1.5% however many rows there are, and one bad row
never fires. A hint can also mean a wrong scope (e.g. a 10%-band stock labelled with a 5% scope). Each hint lists the
first HINT_ROW_INDEXES (20) row indexes (all with ``--rows``) and the total in ``rows``.

``--strict`` is not a relaxation and not its opposite: it makes the checks use only records that are not
``unverified`` (``strict=True`` in Python). It is unrelated to fact bases and does not verify a security's
classification. A run with and a run without it can both be stamped, with different hashes.

Output: JSON with findings, counts, the dataset digest, and per-fact provenance for every row the checks ran on.
``row_status`` (``--rows`` / ``per_row=True``) includes ``facts`` for applicable keys asserted by the scope:
  code       board derived from a recognised A-share stock code (a 900… / 200… B-share code: main board) and
             consistent with the scope;
  supplied   stated by a context cell (including adapter tables) and consistent with the scope;
             NOT confirmed by Marina. A listing_day_index cell wins over list_date;
  list_date  listing-day bounds inferred from list_date satisfy every applicable assertion;
             list_date alone supports "past every listing window"
             only beyond LIST_DATE_MARGIN_DAYS (a longer suspension inside the first days would defeat it);
  declared   holds only because the log named the scope; Marina checked the fill against that scope's rule,
             but did not check this fact about the security;
  assumed    used to derive the scope under --assume-seasoned / --assume-not-st (already relaxed and unstamped).
Keys appearing only in when/unless qualifiers are not asserted facts. Scopes with no asserts have no facts.
``declared_facts`` is always present: rows with declared facts, counts by_fact and by_scope, the first 20 1-based
row_indexes, and a note explaining how to supply context (or list_date, or --st / --listing via marina-rules adapt).

A non-empty direct log with no findings, unread cells or relaxing options gets the weakest row basis:
  verified: every fact needed was supplied in row cells, with written scope and one MIC;
  as_inferred: otherwise scope, exchange or a fact used code allocation or list_date inference;
  as_declared: at least one fact rests only on naming a scope (takes precedence over inference).
The strings are rules-verified@<data>+core<core>:<hash32>, rules-checked-as-inferred@...,
and rules-checked-as-declared@... . rules_verified is true only for verified.
They describe rows as written, never the real security's listing date, ST status or code.
rows_by_basis counts checked rows. --rows shows fact bases: supplied, code, list_date, declared, assumed.
--format input has adapted provenance and is never stamped: write with marina-rules adapt -o FILE,
then check FILE. The resulting stamp is about FILE; source_sha256 traces the original export.

Fingerprint v4 (UTF-8, LF; full hash in stamp_sha256):
  sha256("marina-stamp/4\\n" + "core=" + core_version + "\\n" + "data=" + data_version + "\\n"
         + "digest=" + dataset_digest + "\\n" + "options=" + canonical_json(options) + "\\n"
         + "kind=" + stamp_kind + "\\n" + canonical_table_bytes)
Options JSON has sorted keys, compact separators and normalized decimal numbers. Only checking
options enter it; per_row and top_codes affect display only. The report echoes all options. The table has present standard columns in
standard order, then uninterpreted column names in UTF-8 byte order; rows retain input order.
Canonical cells preserve complete timestamps; numbers have no exponent or redundant zeros.
Tabs separate cells and LF separates lines, including the final LF. Backslash, tab, LF and CR
inside cells are escaped as \\\\, \\t, \\n and \\r. See docs/SCHEMA.md, Standard fill log v1.
Unknown named columns are allowed, listed in columns_not_interpreted and fully fingerprinted.
Near-miss known-column names yield COLUMN_NAME_AMBIGUOUS and no stamp; duplicate normalized
names are file errors. Existing known header case and padding aliases remain accepted.
"""
from __future__ import annotations

from .read import require, read_argument, read_rounding_decimals, argument_text

import hashlib
import json
import math
import sys
from dataclasses import asdict, dataclass
from decimal import (Context, Decimal, DecimalException, DivisionByZero, InvalidOperation,
                     Overflow, ROUND_HALF_EVEN, localcontext)
from functools import wraps
from functools import lru_cache

from . import (RuleConflict, _citation_impl as citation, dataset_digest, _limit_price_impl as limit_price, _market_prefix_for_impl as market_prefix_for, _record_at_impl as record_at, _scopes_impl as scopes, _tick_family_impl as tick_family,
               _tick_size_impl as tick_size, _tracked_through_impl as tracked_through, _tracked_scopes_impl as tracked_scopes, VERSION, __version__, MarketRequired, _rounding_tick,
               _statutory_fee_floor_impl as statutory_fee_floor)
from .equity import (LIST_DATE_MARGIN_DAYS, SECURITIES_EXCHANGES, all_context_keys, board_for_code,
                     checkable_scopes, code_digits, code_exchanges, context_keys, equity_scopes, listing_index_bounds,
                     listing_index_from_list_date, not_a_stock_code, pick_scope,
                     seasoned_listing_day_index, special_scope_facts)

from .read import ReadRow, read_records, read_csv_table, display_code, _safe_raw

CANON_VERSION = 2
CANON_FIELDS = ("date", "code", "side", "price", "prev_close", "scope", "market", "decimals", "fee", "turnover")
BAND_CHECKS = ("LIMIT_BUY_ABOVE_UP", "LIMIT_SELL_BELOW_DOWN", "PRICE_OUTSIDE_BAND")
DAY_RANGE_FIELDS = ("day_high", "day_low")
# Price-basis hint (see the module docstring). Two ways to fire, both per (code, source):
HINT_MIN_ROWS = 3                  # few_far: at least this many rows …
HINT_MIN_EXCESS_PCT = 5.0          # … each beyond the violated bound by at least this percent of it, all one side
HINT_MANY_ROWS = 20                # many_consistent: at least this many rows on one side …
HINT_MIN_MEDIAN_EXCESS_PCT = 1.5   # … whose median excess is at least this percent of the bound
HINT_MAX_SPREAD = 1.5              # both: max(price / reference) / min(price / reference) over the rows
HINT_ROW_INDEXES = 20              # row indexes listed per hint without --rows
TOP_CODES = 20                     # default length of summary.by_code
TOLERANCE_BUCKETS = (0.1, 0.25, 0.5, 1.0)   # summary.within_tolerance_excess: |excess_pct| <= each, then above
CONTEXT_ALIASES = {"st": "st_status"}
MAX_DECIMALS = 8                   # a ``decimals`` cell must be an integer from 0 to this
from . import registry, markets, read
B_SHARE_MARKETS = registry.ClassPrefixes("b_share")
STOCK_FAMILIES = registry.StockFamilies()
PRECHECK_REFUSALS = frozenset(('ROW_INVALID', 'SCOPE_UNDETERMINED', 'SCOPE_CONTEXT_CONFLICT',
                               'ROWS_DISAGREE', 'MARKET_UNSUPPORTED', 'MARKET_REQUIRED'))
PRECHECK_NOTE = 'Rows refused before the checks (' + ', '.join(sorted(PRECHECK_REFUSALS)) + ') are in neither count'
ROW_INVALID_OPENING = "need date, code, side (buy|sell), and finite numeric price and prev_close: "


@lru_cache(maxsize=None)
def READ_COLUMNS() -> frozenset:
    """The column names marina-check reads; any other column of the input is listed in ``columns_not_read``."""
    return frozenset(read.standard_columns())


@dataclass
class Finding:
    row: int
    code: str
    date: str
    check: str
    detail: str


def _finding(f: Finding, extra: dict | None = None) -> dict:
    d = asdict(f)
    d["code"] = display_code(d["code"])
    if extra:
        d.update(extra)
    return d


def _f(value):
    """Convert an admitted Decimal for the existing rule API's float arithmetic."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    raise TypeError("internal: numeric value did not pass the reading gate")


def _s(value) -> str:
    """Display a canonical value; never parse or trim an external cell."""
    if type(value) is int:
        return _safe_raw(value)  # Includes display-only foreign integer codes of unbounded size.
    return "" if value is None else str(value)


def canonical_row(r: dict) -> dict:
    """Legacy diagnostic spelling for unchanged findings; never used by v4 hashing."""
    if not isinstance(r, ReadRow):
        r = read_records([r])[0]
    c = {k: r.spelling.get(k, "") for k in CANON_FIELDS}
    c["scope"] = c["scope"] or "stock"  # existing unspecified-scope policy
    return c


def _off_tick(price: Decimal, tick: float) -> bool:
    """Exact arithmetic on the admitted price. The row boundary catches DecimalException."""
    t = Decimal(repr(tick))
    return t > 0 and price % t != 0


def _row_context(r: dict, keys=None) -> dict:
    """Non-empty scope-context cells of a row (registry keys, ``st`` → ``st_status``, plus ``list_date``), as written.
    ``keys`` defaults to the keys the stock scopes use (``context_keys()``), which is what a scope is chosen from."""
    keys = set(context_keys() if keys is None else keys) | {"list_date"}
    out = {}
    for k, v in r.items():
        if k is None:
            continue
        name = CONTEXT_ALIASES.get(k, k)
        if name in keys and _s(v) != "":
            out[name] = v
    return out


def row_problems(r: dict, c: dict, diagnostic=None) -> list:
    """What makes a row unusable before any rule is looked up: cells that cannot be read, and cells of the same row
    that state two different things. Each is a reason for ROW_INVALID; none is ever skipped or settled by picking one
    of the two.

    * ``date`` or ``code`` is empty;
    * ``date`` carries something after the day that is not a time (``2024-03-01XYZ``, ``2024-03-01 XYZ``;
      ``2024-03-01 09:31:00`` and ``2024-03-01T09:31`` are read as the day);
    * ``row_error`` is not empty: the adapter (``marina_rules.adapt``) found two columns, or the fills and a joined
      table, giving different values, or could not read a quantity it needed;
    * two columns give the same context key different values (``st`` and ``st_status``);
    * one of ``listing_event`` / ``event_day_index`` is given without the other;
    * ``list_date`` is not a date, or the trade is dated before it;
    * the code is a recognised A-share stock code (``board_for_code``) and the ``market`` cell names another
      exchange, or the ``board`` cell names another board."""
    bad = []
    raw_date = _s(r.get("date"))
    if not raw_date:
        bad.append("date is missing")
    if not c["code"]:
        bad.append("code is missing")
    err = diagnostic
    err = _s(err)
    if err:
        bad.append(f"the input does not make one statement about this fill: {err}")
    seen: dict = {}
    for k, v in r.items():
        if k is None or _s(v) == "":
            continue
        col = k
        name = CONTEXT_ALIASES.get(col, col)
        if name in seen and seen[name][1] != v:
            bad.append(f"columns {seen[name][0]!r} and {col!r} give {name} two values "
                       f"({seen[name][1]!r}, {_s(v)!r})")
        seen.setdefault(name, (col, v))
    ev, ev_day = seen.get("listing_event"), seen.get("event_day_index")
    if (ev is None) != (ev_day is None):
        have, lack = ("listing_event", "event_day_index") if ev is not None else ("event_day_index", "listing_event")
        bad.append(f"{have} is given without {lack}: an event without its day, or a day of no event, decides "
                   "nothing (give both or neither)")
    ld = seen.get("list_date")
    if ld is not None:
        iso = ld[1]
        if iso is None:
            bad.append(f"list_date {ld[1]!r} is not a date (YYYY-MM-DD or YYYYMMDD)")
        elif c["date"] and c["date"] < iso:
            bad.append(f"trade date {c['date']} is before list_date {iso}")
        elif c["date"] and seen.get("listing_day_index") is not None:
            # The cell wins over the list_date heuristics (a stock suspended inside its first days), but never over the
            # calendar: day 1 is the listing day, and d calendar days later the index is at most d + 1.
            n = seen["listing_day_index"][1]
            lo, hi = listing_index_bounds(c["date"], iso)
            if isinstance(n, int) and not isinstance(n, bool) and lo is not None and not lo <= n <= hi:
                bad.append(f"listing_day_index {n} is impossible {c['date']} with list_date {iso} "
                           f"(it can be {lo}" + ("" if lo == hi else f" to {hi}") + ")")
    digits = code_digits(c["code"])
    bm = board_for_code(digits) if digits else None
    home = bm[1] if bm is not None else B_SHARE_MARKETS.get(digits[:3]) if digits else None
    named = code_exchanges(c["code"])
    # only among the mainland securities exchanges: another market's row is MARKET_UNSUPPORTED or RULE_MISSING
    cells = set(c["market"].split("+")) if c["market"] else set()
    known = bool(cells) and cells <= SECURITIES_EXCHANGES
    if len(named) > 1:
        bad.append(f"code {c['code']!r} names two exchanges")
    elif named and home is not None and home not in named:
        bad.append(f"code {c['code']!r} names {next(iter(named))}, but {digits} is a {home} code")
    elif named and known and not named & cells:
        bad.append(f"market {c['market']!r} contradicts code {c['code']!r}, which names {next(iter(named))}")
    if bm is not None:
        if known and bm[1] not in cells:
            bad.append(f"market {c['market']!r} contradicts code {c['code']!r}, a {bm[1]} code")
        board = seen.get("board")
        if board is not None and board[1] != bm[0]:
            bad.append(f"board {board[1]!r} contradicts code {c['code']!r}, a {bm[0]} code")
    return bad


def derive_scope(r: dict, date: str, assume_seasoned: bool = False) -> tuple:
    """(scope, reason, relied_on_assumption) for a row whose scope cell is empty but which carries scope context;
    scope None = undetermined.

    Board comes from the ``board`` cell, else from ``board_for_code(code)``. ``listing_day_index`` comes from its cell,
    else from ``list_date`` when the trade is more than ``LIST_DATE_MARGIN_DAYS`` calendar days after it, else — only
    with ``assume_seasoned`` and only when the row has neither — the registry's post-window value
    (``seasoned_listing_day_index()``). ``relied_on_assumption`` is True when that assumption decided the scope."""
    raw = _row_context(r)
    list_date = raw.pop("list_date", None)
    ctx = dict(raw)
    special = special_scope_facts(ctx)
    if len(special) > 1:
        return None, ("the row states both an event first day and an unreformed share: no scope covers the two "
                      "together, and none is derived"), False
    if special:
        return None, ("explicit event/reform context requires a named scope: use " +
                      ", ".join(special.values()) + " (main board only)"), False
    if "board" not in ctx:
        bm = board_for_code(_s(r.get("code")))
        if bm is None:
            return None, f"no board given and code {_s(r.get('code'))!r} is not a recognised A-share stock code", False
        ctx["board"] = bm[0]
    note = ""
    if "listing_day_index" not in ctx and list_date is not None:
        idx, why = listing_index_from_list_date(date, list_date)
        if idx is None:
            res = pick_scope(date, **ctx)      # a scope that needs no listing index may still fit
            return res["scope"], f"{res['reason']}; {why}" if res["scope"] is None else res["reason"], False
        ctx["listing_day_index"] = idx
        note = f" (listing_day_index {'=' if idx == 1 else '≥'} {idx} from list_date: {why})"
    res = pick_scope(date, **ctx)
    if res["scope"] is None and assume_seasoned and "listing_day_index" not in ctx and list_date is None:
        res2 = pick_scope(date, **dict(ctx, listing_day_index=seasoned_listing_day_index()))
        if res2["scope"] is not None:
            return res2["scope"], res2["reason"] + " (--assume-seasoned: listing window assumed past)", True
    return res["scope"], res["reason"] + note, False


def _validate_tolerance(x) -> float:
    from .read import require, read_argument_number
    return require(read_argument_number(x, "band_tolerance_pct"))


def _median(xs: list):
    if not xs:
        return None
    ys = sorted(xs)
    n = len(ys)
    return ys[n // 2] if n % 2 else (ys[n // 2 - 1] + ys[n // 2]) / 2


def _bump(group: dict, key: str, row_checks: list, tol: bool) -> None:
    g = group.setdefault(key, {"rows": 0, "rows_with_findings": 0, "within_tolerance": 0, "findings": {}})
    g["rows"] += 1
    g["rows_with_findings"] += bool(row_checks)
    g["within_tolerance"] += tol
    for c in row_checks:
        g["findings"][c] = g["findings"].get(c, 0) + 1


def _bucket(pct: float) -> str:
    a = abs(pct)
    for b in TOLERANCE_BUCKETS:
        if a <= b + 1e-12:
            return f"<={b:g}%"
    return f">{TOLERANCE_BUCKETS[-1]:g}%"


def _st_unknown_hints(findings):
    from .adapt import ST_UNKNOWN_HINT
    rows = [f['row'] for f in findings if f['check'] == 'SCOPE_UNDETERMINED' and 'st_status' in f['detail']]
    return [{'hint': 'ST_STATUS_UNKNOWN', 'rows': rows, 'detail': ST_UNKNOWN_HINT}] if rows else []


def _basis_hints(out_of_range: dict, full: bool) -> list:
    """Price-basis hints from {(code, source): [(row, ratio, side, excess_pct)]} (see module docstring)."""
    hints = []
    for (code, source), items in out_of_range.items():
        rule = None
        far = [it for it in items if abs(it[3]) >= HINT_MIN_EXCESS_PCT - 1e-9]
        if len(far) >= HINT_MIN_ROWS and len({it[2] for it in far}) == 1 and _spread_ok(far):
            rule, sel = "few_far", far
        else:
            up = [it for it in items if it[2] == "up"]
            dn = [it for it in items if it[2] == "down"]
            side = up if len(up) >= len(dn) else dn
            if (len(side) >= HINT_MANY_ROWS and _median([abs(it[3]) for it in side]) >= HINT_MIN_MEDIAN_EXCESS_PCT - 1e-9
                    and _spread_ok(side)):
                rule, sel = "many_consistent", side
        if rule is None:
            continue
        n = len(sel)
        med = _median([it[1] for it in sel])
        mex = _median([abs(it[3]) for it in sel])
        idx = [it[0] for it in sel]
        ref = "prev_close" if source == "band" else "the day's high / low"
        where = "the band" if source == "band" else "the day's range"
        hints.append({"hint": "PRICE_BASIS_MISMATCH?", "code": code, "source": source, "rule": rule, "rows": n,
                      "median_excess_pct": round(mex, 4), "typical_factor": round(med, 4),
                      "row_indexes": idx if full else idx[:HINT_ROW_INDEXES],
                      "row_indexes_truncated": (not full) and n > HINT_ROW_INDEXES,
                      "message": f"{n} rows of {code} are {'above' if sel[0][2] == 'up' else 'below'} {where} by a median "
                                 f"{mex:.2f}% with price / {ref} ≈ {med:.4f}: this may indicate that price and "
                                 f"{'prev_close' if source == 'band' else 'day_high / day_low'} are on different price "
                                 "bases (adjusted vs unadjusted, or an ex-rights event applied with the wrong factor), or that "
                                 "the scope is wrong. A hint, not a finding."})
    return hints


def _spread_ok(items: list) -> bool:
    ratios = [it[1] for it in items]
    return min(ratios) > 0 and max(ratios) / min(ratios) <= HINT_MAX_SPREAD


def _uses_day_range(rows: list) -> bool:
    return any(_s(r.cells.get(k)) != "" for r in rows for k in DAY_RANGE_FIELDS)


def scope_conflict(r: dict, scope: str, date: str, code: str = "", market: str = "") -> tuple:
    """(check, detail) when what a row says about the instrument contradicts the scope its ``scope`` cell names,
    else None.

    A row may state its scope and also say what the instrument is: context cells (``board``, ``st`` / ``st_status``,
    ``listing_day_index``, ``fund_constituents`` … — every key some scope in the registry requires or asserts),
    ``list_date``, and the code itself. The explicit scope decides which rules are checked, so a row that says the
    instrument is something else (scope ``main_board`` with ``st_status`` true; scope ``ipo_first5_main`` on a
    ChiNext code) must stop, as ``contract.resolve`` refuses such context. Compared against the scope's ``asserts``
    in the registry:

    * the context cells the row supplies — a key the row leaves out is not demanded here;
    * ``list_date``, when ``listing_day_index`` is empty and the date decides the index: the trade is on it (listing
      day 1) or far enough after it to be past every listing window;
    * the board of a recognised A-share stock code (``board_for_code``), when the row has no ``board`` cell.

    * the kind of instrument the code is: a recognised A-share stock code under a scope that is not a stock scope
      (``convertible``, ``etf``, ``b_share`` …); a 900… / 200… B-share code under a scope that is not a B-share
      scope; a fund or bond code (5xxxxx, 1xxxxx) under a stock scope;
    * ``list_date`` inside the margin: the trade is at least one day after it, so not on listing day 1 — a scope
      that asserts listing day 1 is contradicted. Whether such a trade is still inside the first five trading days
      cannot always be told without a calendar (a suspension stretches them). Agreement with some possible indexes
      avoids a conflict; fact_bases separately requires agreement with every possible index for ``supplied``.

    A B-share code whose ``market`` cell names the other exchange is ROW_INVALID, as is a context cell that cannot
    be read. A scope that is not in the registry is left to RULE_MISSING."""
    from .contract import check_context   # late: contract imports this package
    reg = scopes().get(scope)
    if reg is None:
        return None
    digits = code_digits(code)
    security_class = registry.scope(scope).security_class
    home = B_SHARE_MARKETS.get(digits[:3]) if digits else None
    if home is not None:
        if market and market_prefix_for(market) == "cn" and home not in market.split("+"):
            return "ROW_INVALID", f"market {market!r} contradicts code {code!r}, a {home} B-share code"
        if registry.scope(scope).security_class != "b_share":
            return "SCOPE_CONTEXT_CONFLICT", (f"scope {scope!r} is not a B-share scope, but code {code!r} is a "
                                              f"{home} B-share code")
    if digits and board_for_code(digits) is not None and security_class != "stock":
        return "SCOPE_CONTEXT_CONFLICT", (f"scope {scope!r} is not a stock scope, but code {code!r} is an A-share "
                                          "stock code")
    if not_a_stock_code(code) and security_class == "stock":
        return "SCOPE_CONTEXT_CONFLICT", (f"scope {scope!r} is a stock scope, but code {code!r} is not a stock code "
                                          "(5xxxxx and 1xxxxx are funds and bonds)")
    raw = _row_context(r, all_context_keys())
    list_date = raw.pop("list_date", None)
    ctx, origin = dict(raw), {}
    asserts = reg.get("asserts") or {}
    for key, needed in special_scope_facts(ctx).items():
        if key not in asserts:
            return "SCOPE_CONTEXT_CONFLICT", (
                f"scope {scope!r} does not assert {key}, but the row's own context does; "
                f"use {needed} for the supported main-board case")
    if "listing_day_index" not in ctx and list_date is not None:
        idx, _why = listing_index_from_list_date(date, list_date)
        if idx is not None:
            ctx["listing_day_index"], origin["listing_day_index"] = idx, f" (from list_date {list_date})"
        else:
            # inside the margin the index is not known, but its range is: contradicted when no day in it fits
            lo, hi = listing_index_bounds(date, list_date)
            if lo is not None:
                fits = [k for k in range(lo, hi + 1)
                        if not any(x["key"] == "listing_day_index"
                                   for x in check_context(asserts, dict(ctx, listing_day_index=k), date)[1])]
                if not fits:
                    return "SCOPE_CONTEXT_CONFLICT", (
                        f"scope {scope!r} contradicts the row's own context: list_date {list_date} puts the trade on "
                        f"listing day {lo} to {hi}, none of which the scope allows; the scope is never chosen "
                        "against what the row says about the instrument")
    if "board" not in ctx:
        bm = board_for_code(digits) if digits else None
        if bm is not None:
            ctx["board"], origin["board"] = bm[0], f" (from code {code})"
    _missing, conflicts = check_context(asserts, ctx, date)
    if not conflicts:
        return None
    return "SCOPE_CONTEXT_CONFLICT", (
        f"scope cell says {scope!r} but the row itself contradicts it: " + "; ".join(
            f"{c['key']}={c['supplied']!r}{origin.get(c['key'], '')} where {scope} asserts {c['scope_asserts']!r}"
            for c in conflicts) +
        " — correct the scope, or leave the scope cell empty to have it chosen from the context")


def _bounds_satisfy(entries: list[dict], lo: int, hi: int) -> bool:
    """Every integer in inclusive listing bounds satisfies every applicable assertion.

    Check endpoints for ranges/equality and interior membership for in/not_in, without enumerating decades of days.
    """
    from .contract import _holds
    for e in entries:
        if not _holds(e, lo) or not _holds(e, hi):
            return False
        if "in" in e and len({v for v in e["in"] if v in range(lo, hi + 1)}) != hi - lo + 1:
            return False
        if any(v in range(lo, hi + 1) for v in e.get("not_in", [])):
            return False
    return True


def fact_bases(r: dict, scope: str, date: str, code: str, *, assumed: bool = False,
               not_st: bool = False) -> dict:
    """Basis of each applicable asserted key, for a row admitted to the checks (never a refused row)."""
    from .contract import _applies, _holds
    asserts = (scopes().get(scope) or {}).get("asserts") or {}
    if not asserts:
        return {}
    specs = {key: spec if isinstance(spec, list) else [spec if isinstance(spec, dict) else {"eq": spec}]
             for key, spec in asserts.items()}
    keys = set(asserts) | {key for entries in specs.values() for e in entries
                           for qualifier in ("when", "unless") for key in (e.get(qualifier) or {})}
    raw = _row_context(r, all_context_keys())
    list_date = raw.pop("list_date", None)
    ctx = {k: v for k, v in raw.items() if k in keys}
    bm = board_for_code(code)
    if bm is None and B_SHARE_MARKETS.get((code_digits(code) or "")[:3]):
        bm = (registry.code(code_digits(code)).board, B_SHARE_MARKETS[code_digits(code)[:3]])   # a 900… / 200… code is a main-board B share
    if bm is not None:
        ctx["board"] = bm[0]
    bounds = None
    if "listing_day_index" not in ctx and list_date is not None:
        lo, hi = listing_index_bounds(date, list_date)
        idx, _ = listing_index_from_list_date(date, list_date)
        if idx is not None:
            # The existing 60-day margin establishes a lower bound, not an exact index.
            lo = idx
            ctx["listing_day_index"] = idx
        if lo is not None:
            bounds = (lo, hi)
    if assumed:
        ctx["listing_day_index"] = seasoned_listing_day_index()
    if not_st:
        ctx["st_status"] = False
    facts = {}
    for key, entries in specs.items():
        # an entry conditioned on a key the row does not state (``when``) is not known NOT to apply: count it, so that
        # an undecidable condition errs towards ``declared``, never towards silence
        entries = [e for e in entries if _applies(e, ctx, date) or
                   (any(k not in ctx for k in (e.get("when") or {}))
                    and _applies({q: v for q, v in e.items() if q != "when"}, ctx, date))]
        if not entries:
            continue
        basis = "declared"
        if key == "board" and key not in raw and bm is not None and all(_holds(e, bm[0]) for e in entries):
            basis = "code"
        elif (key == "listing_day_index" and assumed) or (key == "st_status" and not_st):
            basis = "assumed"
        elif key in raw and all(_holds(e, ctx[key]) for e in entries):
            basis = "supplied"
        elif key == "listing_day_index" and bounds and _bounds_satisfy(entries, *bounds):
            basis = "list_date"
        facts[key] = basis
    return facts



_CHECK_CONTEXT = Context(prec=28, rounding=ROUND_HALF_EVEN, Emin=-999999, Emax=999999,
                         capitals=1, clamp=0, traps=[InvalidOperation, DivisionByZero, Overflow])


def _fixed_decimal_context(fn):
    @wraps(fn)
    def run(*args, **kwargs):
        with localcontext(_CHECK_CONTEXT):
            return fn(*args, **kwargs)
    return run


def _unread_detail(unread):
    details = "; ".join(f"{u.column}: {u.reason} ({u.raw})" for u in unread)
    if any(u.reason == 'exchange_alias_requires_adapter' for u in unread):
        remedies = []
        for u in unread:
            if u.reason == 'exchange_alias_requires_adapter':
                remedy = read.exchange_alias_remedy(u.raw)
                if remedy is None:  # bounded diagnostics may omit part of the original spelling
                    remedy = ('write six digits with market=<MIC>, write <six digits>.<MIC>, '
                              'or convert with marina-rules adapt')
                remedies.append(remedy)
        remedies = '; '.join(remedies)
        return "exchange aliases are not accepted in direct codes; " + remedies + ': ' + details
    for u in unread:
        if u.column == 'code' and u.reason == 'bad_code':
            remedy = read.exchange_alias_remedy(u.raw)
            if remedy is not None:
                return 'exchange nickname is not accepted in a direct code; ' + remedy + ': ' + details
    return (ROW_INVALID_OPENING if any(u.column in ('date', 'code', 'side', 'price', 'prev_close') for u in unread) else '') + details


def stamp_fingerprint(table, options, stamp_kind, *, core_version, data_version, digest):
    """V4 formula with explicit release inputs, also usable for historical pins."""
    canonical_options = options.canonical_json()
    envelope = (f'marina-stamp/4\ncore={core_version}\ndata={data_version}\ndigest={digest}\n'
                f'options={canonical_options}\nkind={stamp_kind}\n').encode('utf-8')
    return hashlib.sha256(envelope + read.canonical_table_bytes(table)).hexdigest()


def check_rows(rows, strict: bool = False, *, tick: bool = True, band_tolerance_pct: float = 0.0,
               per_row: bool = False, assume_seasoned: bool = False, top_codes: int = TOP_CODES,
               assume_not_st: bool = False) -> dict:
    """Check fills (see module docstring). ``tick=False`` skips PRICE_OFF_TICK; ``band_tolerance_pct`` > 0 lets a
    fill outside the band (or the day's range) by at most that percent of the violated bound pass (counted in
    ``within_tolerance``); ``assume_seasoned`` treats rows without listing information as past the listing window;
    ``assume_not_st`` treats rows without an ST cell as not ST when the scope cannot be chosen otherwise.
    Any of these makes the run relaxed: no stamp. ``per_row=True`` adds ``row_status`` and full hint row lists;
    ``top_codes`` sets the length of ``summary.by_code``.
    Python mappings have no row width: None is an empty cell (also JSON null / pandas missing values).
    To check CSV widths use marina-check FILE or check_rows(read_csv_table(path))
    (from marina_rules.read import read_csv_table);
    list(csv.DictReader(f)) has already discarded that information."""
    options = read.read_check_options(strict=strict, tick=tick, band_tolerance_pct=band_tolerance_pct,
                                      per_row=per_row, assume_seasoned=assume_seasoned,
                                      top_codes=top_codes, assume_not_st=assume_not_st)
    return check_table(read_records(rows), options)


# Exhaustive fact-basis classification. Assumptions always withhold the stamp.
FACT_BASIS_KINDS = {'supplied': 'verified', 'code': 'as_inferred', 'list_date': 'as_inferred',
                    'declared': 'as_declared', 'assumed': None}
STAMP_PREFIXES = {'verified': 'rules-verified', 'as_inferred': 'rules-checked-as-inferred',
                  'as_declared': 'rules-checked-as-declared'}


def _row_basis(r, facts):
    kinds = {FACT_BASIS_KINDS[value] for value in facts.values()}
    if 'as_declared' in kinds:
        return 'as_declared'
    elif 'as_inferred' in kinds or None in kinds or not r.get('scope') or not isinstance(
            read.market_selection(r.get('market')), markets.One):
        return 'as_inferred'
    elif kinds <= {'verified', None}:
        return 'verified'
    raise AssertionError('unclassified row basis')


def _check_rows_impl(rows, strict=False, **kwargs):
    """Compatibility internal entrance; no checking or stamping decisions here."""
    return check_table(read_records(rows), read.read_check_options(strict=strict, **kwargs))


@_fixed_decimal_context
def check_table(table, options):
    """The sole checking/stamping implementation; requires immutable reader results."""
    if not isinstance(table, read.Table) or not isinstance(options, read.CheckOptions):
        raise TypeError('check_table requires Table and CheckOptions from read.py')
    rows = table
    strict, tick, tol, per_row, assume_seasoned, top_codes, assume_not_st = (
        options.values[k] for k in ('strict', 'tick', 'band_tolerance_pct', 'per_row',
                                    'assume_seasoned', 'top_codes', 'assume_not_st'))
    rows_by_basis = dict.fromkeys(STAMP_PREFIXES, 0)
    day_range = _uses_day_range(rows)
    findings: list[dict] = []
    unread_cells = {}
    if not rows:
        findings.append(_finding(Finding(0, "", "", "NO_FILLS", "no fills were supplied")))
    from .adapt import column_name_hint
    for name, known in table.ambiguous_columns:
        findings.append(_finding(Finding(0, '', '', 'COLUMN_NAME_AMBIGUOUS',
            column_name_hint(name))))
    foreign = set(scopes("hk")) | set(scopes("us"))
    row_status: list[dict] = []
    summary: dict = {"by_scope": {}, "by_year": {}, "by_side": {}}
    per_code: dict = {}
    buckets: dict = {}
    out_of_range: dict = {}
    n_flagged = n_tol = n_assumed = n_not_st = 0
    n_dec = n_fee = n_no_fee = n_tick = n_no_tick = 0
    same_day: dict = {}                # (code, date) → (row, prev_close, scope, market) of its first checked row
    columns: dict = {}
    trk_beyond = trk_untracked = 0
    trk_dates: dict = {}
    declared_rows = 0
    declared_by_fact: dict = {}
    declared_by_scope: dict = {}
    declared_indexes: list = []
    for i, r in enumerate(rows, start=1):
        clash = r.clashes
        c = canonical_row(r)
        for k in DAY_RANGE_FIELDS:
            c[k] = r.spelling.get(k, "")
        for k in r:
            if k not in columns:
                columns[k] = None
        row_f: list[dict] = []
        within: list = []
        derived = assumed = not_st = False
        if r.unread:
            row_f.append(_finding(Finding(i, c["code"], c["date"], "ROW_INVALID",
                                          _unread_detail(r.unread)),
                                  {"unread": [asdict(u) for u in r.unread]}))
            for reason in dict.fromkeys(u.reason for u in r.unread):
                count = unread_cells.setdefault(reason, {"rows": 0, "first_rows": []})
                count["rows"] += 1
                if len(count["first_rows"]) < 5:
                    count["first_rows"].append(i)
        if not row_f:
            bad = [f"two columns are named {n!r} and their cells differ" for n in clash] + row_problems(r, c, r.get('row_error'))
            if bad:
                row_f.append(_finding(Finding(i, c["code"], c["date"], "ROW_INVALID",
                                              (ROW_INVALID_OPENING if not c["date"] or not c["code"] else "") + "; ".join(bad))))
        if not row_f and not _s(r.get("scope")) and _row_context(r):
            sc, why, assumed = derive_scope(r, c["date"], assume_seasoned)
            if sc is None and assume_not_st and "st_status" not in _row_context(r):
                sc2, why2, assumed2 = derive_scope(dict(r, st_status=False), c["date"], assume_seasoned)
                if sc2 is not None:
                    sc, why, assumed, not_st = sc2, why2 + " (--assume-not-st: no ST cell, taken as not ST)", assumed2, True
            derived = True
            if sc is None:
                row_f.append(_finding(Finding(i, c["code"], c["date"], "SCOPE_UNDETERMINED", why)))
            else:
                c["scope"] = sc
                # Allocation conventions only reject; an unknown code retains the old outcome.
                digits = code_digits(c["code"])
                allocation = registry.code(digits, c["date"])
                if allocation.security_class is not None and allocation.security_class != registry.scope(sc).security_class:
                    bad = scope_conflict(r, sc, c["date"], c["code"], c["market"])
                    kind = bad[0] if bad else "SCOPE_CONTEXT_CONFLICT"
                    detail = bad[1] if bad else (f"scope {sc!r} conflicts with allocation class {allocation.security_class}")
                    row_f.append(_finding(Finding(i, c["code"], c["date"], kind,
                        detail)))
        elif not row_f and _s(r.get("scope")):
            bad = scope_conflict(r, c["scope"], c["date"], c["code"], c["market"])
            if bad:
                row_f.append(_finding(Finding(i, c["code"], c["date"], bad[0],
                                              bad[1])))
        effective = c["market"] or None
        if not row_f and market_prefix_for(c["market"] or None) == "cn" and c["scope"] not in foreign:
            try:
                effective = markets.effective_exchange(code_digits(c["code"]),
                                                       read.market_selection(c["market"]), c["date"])
            except MarketRequired as exc:
                # not a disagreement between exchanges: the row's code does not tell which exchange it traded on
                asked = exc.values.get("requested")
                row_f.append(_finding(Finding(i, c["code"], c["date"], "MARKET_REQUIRED",
                    "the code does not say which exchange this row traded on"
                    + (f" (market names {asked})" if asked else " and the row names no market")
                    + "; name one exchange")))
            except ValueError as exc:
                row_f.append(_finding(Finding(i, c["code"], c["date"], "ROW_INVALID",
                                              str(exc))))
        if not row_f and _f(r.get("prev_close")) is not None:
            # Fills of one instrument on one day share one previous close and one scope. The instrument is the
            # code's digits on one exchange: a row that names no market is compared with the others of its digits,
            # rows that name different markets are different instruments.
            mine = (i, _f(r.get("prev_close")), c["scope"], effective)
            identity = r["code"] if type(r.get("code")) is int else code_digits(c["code"]) or c["code"]
            key = (identity, effective, c["date"])
            first = next(iter(same_day.setdefault(key, [])), None)
            if first is None:
                same_day[key].append(mine)
                first = mine
            diff = [n for n, a, b in (("prev_close", first[1], mine[1]), ("scope", first[2], mine[2]))
                    if (abs(a - b) > 1e-9 if n == "prev_close" else a != b)]
            if diff:
                row_f.append(_finding(Finding(i, c["code"], c["date"], "ROWS_DISAGREE",
                                              f"row {first[0]} is the same code on the same day with another " +
                                              ", ".join(f"{n} ({first[1 + ('prev_close', 'scope').index(n)]!r}"
                                                        f" there, {mine[1 + ('prev_close', 'scope').index(n)]!r} here)"
                                                        for n in diff) +
                                              ": one of the two rows is wrong, so neither can be taken as checked")))
        date, code, side, scope = c["date"], c["code"], c["side"], c["scope"]
        excesses: list = []
        flags: dict = {}
        facts: dict = {}
        if not row_f:
            try:
                result = _check_one(i, c, r, strict, tick, tol, row_f, within, foreign, out_of_range, excesses, effective)
                if result is None:  # explicit early refusal, with no checks counted
                    flags = {}
                elif isinstance(result, dict):
                    flags = result
                else:
                    raise TypeError('internal: invalid row-check result')
            except DecimalException as exc:
                row_f[:] = [_finding(Finding(i, c["code"], c["date"], "ROW_INVALID",
                                             "decimal arithmetic failed: " + type(exc).__name__))]
                within.clear()
                excesses.clear()
                for items in out_of_range.values():
                    items[:] = [item for item in items if item[0] != i]
                flags = {}
            n_dec += bool(flags.get("decimals_override"))
            if "fee_checked" in flags:
                n_fee += flags["fee_checked"]
                n_no_fee += not flags["fee_checked"]
                n_tick += flags["tick_checked"]
                n_no_tick += not flags["tick_checked"]
            if date and flags:   # rows the checks ran on; a row refused before them rests on no rule
                facts = fact_bases(r, scope, date, code, assumed=assumed, not_st=not_st)
                rows_by_basis[_row_basis(r, facts)] += 1
                declared = [k for k, basis in facts.items() if basis == "declared"]
                if declared:
                    declared_rows += 1
                    declared_by_scope[scope] = declared_by_scope.get(scope, 0) + 1
                    if len(declared_indexes) < 20:
                        declared_indexes.append(i)
                    for k in declared:
                        declared_by_fact[k] = declared_by_fact.get(k, 0) + 1
                mk = c["market"] or None
                key = (mk, scope)
                if key not in trk_dates:
                    trk_dates[key] = tracked_through(mk, scope)
                tt = trk_dates[key]
                if tt is None:
                    trk_untracked += 1
                elif date > tt:
                    trk_beyond += 1
        findings.extend(row_f)
        checks = [f["check"] for f in row_f]
        n_flagged += bool(checks)
        n_tol += bool(within)
        n_assumed += assumed
        n_not_st += not_st
        for w in within:
            b = _bucket(w["excess_pct"])
            buckets[b] = buckets.get(b, 0) + 1
        used = "undetermined" if derived and checks and checks[0] == "SCOPE_UNDETERMINED" else scope
        for grp, key in (("by_scope", used), ("by_year", date[:4] or "unknown"), ("by_side", side or "unknown")):
            _bump(summary[grp], key, checks, bool(within))
        pc_ = per_code.setdefault(code, {"rows": 0, "rows_with_findings": 0, "within_tolerance": 0, "_ex": []})
        pc_["rows"] += 1
        pc_["rows_with_findings"] += bool(checks)
        pc_["within_tolerance"] += bool(within)
        pc_["_ex"].extend(excesses)
        if per_row:
            st = {"row": i, "scope": used,
                  "status": "findings" if checks else ("within_tolerance" if within else "ok")}
            if checks:
                st["checks"] = checks
            if facts:
                st["facts"] = facts
            if within:
                st["within_tolerance"] = within
            if derived:
                st["scope_derived"] = True
            if assumed:
                st["assumed_seasoned"] = True
            if not_st:
                st["assumed_not_st"] = True
            if flags.get("decimals_override"):
                st["decimals_override"] = True
            if flags.get("fee_checked"):
                st["fee_checked"] = True
            if flags and not flags["tick_checked"]:
                st["tick_not_checked"] = True
            row_status.append(st)
    dg = dataset_digest()
    relaxations = options.relaxing(n_dec)
    relaxed = bool(relaxations)
    clean = not findings
    if table.provenance == 'adapted':
        withheld = "adapted input: write it with `marina-rules adapt -o FILE`, then check FILE"
    elif table.provenance == 'direct':
        if not rows:
            withheld = 'NO_FILLS: no fills were supplied.'
        elif table.ambiguous_columns:
            withheld = 'COLUMN_NAME_AMBIGUOUS: a column resembles a known column.'
        elif unread_cells:
            withheld = 'UNREAD_CELLS: at least one cell could not be read.'
        elif findings:
            withheld = 'FINDINGS: at least one check refused the log.'
        elif relaxations:
            withheld = 'RELAXED: checks were relaxed by ' + ', '.join(relaxations) + '.'
        elif sum(rows_by_basis.values()) == len(rows):
            withheld = None
        else:
            raise AssertionError('internal: clean row lacks a checked basis')
    else:
        raise AssertionError('unknown provenance')
    if withheld is not None:
        stamp_kind = None
    elif rows_by_basis['as_declared']:
        stamp_kind = 'as_declared'
    elif rows_by_basis['as_inferred']:
        stamp_kind = 'as_inferred'
    elif rows_by_basis['verified'] == len(rows) and rows:
        stamp_kind = 'verified'
    else:
        raise AssertionError('unclassified stamp kind')
    stamp = None
    stamp_text = None
    if stamp_kind is not None:
        stamp = stamp_fingerprint(table, options, stamp_kind, core_version=__version__,
                                  data_version=VERSION, digest=dg)
        stamp_text = f'{STAMP_PREFIXES[stamp_kind]}@{VERSION}+core{__version__}:{stamp[:32]}'
    counts: dict[str, int] = {}
    for f in findings:
        counts[f["check"]] = counts.get(f["check"], 0) + 1
    ranked = sorted(((k, v) for k, v in per_code.items() if v["rows_with_findings"] or v["within_tolerance"]),
                    key=lambda kv: (-kv[1]["rows_with_findings"], -kv[1]["within_tolerance"], kv[0]))
    summary["by_code"] = [{"code": k, "rows": v["rows"], "rows_with_findings": v["rows_with_findings"],
                           "within_tolerance": v["within_tolerance"],
                           "median_excess_pct": (round(_median(v["_ex"]), 4) if v["_ex"] else None)}
                          for k, v in ranked[:top_codes]]
    summary["codes_with_findings"] = sum(1 for v in per_code.values() if v["rows_with_findings"])
    order = [f"<={b:g}%" for b in TOLERANCE_BUCKETS] + [f">{TOLERANCE_BUCKETS[-1]:g}%"]
    summary["within_tolerance_excess"] = {b: buckets.get(b, 0) for b in order}
    out = {
        "marina_rules_version": VERSION, "code_version": __version__, "dataset_sha256": dg, "citation": citation(),
        "rows": len(rows), "findings": findings, "counts": counts, "unread_cells": unread_cells,
        "rules_verified": stamp_kind == "verified",
        "stamp": stamp_text,
        "stamp_sha256": stamp,
        "stamp_withheld": withheld,
        "rows_by_basis": rows_by_basis,
        "stamp_kind": stamp_kind,
        "declared_facts": {
            "rows": declared_rows, "by_fact": dict(sorted(declared_by_fact.items())),
            "by_scope": dict(sorted(declared_by_scope.items())), "row_indexes": declared_indexes,
            "note": "A declared fact holds only because the log named the scope: Marina checked the fill against "
                    "that scope's rule but did not check the fact. Supply context columns (or list_date, or --st / "
                    "--listing tables through marina-rules adapt) to check agreement; supplied means stated by the "
                    "log and consistent with the scope, not confirmed by Marina."},
        "disclaimer": "Checks fills against price-limit and fee rules only. Not a statement about "
                      "look-ahead bias, survivorship, capacity, or statistical validity.",
        "options": dict(options.values),
        "relaxed": relaxed, "clean": clean,
        "rows_with_findings": n_flagged, "within_tolerance": n_tol, "assumed_seasoned": n_assumed,
        "assumed_not_st": n_not_st,
        "decimals_override": n_dec,
        "fee_check": {"rows_checked": n_fee, "rows_not_checked": n_no_fee,
                      "note": "the fee is checked only on rows of an A-share stock scope that give both fee and "
                              "turnover, against the statutory components recorded for the day (stamp duty and "
                              "transfer fee of stocks; funds, convertible bonds and B shares pay other charges "
                              "and are not checked); for the other rows the result (and a "
                              "stamp) says nothing about fees. " + PRECHECK_NOTE},
        "tick_check": {"rows_checked": n_tick, "rows_not_checked": n_no_tick,
                       "note": "the price grid is checked against the tick Marina records for the row's instrument "
                               "family, exchange and date (in a strict run: a record that is not unverified). The "
                               "rows not checked are those with no such record (an A-share stock's limit prices "
                               "are then rounded at 0.01, known gap G-0005; any other instrument is RULE_MISSING "
                               "unless the row brings decimals), rows that bring their own decimals "
                               "(decimals_override), and every row of a "
                               "run without the tick check; for them the result (and a stamp) says nothing about "
                               "the price grid. " + PRECHECK_NOTE},
        "columns_not_interpreted": list(table.columns_not_interpreted),
        "columns_not_read": sorted(str(k) for k in columns
                                   if k is not None and k not in READ_COLUMNS()),
        "summary": summary,
        "hints": _basis_hints(out_of_range, per_row) + _st_unknown_hints(findings),
        "tracking": {"rows_beyond_tracked_through": trk_beyond, "rows_untracked": trk_untracked,
                     "tracked_through": {m: tracked_through(m or None) for m in sorted({k[0] or "" for k in trk_dates})},
                     # markets tracked per scope only (BJSE): tracked_through stays None for them, as before
                     "tracked_scopes": {m: tracked_scopes(m) for m in sorted({k[0] or "" for k in trk_dates})
                                        if m and tracked_through(m) is None and tracked_scopes(m)},
                     "note": "not findings: a row dated after its market's tracked_through, or on an untracked market, may "
                             "rest on rules carried forward past the date the official sources were last checked"},
    }
    if per_row:
        out["row_status"] = row_status
    if table.adapter_report_json is not None:
        out["adapter"] = json.loads(table.adapter_report_json)
    return out


def _excess(price: float, hi: float, lo: float) -> tuple:
    """(violated 'up'|'down', bound, excess, excess_pct) for a price outside [lo, hi]."""
    bound, which = (hi, "up") if price > hi else (lo, "down")
    excess = price - bound
    pct = excess / bound * 100 if bound else math.inf
    return which, bound, excess, pct


def _check_one(i: int, c: dict, r: ReadRow, strict: bool, tick_on: bool, tol: float, row_f: list, within: list, foreign: set,
               out_of_range: dict, excesses: list, effective: str) -> dict:
    """Run the checks on one canonical row, appending finding dicts to ``row_f`` and tolerated excesses to
    ``within``. Returns ``decimals_override`` (the row's ``decimals`` cell is not the recorded tick, so the row was
    checked on the caller's grid) and, when the row got as far as the fee check, ``fee_checked``."""
    date, code, side, scope = c["date"], c["code"], c["side"], c["scope"]
    add = lambda check, detail, extra=None: row_f.append(_finding(Finding(i, code, date, check, detail), extra))
    market = c["market"] or None
    if market_prefix_for(market) != "cn" or scope in foreign:
        # A-share tick, band and fee composition must never be applied to another market's fill.
        add("MARKET_UNSUPPORTED", f"marina-check covers China A-share fills only (market {market}, scope {scope})")
        return {}
    if scope not in registry.scope_names():
        add("RULE_MISSING", f"unknown scope {scope!r}; no rule can be selected")
        return {"fee_checked":False, "tick_checked":False, "decimals_override":False}
    market = markets.checking_market(read.market_selection(c["market"]), effective)
    price, pc = _f(r.get("price")), _f(r.get("prev_close"))
    fee, turnover = _f(r.get("fee")), _f(r.get("turnover"))
    dec = None                                                # None → tick from the dataset
    bad = []
    if not date:
        bad.append("date is missing")
    if not code:
        bad.append("code is missing")
    if side not in ("buy", "sell"):
        bad.append(f"side {c['side']!r} is not buy or sell")
    for name, v in (("price", price), ("prev_close", pc)):
        if v is None:
            bad.append(f"{name} {c[name]!r} is not a finite number")
        elif v <= 0:
            bad.append(f"{name} {c[name]!r} is not greater than 0")
    dec = r.get("decimals")
    # A cell that is present but unreadable is an invalid row, not an absent cell: skipping the fee check for
    # fee "nan" would pass a log that fee "0" fails.
    if c["fee"] and fee is None:
        bad.append(f"fee {c['fee']!r} is not a finite number")
    if c["turnover"] and (turnover is None or turnover < 0):
        bad.append(f"turnover {c['turnover']!r} is not a finite number >= 0")
    if bad:
        add("ROW_INVALID", ROW_INVALID_OPENING + "; ".join(bad))
        return {}
    # The recorded tick is looked up even when the row brings its own ``decimals``: an override is accepted as the
    # exchange's grid only when it IS the recorded one. Any other value (finer, coarser, or where the tick differs
    # by exchange and the row names none) is the caller's grid — the row is still checked on it, but the run is
    # relaxed and gets no stamp.
    recorded = conflict = None
    try:
        # The checker reports a family-grid check separately from board coverage.
        # Preserve that report even when the subsequent band refuses the board.
        tick_scope = markets.checking_tick_scope(scope, read.market_selection(market), date)
        recorded = tick_size(tick_scope, date, market, strict)
    except (RuleConflict, MarketRequired) as e:
        conflict = e
    except KeyError:
        recorded = None   # no tick recorded for this date (e.g. before 2006-07-01): cannot judge, not a finding
    override = tick_checked = False
    if dec is not None:
        basis = recorded
        if recorded is None and conflict is None:
            try:   # what limit_price would round at without the cell: 0.01 for an A-share stock before its first
                basis = _rounding_tick(scope, date, market, strict)   # tick record, nothing for any other family
            except LookupError:
                basis = None
        override = basis is None or not math.isclose(10.0 ** -dec, basis, rel_tol=1e-9)
    if dec is None and conflict is not None:
        if isinstance(conflict, MarketRequired) and conflict.records:
            ids = sorted(r.id for r in conflict.records)
            detail = (f"{len(ids)} records of tick_size/{tick_scope} in force on {date}: " + ", ".join(ids))
        else:
            detail = str(conflict)
        add("MARKET_REQUIRED", f"tick differs by exchange: {detail}")
    if tick_on:
        # tick: the instrument family's tick_size in force (or 10^-decimals when the row overrides rounding)
        tick = 10.0 ** -dec if dec is not None else recorded
        if tick is not None and _off_tick(r["price"], tick):
            add("PRICE_OFF_TICK", f"price {c['price']} is not a multiple of tick {tick}")
        tick_checked = recorded is not None and not override     # the grid checked is the recorded one
    try:
        band = limit_price(pc, scope, date, market=market, decimals=dec, strict=strict)
    except (RuleConflict, MarketRequired) as e:   # the band or its rounding differs by exchange and the row names none
        if not any(f["check"] == "MARKET_REQUIRED" for f in row_f):
            add("MARKET_REQUIRED", str(e))
        band = None
    except KeyError as e:
        if isinstance(e.__cause__, markets.NotForScope):
            from . import _miss_hint
            message = (f"no price_limit_pct/{scope} rule in force on {date}" + (" (strict)" if strict else "")
                       + _miss_hint("price_limit_pct", scope, market, date))
            add("RULE_MISSING", str(KeyError(message)))
        else:
            add("RULE_MISSING", str(e))
        band = None
    except ValueError as e:   # band rounds below one tick and the row carries no market: cannot judge
        add("MARKET_REQUIRED", str(e))
        band = None
    if band is not None:
        up, dn = band
        if not (dn - 1e-9 <= price <= up + 1e-9):
            which, lim, excess, pct = _excess(price, up, dn)
            nums = {"limit_up": up, "limit_down": dn, "violated_limit": "limit_" + which,
                    "excess": round(excess, 6), "excess_pct": round(pct, 6) if math.isfinite(pct) else None}
            if pc > 0:
                out_of_range.setdefault((code, "band"), []).append((i, price / pc, which, pct))
            if math.isfinite(pct):
                excesses.append(abs(pct))
            if tol > 0 and abs(pct) <= tol + 1e-9:
                within.append(dict(check="PRICE_OUTSIDE_BAND", **nums))
            else:
                if side == "buy" and price > up + 1e-9:
                    add("LIMIT_BUY_ABOVE_UP", f"price {price} > limit_up {up}", nums)
                if side == "sell" and price < dn - 1e-9:
                    add("LIMIT_SELL_BELOW_DOWN", f"price {price} < limit_down {dn}", nums)
                add("PRICE_OUTSIDE_BAND", f"{price} not in [{dn}, {up}]", nums)
    if c.get("day_high") or c.get("day_low"):
        hi, lo = _f(r.get("day_high")), _f(r.get("day_low"))
        if hi is None or lo is None or lo > hi + 1e-12 or lo <= 0:
            add("DAY_RANGE_INVALID", f"need finite day_low <= day_high, both > 0 (got {c.get('day_low')!r}, "
                                     f"{c.get('day_high')!r})")
        elif not (lo - 1e-9 <= price <= hi + 1e-9):
            which, b, excess, pct = _excess(price, hi, lo)
            nums = {"day_high": hi, "day_low": lo, "violated_bound": "day_" + ("high" if which == "up" else "low"),
                    "excess": round(excess, 6), "excess_pct": round(pct, 6)}
            out_of_range.setdefault((code, "day_range"), []).append((i, price / b, which, pct))
            excesses.append(abs(pct))
            if tol > 0 and abs(pct) <= tol + 1e-9:
                within.append(dict(check="PRICE_OUTSIDE_DAY_RANGE", **nums))
            else:
                add("PRICE_OUTSIDE_DAY_RANGE", f"{price} not in the day's range [{lo}, {hi}]", nums)
    fee_checked = False
    # The statutory components Marina records (stamp duty, transfer fee) are those of A-share stocks: a fund, a
    # convertible bond or a B share pays other charges, so its fee is not checked (and is counted as not checked).
    if fee is not None and turnover is not None and scope in registry.scope_names() and registry.scope(scope).security_class == "stock":
        try:
            stat = statutory_fee_floor(turnover, side, date, market, strict=strict)
            fee_checked = True
            if fee + 1e-6 < stat:
                add("FEE_BELOW_STATUTORY", f"fee {fee:.2f} < statutory minimum {stat:.2f}")
        except MarketRequired as e:
            add("MARKET_REQUIRED", str(e))
        except KeyError as e:
            add("RULE_MISSING", str(e))
    return {"decimals_override": override, "fee_checked": fee_checked, "tick_checked": tick_checked}


def scope_help() -> str:
    """The A-share scopes the checker accepts, generated from the registry (printed by --help / --list-scopes)."""
    eq = set(equity_scopes())
    lines = ["Scopes with a price-limit record (from data/cn/scopes.yaml; * = can be derived from context):"]
    for k, d in checkable_scopes().items():
        lines.append(f"  {'*' if k in eq else ' '} {k:<28} {d}")
    lines.append("Scope context columns read when the scope cell is empty: " +
                 ", ".join(sorted(set(context_keys()) | set(CONTEXT_ALIASES) | {"list_date"})) +
                 f" (st = st_status; list_date: past every listing window when more than {LIST_DATE_MARGIN_DAYS} "
                 "calendar days earlier)")
    return "\n".join(lines)


USAGE = ("usage: marina-check FILLS.csv [--strict] [--no-tick] [--band-tolerance-pct X] [--assume-seasoned]\n"
         "                    [--assume-not-st] [--rows] [--top-codes N]\n"
         "                    [--format NAME [--bars FILE --bars-format NAME] …]   (see: marina-rules adapt --help)\n"
         "       marina-check --list-scopes\n"
         "exit: 0 = no findings under the options used, 1 = findings, 2 = usage error")


from .cli import argument_parser, cli_errors, cli_value, CLIInputError


@cli_errors
def main(argv: list[str] | None = None) -> int:
    from . import adapt
    from .read import read_int, require
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv in (["-h"], ["--help"]):
        from .cli import help_text
        print(help_text(USAGE + "\n\n" + __doc__ + "\n" + scope_help()))
        return 0
    adapter, argv = cli_value(adapt.split_options, argv)
    parser = argument_parser("marina-check")
    parser.description = USAGE
    parser.add_argument("path", nargs="?")
    for flag in ("strict", "no-tick", "rows", "assume-seasoned", "assume-not-st", "list-scopes"):
        parser.add_argument("--" + flag, action="store_true")
    parser.add_argument("--band-tolerance-pct", default=0.0)
    parser.add_argument("--top-codes", default=TOP_CODES)
    ns = parser.parse_args(argv)
    if ns.list_scopes:
        if ns.path is not None or adapter != {"map": {}}:
            raise CLIInputError("--list-scopes takes no file or adapter options")
        print(scope_help())
        return 0
    if ns.path is None:
        raise CLIInputError("give exactly one fills file")
    paths = [ns.path]
    if ('encoding' in adapter or 'delimiter' in adapter) and 'format' not in adapter:
        raise CLIInputError('--encoding / --delimiter require --format; direct input is UTF-8 comma CSV')
    use_adapter = any(v for v in adapter.values())
    options = cli_value(read.read_check_options, strict=ns.strict, tick=not ns.no_tick,
                        band_tolerance_pct=ns.band_tolerance_pct, per_row=ns.rows,
                        assume_seasoned=ns.assume_seasoned, top_codes=ns.top_codes,
                        assume_not_st=ns.assume_not_st)
    report = None
    try:
        if use_adapter:      # an engine's export: rewrite it into checker rows first (marina_rules.adapt)
            rows, report = adapt.adapt_files(paths[0], adapter)
        else:
            rows = read_csv_table(paths[0])
    except OSError as e:
        print(f"marina-check: cannot read {e.filename or paths[0]}: {e.strerror}", file=sys.stderr); return 2
    except (ValueError, adapt.csv.Error) as e:
        print(f"marina-check: {e}", file=sys.stderr); return 2
    out = check_table(rows, options)
    print(json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if out["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
