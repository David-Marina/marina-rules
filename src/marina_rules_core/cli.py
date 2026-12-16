"""One command line for the package: marina-rules <command> … or python -m marina_rules <command> ….

  query <rule> <date> <scope> [market] [--context k=v,k=v] [--min verified] [--as-of D] [--require-tracked]
                              one decision as JSON (marina_rules.contract.resolve); anything but DETERMINED is a stop.
                              The exit code is 0 for every decision: read status, not the exit code
  rules <scope> [market] [--intervals]
                              rule names the dataset holds for a scope: first date, last date, number of intervals
                              (--intervals lists every interval)
  scopes [cn|hk|us]           scope names, what each means and which context it requires
  fees <turnover> <buy|sell> <date> [market]
                              statutory fees of one A-share stock fill: components, records, and their sum
  check <fills.csv> […]       check a fill log against the rules (same as marina-check; --help for its options)
  adapt <trades.csv> […]      rewrite an engine's trade export (RQAlpha, vn.py, backtrader, 掘金, any table) into the
                              rows check reads, joining previous close / ST / listing dates from a data vendor's
                              tables (--help; --list-formats)
  capabilities [cn|hk|us]     everything that can be asked, as JSON
  schema                      JSON Schema of the decision returned by query
  skill [topic]               the usage notes shipped with the package (SKILL.md), or one of the topics they list
  version                     the citation line: data version, dataset digest, code version
  mcp                         run the MCP server on stdio, for AI assistants (needs: pip install "marina-rules[mcp]";
                              same as marina-rules-mcp)

Exit codes: 0 answered, 1 findings (check only), 2 usage error. Output is JSON except for adapt (CSV rows; its report is
JSON on stderr), skill, version and this help.
"""
from __future__ import annotations

from .read import require, read_argument, argument_text

import json
import sys



def _dump(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=1, allow_nan=False))


# The payloads below are shared with the MCP server (marina_rules.mcp_server): one answer shape for both front ends.
def scopes_payload(market_prefix: str) -> dict:
    """Admit a registry prefix at the public payload entry."""
    market_prefix = require(read_argument(market_prefix, "market_prefix"))
    return _scopes_payload_impl(market_prefix)


def _scopes_payload_impl(market_prefix: str) -> dict:
    """``marina-rules scopes``: scope → description and required context, for one market family (cn / hk / us)."""
    import marina_rules_core as mr
    return {k: {"description": v["description"], "requires": list(v["requires"])}
            for k, v in sorted(mr._scopes_impl(market_prefix).items())}


def rules_payload(scope: str, market: str | None = None, intervals: bool = False) -> dict:
    """``marina-rules rules``: rule names the dataset holds for a scope (compact unless ``intervals``)."""
    market = require(read_argument(market, 'market', optional=True))
    intervals = require(read_argument(intervals, 'intervals', optional=False))
    scope = argument_text(scope)
    return _rules_payload_impl(scope, market, intervals)


def _rules_payload_impl(scope: str, market: str | None = None, intervals: bool = False) -> dict:
    """Implementation of rules_payload for already-read arguments."""
    import marina_rules_core as mr
    mr.registry.scope(scope)
    have = mr._rules_for_impl(scope, market)
    shown = have if intervals else {k: {"from": v[0][0], "to": v[-1][1], "intervals": len(v)} for k, v in have.items()}
    out = {"scope": scope, "market": market, "rules": shown, "citation": mr._citation_impl()}
    if not have:
        known = set()
        for pfx in ("cn", "hk", "us"):
            known |= set(mr._scopes_impl(pfx))
        out["note"] = ("the dataset holds no rule for this scope" + (" on this market" if market else "")
                       + ("" if scope in known else "; the scope name is not in any registry"))
        close = mr.similar_names(scope, known)
        if close:
            out["similar_scopes"] = close
    from .equity import equity_scopes
    if have and scope in equity_scopes():
        families = mr.registry.storage_scopes("tick_size", scope, market)
        out["see_also"] = {"scopes": sorted({"stock", *families}),
                           "note": "an A-share board scope carries the price limit only; stamp duty, transfer fee, "
                                   "commission cap, sessions and holding period of the stock are recorded under these "
                                   "scopes — marina-rules rules stock"}
    return out


def fees_payload(turnover: float, side: str, date: str, market: str | None = None) -> dict:
    """``marina-rules fees``: statutory fees of one A-share stock fill. Raises KeyError (no rule in force) and
    ValueError (a date that is not YYYY-MM-DD) as ``statutory_fee_components`` does."""
    turnover = require(read_argument(turnover, 'turnover', optional=False))
    side = require(read_argument(side, 'side', optional=False))
    date = require(read_argument(date, 'date', optional=False))
    market = require(read_argument(market, 'market', optional=True))
    return _fees_payload_impl(turnover, side, date, market)


def _fees_payload_impl(turnover: float, side: str, date: str, market: str | None = None) -> dict:
    """Implementation of fees_payload for already-read arguments."""
    import marina_rules_core as mr
    comps = mr._statutory_fee_components_impl(turnover, side, date, market)
    return {"status": "DETERMINED", "turnover": turnover, "side": side, "date": date, "market": market,
            "components": comps, "statutory_fee_floor": mr._statutory_fee_floor_impl(turnover, side, date, market),
            "note": "statutory components only (stamp duty, transfer fee); commission is not included; a component "
                    "with amount null is charged on par value and is left out of the sum",
            "citation": mr._citation_impl()}


class CLIInputError(ValueError):
    """A refused CLI argument, distinct from an internal ValueError."""


class CLIHelp(Exception):
    """Explicit help request, not an arbitrary SystemExit from command code."""


def cli_value(fn, *args, **kwargs):
    """Catch ValueError only at an explicit input/previously guarded API call."""
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        raise CLIInputError(str(exc)) from None


def help_text(text):
    """Render shared module documentation as plain command-line help."""
    return text.replace('``', '')


def argument_parser(prog):
    import argparse
    class Parser(argparse.ArgumentParser):
        def format_help(self):
            return help_text(super().format_help())

        def error(self, message):
            raise CLIInputError(message)

        def exit(self, status=0, message=None):
            if status == 0:
                raise CLIHelp()
            raise CLIInputError(message or "invalid arguments")

        def _get_values(self, action, arg_strings):
            if action.option_strings:
                if action in self._seen_options:
                    self.error("option given more than once: " + action.option_strings[-1])
                self._seen_options.add(action)
            return super()._get_values(action, arg_strings)

        def parse_args(self, args=None, namespace=None):
            self._seen_options = set()
            arguments = list(sys.argv[1:] if args is None else args)
            want_help = any(arg in ("-h", "--help") for arg in arguments)
            required = [action for action in self._actions if action.required]
            if want_help:
                for action in required:
                    action.required = False
            try:
                parsed = super().parse_args(arguments, namespace)
            finally:
                for action in required:
                    action.required = True
            if parsed._help:
                self.print_help()
                self.exit(0)
            return parsed
    parser = Parser(prog=prog, allow_abbrev=False, add_help=False)
    parser.add_argument("-h", "--help", action="store_true", dest="_help", help="show this help message and exit")
    return parser


def cli_errors(fn):
    from functools import wraps
    @wraps(fn)
    def run(argv=None):
        try:
            return fn(argv)
        except CLIInputError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        except CLIHelp:
            return 0
    return run


@cli_errors
def main(argv: list[str] | None = None) -> int:
    import marina_rules_core as mr
    a = list(sys.argv[1:] if argv is None else argv)
    if not a:
        print(help_text(__doc__.strip()))
        return 0
    cmd, rest = a[0], a[1:]
    if cmd in ("-h", "--help", "help"):
        argument_parser("marina-rules help").parse_args(rest)
        print(help_text(__doc__.strip()))
        return 0
    if cmd in ("query", "check", "adapt", "mcp"):
        from . import contract, check, adapt, mcp_server
        return {"query": contract.main, "check": check.main, "adapt": adapt.main, "mcp": mcp_server.main}[cmd](rest)
    parser = argument_parser("marina-rules " + cmd)
    if cmd in ("scopes", "capabilities"):
        parser.add_argument("market_prefix", nargs="?", default="cn")
        ns = parser.parse_args(rest)
        from .read import require, read_argument
        prefix = cli_value(require, read_argument(ns.market_prefix, "market_prefix"))
        if cmd == "scopes":
            from .read import require, read_argument
            _dump(_scopes_payload_impl(prefix))
        elif cmd == "capabilities":
            from .contract import _capabilities_impl
            _dump(_capabilities_impl(prefix))
        else:
            raise AssertionError("unhandled registry command")
        return 0
    if cmd == "skill":
        parser.add_argument("topic", nargs="?")
        print(cli_value(mr.skill_text, parser.parse_args(rest).topic))
        return 0
    if cmd in ("schema", "version"):
        parser.parse_args(rest)
        if cmd == "schema":
            from .contract import contract_schema
            _dump(contract_schema())
        elif cmd == "version":
            print(mr._citation_impl())
        else:
            raise AssertionError("unhandled metadata command")
        return 0
    if cmd == "rules":
        parser.add_argument("scope")
        parser.add_argument("market", nargs="?")
        parser.add_argument("--intervals", action="store_true")
        ns = parser.parse_args(rest)
        from .read import require, read_argument
        market = cli_value(require, read_argument(ns.market, "market", optional=True))
        _dump(cli_value(_rules_payload_impl, ns.scope, market, ns.intervals))
        return 0
    if cmd == "fees":
        parser.add_argument("turnover")
        parser.add_argument("side")
        parser.add_argument("date")
        parser.add_argument("market", nargs="?")
        ns = parser.parse_args(rest)
        try:
            payload = cli_value(fees_payload, ns.turnover, ns.side, ns.date, ns.market)
        except mr.MarketRequired as exc:
            _dump({"status":"MARKET_REQUIRED", **{k:v for k,v in mr.markets.exception_fields(exc).items() if k != "values"}, "market_values":exc.values, "reason":str(exc), "citation":mr._citation_impl()})
            return 0
        except KeyError as exc:
            _dump({"status": "OUT_OF_COVERAGE", **mr.markets.exception_fields(exc), "reason": exc.args[0] if exc.args else str(exc), "citation": mr._citation_impl()})
            return 0  # A structured decision, as documented (inspect status).
        _dump(payload)
        return 0
    raise CLIInputError(f"unknown command {cmd!r}")


if __name__ == "__main__":
    raise SystemExit(main())
