"""MCP server: the rules, asked from an AI assistant over the Model Context Protocol (stdio).

    pip install "marina-rules[mcp]"      # the MCP Python SDK is an optional dependency (it needs Python 3.10+)
    marina-rules-mcp                     # or: marina-rules mcp | python -m marina_rules.mcp_server

Tools (all read-only and deterministic; no network, no files read or written beyond the packaged dataset):

  resolve          one rule on one trading day for one scope: the decision of ``marina_rules.contract.resolve``
  limit_price      limit-up / limit-down price from the previous close (``unlimited`` when no band applies)
  statutory_fees   stamp duty + transfer fee of one A-share stock fill, per component and summed
  coverage         can every (rule, day) of a window be answered for a scope?
  list_scopes      scopes of a market family (cn / hk / us) and the context each requires
  list_rules       rule names a scope holds, with their date ranges
  check_fills      check a small fill log (rows inline as JSON) against the rules of each day
  citation         the citation line and version of the dataset

Every answer carries ``citation``. Arguments the library refuses (a date not written ``YYYY-MM-DD``, an unknown side, a
rule with no record in force) come back as a tool error whose text says what to change; nothing is filled in.

The functions in this module up to ``build_server`` need no SDK and run on any supported Python: ``run_tool(name,
arguments)`` is the whole server minus the protocol, and is what the tests exercise on Python 3.9. ``build_server``
imports the SDK; ``main`` prints what to install (exit code 2) when it is missing.
"""
import math
import json
from .read import require, read_argument, read_argument_date, read_argument_number, read_argument_bool, unnamed_cell
import sys
from typing import Any, Callable, Dict, List, Optional, Union

SERVER_NAME = "marina-rules"
REGISTRY_NAME = "io.github.David-Marina/marina-rules"   # the MCP Registry name (server.json; README mcp-name line)
SDK_REQUIREMENT = "mcp>=2.3,<3"
INSTALL_HINT = 'pip install "marina-rules[mcp]"'
SKILL_URI = "marina-rules://skill"
MAX_ROWS = 500            # check_fills: rows per call
MAX_RULES = 50            # coverage: rule names per call
MAX_CONTEXT_KEYS = 32
MAX_ROW_KEYS = 40
MAX_NAME_LEN = 64         # rule / scope / market / context key / cell text
MAX_DATE_LEN = 32
from . import registry
MARKET_PREFIXES = registry.RegistryPrefixes()

Scalar = Union[str, int, float, bool, None]

SERVER_DESCRIPTION = (
    "Point-in-time rules with official citations: China equity/futures, HK, US. Handling/regulatory fees: "
    "SSE/SZSE stocks, convertibles, funds, REITs, B shares and BSE share handling fee; not recorded for the "
    "BSE regulatory fee, block trades or fixed-income platforms.")

INSTRUCTIONS = """\
Marina rules answers which exchange trading rule was in force on a given day, with the official source behind it:
China A-share price limits (涨跌停 / 涨跌幅限制, limit-up / limit-down), stamp duty (印花税), transfer fees, handling_fee_each_side (交易经手费) and regulatory_fee_each_side (证管费), tick size,
trading sessions and T+N; CFFEX / SHFE / INE / CZCE / GFEX futures margin, price limits and fees; Hong Kong and US
equity rules. Handling and regulatory fees cover SSE / SZSE stocks, convertibles, funds, REITs and B shares, and the
handling fee of BSE shares; bond and money-market ETFs have waived handling-fee records of their own (etf_bond,
etf_money). The BSE regulatory fee, BSE convertibles, block trades and fixed-income-platform terms are not recorded.
They are normally inside commission; add them separately only for a commission quoted net of them (规费另收).
Use it for backtest validation and point-in-time questions ("what was the ChiNext limit on 2020-08-21?").

It holds rules only: no prices, no ST or suspension lists, no index constituents, no trading calendar. Facts about a
security (board, ST status, listing day) come from the caller and are never guessed.

How to ask:
1. Names first: list_scopes, then list_rules for the scope. Ask only for rule names listed there.
2. For a whole backtest window, coverage first.
3. None means every scope exchange open on the query date; A+B requires agreement on both. MARKET_REQUIRED means name one exchange.
   Agreeing separate records have record_id null and sorted record_ids.
   resolve for one rule on one day: act on status DETERMINED only. MISSING_CONTEXT, OUT_OF_COVERAGE, MARKET_REQUIRED, CONFLICT,
   UNVERIFIED, NOT_YET_PUBLISHED, UNKNOWN_PUBLICATION and BEYOND_TRACKING mean stop and report; never substitute a
   value of your own. limit_price and statutory_fees compute prices and fees; check_fills checks a small fill log.
4. Dates are YYYY-MM-DD. Markets are ISO 10383 codes: XSHG (Shanghai), XSHE (Shenzhen), BJSE, XHKG, XNYS, XNAS,
   CCFX, XSGE, XINE, XZCE, GFEX.
5. Quote the citation line with every answer. Treat the exchange's own notice as authoritative.
The usage notes are the resource marina-rules://skill; its topics are marina-rules://skill/<topic>."""


class ToolFailure(Exception):
    """A tool call that cannot be answered as asked. The message is what the assistant reads; it says what to change
    or why there is no answer, and ends with the citation line of the dataset that was asked."""


# --------------------------------------------------------------------------------------------------- argument checks
def _text(name: str, v, *, max_len: int = MAX_NAME_LEN, optional: bool = False) -> Optional[str]:
    if name == "market":
        return require(read_argument(v, name, optional=optional))
    if v is None and optional:
        return None
    if isinstance(v, str):
        v = str.__str__(v)
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"{name} must be a non-empty string" + (" or null" if optional else ""))
    if len(v) > max_len:
        raise ValueError(f"{name} is longer than {max_len} characters")
    return v.strip()


def _date(name: str, v, *, optional: bool = False) -> Optional[str]:
    return require(read_argument_date(v, name, optional=optional))


def _number(name: str, v, *, positive: bool = True) -> float:
    return float(require(read_argument_number(v, name)))  # Preserve the MCP envelope's historical float representation.


def _flag(name: str, v) -> bool:
    return require(read_argument_bool(v, name))


def _scalar(name: str, v) -> Scalar:
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        if isinstance(v, float) and not math.isfinite(v):
            raise ValueError(f"{name} must be a finite number")
        return v
    if isinstance(v, str):
        if len(v) > MAX_NAME_LEN:
            raise ValueError(f"{name} is longer than {MAX_NAME_LEN} characters")
        return v
    raise ValueError(f"{name} must be a string, number, true/false or null, got {type(v).__name__}")


def _context(v) -> Optional[Dict[str, Scalar]]:
    if v is None:
        return None
    if not isinstance(v, dict):
        raise ValueError("context must be an object of {key: value}, e.g. {\"board\": \"main_board\", \"st_status\": true}")
    if len(v) > MAX_CONTEXT_KEYS:
        raise ValueError(f"context has more than {MAX_CONTEXT_KEYS} keys")
    from .read import read_context_mapping
    admitted = require(read_context_mapping(v))
    return {k: _scalar(f"context[{k!r}]", x) for k, x in admitted.items()}


def _rows(v):
    """Retain the MCP envelope cap; cells belong exclusively to the shared reading gate."""
    if not isinstance(v, list):
        raise ValueError("rows must be a JSON array of objects, one per fill")
    if len(v) > MAX_ROWS:
        raise ValueError(f"rows has {len(v)} fills; at most {MAX_ROWS} are checked per call; check the file with marina-check instead")
    for i, row in enumerate(v, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"row {i} is not an object")
        if len(row) > MAX_ROW_KEYS:
            raise ValueError(f"row {i} has more than {MAX_ROW_KEYS} columns")
        for key in row:
            if isinstance(key, str) and unnamed_cell(key, None) is not None:
                # A cell under an empty column name follows the row rule of check_rows: no cell when it is
                # empty, otherwise unnamed_column on that row.
                continue
            _text(f"row {i} column name", key)
    from .read import read_records
    return read_records(v)


# ------------------------------------------------------------------------------------------------------------- tools
def resolve(rule: str, trade_date: str, scope: str = "stock", market: Optional[str] = None,
            context: Optional[dict] = None, min_verification: str = "single-source", as_of: Optional[str] = None,
            require_tracked: bool = False) -> dict:
    from .contract import _resolve_impl as _resolve
    import marina_rules_core as mr
    d = _resolve(_text("rule", rule), _date("trade_date", trade_date), _text("scope", scope),
                 _text("market", market, optional=True), _context(context),
                 _text("min_verification", min_verification), as_of=_date("as_of", as_of, optional=True),
                 require_tracked=_flag("require_tracked", require_tracked))
    d["citation"] = mr._citation_impl()
    return d



def _calculation_record(rule, scope, date, market, strict, as_of, *, rounding=False):
    """Describe component evidence after complete prices have already agreed.

    Component values need not agree when their rounded price pairs do. Preserve
    all source IDs and expose per-exchange values rather than refusing that pair.
    """
    from dataclasses import replace
    import marina_rules_core as mr
    from . import markets, read
    exchanges = markets.exchanges_for(scope, read.market_selection(market), date)
    rows = {}
    for mic in exchanges:
        if rounding is True:
            rows[mic] = mr._rounding_record(scope, date, mic, strict, as_of)
        elif rounding is False:
            rows[mic] = mr._record_one_impl(rule, date, scope, mic, strict, as_of=as_of)
        else:
            raise TypeError('internal: expected boolean rounding flag')
    answer = markets.RuleAnswer(rows, scope)
    record = answer.record
    first = next(iter(rows.values()))
    if all((r.value, r.unit) == (first.value, first.unit) for r in rows.values()):
        return record, {}
    if any((r.value, r.unit) != (first.value, first.unit) for r in rows.values()):
        common = replace(record, value=None, unit=None, record_ids=tuple(r.id for r in answer.records))
        return common, {mic:{'value':r.value, 'unit':r.unit} for mic,r in rows.items()}
    raise AssertionError('unclassified component evidence')

def limit_price(prev_close: float, scope: str, date: str, market: Optional[str] = None, as_of: Optional[str] = None,
                strict: bool = False) -> dict:
    import marina_rules_core as mr
    prev_close = _number("prev_close", prev_close)
    scope, date = _text("scope", scope), _date("date", date)
    market, as_of = _text("market", market, optional=True), _date("as_of", as_of, optional=True)
    strict = _flag("strict", strict)
    band = mr._limit_price_impl(prev_close, scope, date, market, strict=strict, as_of=as_of)
    rec, band_values = _calculation_record("price_limit_pct", scope, date, market, strict, as_of)
    out = {"prev_close": prev_close, "scope": scope, "date": date, "market": market,
           "scope_basis": "declared",
           "scope_note": "The scope was chosen by the caller; Marina did not check that the security belonged "
                         "to it on that date."}
    if as_of is not None:
        out["as_of"] = as_of
    if band is None:
        out.update({"unlimited": True, "limit_up": None, "limit_down": None,
                    "note": "unlimited: no daily price limit applied to this scope on this date (record "
                            f"{rec.id}); this is a finding, not a missing value"})
    else:
        rnd, rounding_values = _calculation_record("limit_price_rounding", scope, date, market, strict, None, rounding=True)
        if rounding_values:
            how = "with each exchange's recorded rounding mode"
            out["rounding_by_exchange"] = rounding_values
        else:
            how = {"half_up_2dp": "half away from zero",
                   "toward_prev_close": "toward the previous close (limit-up down, limit-down up)"}[rnd.value]
        if getattr(rnd, "record_ids", ()):
            out["rounding_record_ids"] = list(rnd.record_ids)
        out.update({"unlimited": False, "limit_up": band[0], "limit_down": band[1],
                    "rounding": rnd.value, "rounding_record_id": rnd.id, "rounding_verification": rnd.verification,
                    "note": f"rounded {how} on the tick in force (record {rnd.id}); the scope must match the "
                            "security on that day (board, ST status, listing day), which this tool does not check: "
                            "use resolve with context for that"})
    if band_values:
        out["price_limit_pct_by_exchange"] = band_values
    if getattr(rec, "record_ids", ()):
        out["record_ids"] = list(rec.record_ids)
    out.update({"price_limit_pct": rec.value, "record_id": rec.id, "verification": rec.verification,
                "tracking": mr.markets.merge_tracking(mr.markets.tracking_dates("price_limit_pct", scope, date, mr.read.market_selection(market)), date=date), "citation": mr._citation_impl()})
    return out


def statutory_fees(turnover: float, side: str, date: str, market: Optional[str] = None) -> dict:
    from .cli import _fees_payload_impl as fees_payload
    turnover = _number("turnover", turnover)
    side = require(read_argument(side, "side"))
    return fees_payload(turnover, side, _date("date", date), _text("market", market, optional=True))


def coverage(market: str, scope: str, rules: List[str], start: str, end: str, as_of: Optional[str] = None,
             contract: Optional[str] = None, require_tracked: bool = False) -> dict:
    import marina_rules_core as mr
    if not isinstance(rules, list) or not rules:
        raise ValueError("rules must be a non-empty array of rule names (list_rules gives them)")
    if len(rules) > MAX_RULES:
        raise ValueError(f"rules has {len(rules)} names; at most {MAX_RULES} per call")
    names = [_text("rule", r) for r in rules]
    return mr._coverage_impl(_text("market", market), _text("scope", scope), names, _date("start", start),
                       _date("end", end), as_of=_date("as_of", as_of, optional=True),
                       contract=_text("contract", contract, optional=True),
                       require_tracked=_flag("require_tracked", require_tracked))


def list_scopes(market_prefix: str = "cn") -> dict:
    import marina_rules_core as mr
    from .cli import _scopes_payload_impl as scopes_payload
    market_prefix = require(read_argument(market_prefix, "market_prefix"))
    return {"market_prefix": market_prefix, "scopes": scopes_payload(market_prefix), "citation": mr._citation_impl()}


def list_rules(scope: str, market: Optional[str] = None, intervals: bool = False) -> dict:
    from .cli import _rules_payload_impl as rules_payload
    return rules_payload(_text("scope", scope), _text("market", market, optional=True), _flag("intervals", intervals))


def check_fills(rows: List[dict], strict: bool = False, tick: bool = True, band_tolerance_pct: float = 0.0,
                per_row: bool = False, assume_seasoned: bool = False, assume_not_st: bool = False,
                top_codes: int = 20) -> dict:
    from .check import check_table
    from .read import read_check_options, read_records
    options = read_check_options(strict=strict, tick=tick, band_tolerance_pct=band_tolerance_pct,
                                 per_row=per_row, assume_seasoned=assume_seasoned,
                                 assume_not_st=assume_not_st, top_codes=top_codes)
    return check_table(read_records(_rows(rows)), options)


def citation() -> dict:
    import marina_rules_core as mr
    from .contract import CONTRACT_VERSION
    return {"citation": mr._citation_impl(), "version": mr.VERSION, "code_version": mr.__version__,
            "dataset_sha256": mr.dataset_digest(), "contract_version": CONTRACT_VERSION,
            "note": "put the citation line in every result: it names the marina-rules version (the dataset), the "
                    "first 16 hex of the dataset digest and the marina-rules-core version (the code), so the answer "
                    "can be re-run against byte-identical rules"}


TOOLS: Dict[str, Callable[..., dict]] = {
    "resolve": resolve, "limit_price": limit_price, "statutory_fees": statutory_fees, "coverage": coverage,
    "list_scopes": list_scopes, "list_rules": list_rules, "check_fills": check_fills, "citation": citation,
}

DESCRIPTIONS = {
    "resolve": (
        "Which trading rule was in force on one trading day for one scope (point-in-time), as one decision with its "
        "official source: China A-share price limit 涨跌停 (price_limit_pct), stamp duty 印花税, transfer fee, "
        "handling_fee_each_side 交易经手费, regulatory_fee_each_side 证管费, tick "
        "size, trading sessions, T+N; futures margin and limits; Hong Kong and US rules. Only status DETERMINED carries "
        "a value (result). Handling/regulatory records cover SSE / SZSE stocks, convertibles, funds, REITs and B shares and the "
        "handling fee of BSE shares; the BSE regulatory fee, BSE convertibles, block trades and "
        "fixed-income-platform terms are not recorded. "
        "Any other status — MISSING_CONTEXT (supply the keys in missing_context via context), "
        "OUT_OF_COVERAGE, MARKET_REQUIRED, CONFLICT, UNVERIFIED, NOT_YET_PUBLISHED, UNKNOWN_PUBLICATION, BEYOND_TRACKING — means stop "
        "and report it: do not fill in a value yourself. alternatives lists rule or scope names that do exist. "
        "trade_date must be YYYY-MM-DD; market is an ISO 10383 code (XSHG, XSHE, BJSE, XHKG, XNYS, XNAS, CCFX, XSGE, "
        "XINE, XZCE, GFEX). Facts about the security (board, st_status, listing_day_index …) are the caller's: the "
        "dataset holds no ST list, prices or trading calendar."),
    "limit_price": (
        "Limit-up / limit-down price (涨停价 / 跌停价) of a China A-share or other price-limited scope on a date, from "
        "the previous close (or the exchange's ex-rights reference price), with exchange rounding and the one-tick "
        "floor. When no daily limit applied (e.g. the first five trading days of a main-board IPO since 2023-04-10), "
        "returns unlimited: true with null prices — a finding, not a gap. Common final prices are returned even when component "
        "parameters differ; price_limit_pct_by_exchange / rounding_by_exchange then preserve those parameters. "
        "date must be YYYY-MM-DD; pass market (XSHG / XSHE / "
        "BJSE) for exact rounding rules. The scope must be the security's scope on that day (list_scopes; ST and "
        "IPO scopes differ); scope_basis is declared: the caller chose the scope and Marina did not check the "
        "security's membership on that date. Use resolve to check supplied context for agreement."),
    "statutory_fees": (
        "Statutory fees of one China A-share stock fill (成交): stamp duty 印花税 of the side and transfer fee 过户费, "
        "per component with rate, record id and amount, and their sum (statutory_fee_floor). Handling and regulatory fees "
        "are recorded as separate rules (SSE / SZSE stocks, convertibles, funds, REITs, B shares; BSE share handling fee); "
        "the BSE regulatory fee, block trades and fixed-income-platform terms are not recorded. They are normally inside the "
        "contractual commission and are not part of this floor. Broker commission is not "
        "included, so a real fee is at least this. turnover is the fill's value in CNY; side is buy or sell; date "
        "YYYY-MM-DD; market XSHG / XSHE / BJSE (omit only when every component is recorded and equal on all stock-scope exchanges open on that date). A day with no "
        "rule in force is an error, never a guessed rate."),
    "coverage": (
        "Pre-flight for a backtest window (backtest validation): can every (rule, day) in [start, end) be answered "
        "for this market and scope? status complete / partial / unsupported, with the exact gaps, known_gap_ids, "
        "conflicts, the lowest verification level and the context the scope requires per security (required_context). "
        "Run it before simulating; do not discover gaps mid-run. Dates YYYY-MM-DD; end is exclusive; rules are names "
        "from list_rules."),
    "list_scopes": (
        "Scopes of one market family and the context each requires: cn = mainland China (A-share boards such as "
        "main_board, chinext, star, bse, st_main, IPO windows; ETFs, REITs, convertibles; CFFEX / SHFE / INE / CZCE / GFEX "
        "futures products), hk = Hong Kong, us = United States. Start here: a rule is answered only for a scope "
        "that exists."),
    "list_rules": (
        "Rule names the dataset holds for a scope (optionally on one market, ISO 10383 code), each with its first and "
        "last effective date — e.g. price_limit_pct, stamp_duty_sell, tick_size, session_schedule, margin_ratio. Ask "
        "for a rule only by a name listed here; a similar name is a different rule. intervals=true lists every "
        "interval. An empty result means the dataset holds nothing there, not that no rule exists."),
    "check_fills": (
        "Check a fill log (backtest validation) against price limits 涨跌停, ticks and statutory fees. "
        "Returns the same report as check_rows and marina-check. verified requires every needed fact, "
        "scope and single MIC in row cells; as_inferred uses scope/list_date/code-allocation inference; "
        "as_declared rests on a named scope for at least one fact. Only verified sets rules_verified. "
        "Stamps concern rows as written, not real listing dates, ST status or security codes. "
        "V4 hashes all cells, unknown columns, options, core/data versions and dataset digest. "
        "No stamp for findings, unread cells, zero rows, relaxing options or adapted provenance. "
        "Unknown columns are inventoried; ambiguous known-column spellings are refused. "
        "Use per_row for fact bases and rows_by_basis for counts; no guess replaces missing evidence."),
    "citation": (
        "The citation line and version of the rule dataset this server answers from (marina-rules version, dataset "
        "sha256, and the marina-rules-core version that reads it). Put it in any result built on these answers so it "
        "can be re-run against the same rules."),
}

TITLES = {
    "resolve": "Trading rule in force on a date (A-share, futures, HK, US)",
    "limit_price": "A-share limit-up / limit-down price on a date",
    "statutory_fees": "A-share statutory fees (stamp duty, transfer fee)",
    "coverage": "Trading-rule coverage of a backtest window",
    "list_scopes": "Trading-rule scopes (boards, products) and required context",
    "list_rules": "Trading rules held for a scope",
    "check_fills": "Check a backtest fill log against the rules of each day",
    "citation": "Citation of the trading-rule dataset",
}


def _citation_line() -> str:
    try:
        import marina_rules_core as mr
        return mr._citation_impl()
    except Exception:   # the dataset itself failed to load: report the original error, not this one
        return "rules: marina-rules (dataset not loaded)"


def run_tool(name: str, arguments: Optional[dict] = None) -> dict:
    """Call one tool as the server does, without the protocol: the JSON result, or ``ToolFailure`` with the text the
    assistant reads. ``ValueError`` / ``TypeError`` (an argument to change) and ``KeyError`` / ``LookupError`` (no
    answer in the dataset) become ``ToolFailure``; nothing becomes a successful result it is not."""
    from . import markets, RuleConflict, MarketRequired
    if name not in TOOLS:
        raise ToolFailure(f"unknown tool {name!r}; tools: {', '.join(TOOLS)}. {_citation_line()}")
    try:
        if arguments is None:
            supplied = {}
        elif isinstance(arguments, dict):
            supplied = arguments
        else:
            raise ValueError("arguments must be an object")
        return TOOLS[name](**supplied)
    except MarketRequired as e:
        raise ToolFailure(f"MARKET_REQUIRED: {e}. {json.dumps(markets.exception_fields(e), sort_keys=True)} {_citation_line()}") from e
    except RuleConflict as e:
        raise ToolFailure(f"conflict: {e} — a dataset error; do not pick one of the values. {_citation_line()}") from e
    except KeyError as e:   # includes NotYetPublished, PublicationUnknown, BeyondTracking, ContractRequired
        msg = e.args[0] if e.args else str(e)
        raise ToolFailure(f"not answered: {msg} — there is no value to use here; do not substitute one. "
                          f"{json.dumps(markets.exception_fields(e), sort_keys=True)} {_citation_line()}") from e
    except (ValueError, TypeError) as e:
        msg = str(e)
        raise ToolFailure(f"invalid argument: {msg}{'' if msg.endswith(('.', '?', '!')) else '.'} "
                          f"{_citation_line()}") from e


# ------------------------------------------------------------------------------------------------------- the server
class SDKMissing(ImportError):
    pass


def sdk_problem() -> Optional[str]:
    """None when a usable MCP SDK is importable; otherwise one line saying what to install."""
    py = "%d.%d" % sys.version_info[:2]
    if sys.version_info < (3, 10):
        return (f"marina-rules-mcp: the MCP server needs Python 3.10 or newer (the MCP Python SDK does not support "
                f"Python {py}); everything else in marina-rules works on this Python. With Python 3.10+: "
                f"{INSTALL_HINT}")
    try:
        from mcp.server import MCPServer  # noqa: F401
        from mcp.server.mcpserver.exceptions import ToolError  # noqa: F401
        from mcp.types import ToolAnnotations  # noqa: F401
    except ImportError as e:
        return (f"marina-rules-mcp: the MCP server needs the MCP Python SDK ({SDK_REQUIREMENT}), which is not "
                f"installed or too old ({e}). Install it with: {INSTALL_HINT} — everything else in marina-rules works "
                f"without it.")
    return None


def build_server():
    """The MCP server object (``mcp.server.MCPServer``). Raises ``SDKMissing`` when the SDK is not usable."""
    problem = sdk_problem()
    if problem:
        raise SDKMissing(problem)
    from mcp.server import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import ToolAnnotations
    from pydantic import Field
    from typing import Annotated
    import marina_rules_core as mr

    server = MCPServer(SERVER_NAME, title="Marina rules", description=SERVER_DESCRIPTION, instructions=INSTRUCTIONS,
                       website_url="https://github.com/David-Marina/marina-rules", version=mr.VERSION,
                       log_level="WARNING")
    hints = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

    def register(fn):
        name = fn.__name__

        def call(**kwargs):
            try:
                return run_tool(name, kwargs)
            except ToolFailure as e:
                raise ToolError(str(e)) from None
        server.add_tool(_with_signature(fn, call), name=name, title=TITLES[name], description=DESCRIPTIONS[name],
                        annotations=hints, structured_output=True)

    D = lambda text: Field(description=text)  # noqa: E731
    Date = Annotated[str, D("YYYY-MM-DD")]
    Market = Annotated[Optional[str], D("ISO 10383 market code: XSHG, XSHE, BJSE, XHKG, XNYS, XNAS, CCFX, XSGE, XINE, "
                                        "XZCE, GFEX; '+'-joined for a rule shared by two exchanges (XSHG+XSHE)")]
    AsOf = Annotated[Optional[str], D("YYYY-MM-DD: answer only from rules officially published by this date "
                                      "(no look-ahead on rule changes)")]
    Scope = Annotated[str, D("scope name from list_scopes, e.g. stock, main_board, chinext, star, st_main, cffex_if")]

    def resolve(rule: Annotated[str, D("rule name from list_rules, e.g. price_limit_pct, stamp_duty_sell, tick_size")],
                trade_date: Date, scope: Scope = "stock", market: Market = None,
                context: Annotated[Optional[dict[str, Scalar]], D(
                    "facts about the security that day, keyed by the scope's requires (board, st_status, "
                    "listing_day_index, issue_regime, contract …); never inferred")] = None,
                min_verification: Annotated[str, D("verified | single-source | unverified")] = "single-source",
                as_of: AsOf = None,
                require_tracked: Annotated[bool, D("refuse a value carried forward past the date the sources were "
                                                   "last checked (status BEYOND_TRACKING)")] = False) -> dict[str, Any]:
        ...

    def limit_price(prev_close: Annotated[float, D("previous close (or the exchange's ex-rights reference price), "
                                                   "unadjusted")],
                    scope: Scope, date: Date, market: Market = None, as_of: AsOf = None,
                    strict: Annotated[bool, D("refuse records whose verification is unverified")] = False
                    ) -> dict[str, Any]:
        ...

    def statutory_fees(turnover: Annotated[float, D("value of the fill in CNY (price x quantity)")],
                       side: Annotated[str, D("buy or sell")], date: Date,
                       market: Annotated[Optional[str], D("XSHG, XSHE or BJSE")] = None) -> dict[str, Any]:
        ...

    def coverage(market: Annotated[str, D("ISO 10383 market code, e.g. XSHE, XSHG, CCFX, XHKG, XNYS")],
                 scope: Scope, rules: Annotated[list[str], D(f"rule names from list_rules (at most {MAX_RULES})")],
                 start: Date, end: Annotated[str, D("YYYY-MM-DD, exclusive")], as_of: AsOf = None,
                 contract: Annotated[Optional[str], D("futures contract code, e.g. au2606, where rules differ by "
                                                      "contract")] = None,
                 require_tracked: Annotated[bool, D("count carry-forwards past the tracked date as partial")] = False
                 ) -> dict[str, Any]:
        ...

    def list_scopes(market_prefix: Annotated[str, D("cn (mainland China: A-shares and futures), hk or us")] = "cn"
                    ) -> dict[str, Any]:
        ...

    def list_rules(scope: Scope, market: Market = None,
                   intervals: Annotated[bool, D("list every effective interval instead of first / last date")] = False
                   ) -> dict[str, Any]:
        ...

    def check_fills(rows: Annotated[list[dict[str, Scalar]], D(
                        f"fills, at most {MAX_ROWS}: objects with date, code, side, price, prev_close, scope (or "
                        f"board / st_status / listing_day_index), market, optional fee, turnover, day_high, day_low")],
                    strict: Annotated[bool, D("refuse unverified records")] = False,
                    tick: Annotated[bool, D("check that prices are on the tick (false for model prices)")] = True,
                    band_tolerance_pct: Annotated[float, D("tolerate fills outside the band by at most this percent "
                                                           "(makes the run relaxed: no stamp)")] = 0.0,
                    per_row: Annotated[bool, D("add row_status, one entry per input row")] = False,
                    assume_seasoned: Annotated[bool, D("treat rows without listing information as past the listing "
                                                       "window (relaxed)")] = False,
                    assume_not_st: Annotated[bool, D("treat rows without an ST cell as not ST (relaxed)")] = False
                    ) -> dict[str, Any]:
        ...

    def citation() -> dict[str, Any]:
        ...

    for fn in (resolve, limit_price, statutory_fees, coverage, list_scopes, list_rules, check_fills, citation):
        register(fn)

    @server.resource(SKILL_URI, name="skill", title="Marina rules: usage notes for assistants (SKILL.md)",
                     description="How to ask: names first, pre-flight the window, supply context, stop on anything "
                                 "but DETERMINED, cite the dataset.", mime_type="text/markdown")
    def skill() -> str:
        return mr.skill_text()

    def add_topic(topic):
        @server.resource(f"{SKILL_URI}/{topic}", name=f"skill-{topic}", title=f"Marina rules: usage notes, {topic}",
                         description="A topic of the usage notes; the main resource says when to read it.",
                         mime_type="text/markdown")
        def read() -> str:
            return mr.skill_text(topic)

    for topic in mr._skill_topics():
        add_topic(topic)

    return server


def _with_signature(spec: Callable, impl: Callable) -> Callable:
    """``impl`` (which takes keyword arguments) presented with the name, signature and annotations of ``spec``, so the
    SDK derives the input and output schemas from ``spec``."""
    import functools
    import inspect
    wrapper = functools.wraps(spec)(lambda **kwargs: impl(**kwargs))
    wrapper.__signature__ = inspect.signature(spec)
    return wrapper


USAGE = """usage: marina-rules-mcp            (also: marina-rules mcp, python -m marina_rules.mcp_server)

Runs the Marina rules MCP server on stdio for an AI assistant (Model Context Protocol). It reads and writes nothing
but the protocol on stdin / stdout. Needs the MCP Python SDK: pip install "marina-rules[mcp]" (Python 3.10+).
Client configuration: {"mcpServers": {"marina-rules": {"command": "marina-rules-mcp"}}}"""


def main(argv: Optional[List[str]] = None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if a in (["-h"], ["--help"], ["help"]):
        print(USAGE)
        return 0
    if a:
        print(f"marina-rules-mcp: unexpected arguments {a!r} (the server speaks stdio only)\n\n{USAGE}", file=sys.stderr)
        return 2
    try:
        server = build_server()
    except SDKMissing as e:
        print(str(e), file=sys.stderr)
        return 2
    server.run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
