"""Futures, Hong Kong and US stocks: the question a backtest must ask, and what a hard-coded constant answers.

    python examples/markets.py

Every row of INVENTED below is made up: the instruments, the previous settlement and closing prices, the
reference price and the turnover are round numbers chosen for the arithmetic, not prices that traded. (Vendor and
exchange price data may not be redistributed, so none is used here.) The dates and contract codes are real ones,
because the rules are looked up for them.

For each row the script prints the constant a backtest would have hard-coded (the rule read once, on the day named,
and kept), then Marina's answer for the trade date with the record it comes from; or, where Marina has no single
answer, its refusal: the status, the reason in short and the known gaps it names. Every rule value printed comes
from the library (``marina_rules`` and ``marina_rules.contract.resolve``); the script only does the arithmetic of
applying it to the invented price. This is not a backtest and says nothing about how often such cases occur.

The fill checker and scripts/audit_bars.py check China A-share fills only; nothing here checks a fill.
"""
from __future__ import annotations

import os
import sys
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import marina_rules as mr  # noqa: E402
from marina_rules.contract import resolve  # noqa: E402

# One row per question. "price" / "turnover" are INVENTED numbers (not market data). "constant_day" is the day the
# hard-coded constant was read from the rules; "date" is the trade date of the question.
INVENTED = [
    {"market": "China futures (SHFE)", "case": "limit", "label": "Copper: limit prices on a previous settlement of 10000",
     "scope": "shfe_cu", "exchange": "XSGE", "price": "10000", "constant_day": "2024-06-03", "date": "2025-01-27"},
    {"market": "China futures (SHFE)", "case": "limit", "label": "Copper: limit prices after the last recorded band",
     "scope": "shfe_cu", "exchange": "XSGE", "price": "10000", "constant_day": "2024-06-03", "date": "2026-11-02"},
    {"market": "China futures (SHFE)", "case": "fee", "label": "Alumina: exchange fee on a turnover of 1000000, contract ao2509",
     "scope": "shfe_ao", "exchange": "XSGE", "turnover": "1000000", "constant_day": "2025-06-03",
     "constant_contract": "ao2510", "date": "2025-06-03", "contract": "ao2509"},
    {"market": "China futures (SHFE)", "case": "fee", "label": "Alumina: the same fee asked without a contract",
     "scope": "shfe_ao", "exchange": "XSGE", "turnover": "1000000", "constant_day": "2025-06-03",
     "constant_contract": "ao2510", "date": "2025-06-03", "contract": None},
    {"market": "Hong Kong", "case": "hk_daily", "label": "A stock: daily price limit",
     "scope": "hk_stock", "exchange": "XHKG", "constant_day": "2025-06-03", "date": "2025-06-03"},
    {"market": "Hong Kong", "case": "hk_auction", "label": "A stock: order price band in the first stage of the pre-opening auction, previous close 20.00",
     "scope": "hk_stock", "exchange": "XHKG", "price": "20.00", "constant_day": "2025-06-03", "date": "2025-06-03"},
    {"market": "Hong Kong", "case": "hk_auction", "label": "A stock: the same band asked for 2019",
     "scope": "hk_stock", "exchange": "XHKG", "price": "20.00", "constant_day": "2025-06-03", "date": "2019-06-03"},
    {"market": "Hong Kong", "case": "hk_tick", "label": "A stock: price step at a price of 15.00",
     "scope": "hk_stock", "exchange": "XHKG", "price": "15.00", "constant_day": "2026-12-01", "date": "2025-06-03"},
    {"market": "United States", "case": "luld", "label": "A Tier 2 stock listed on Nasdaq: LULD band at 15:50, reference price 40.00",
     "scope": "us_stock", "exchange": "XNAS", "price": "40.00", "tier": "tier_2", "time": "15:50",
     "constant_day": "2025-06-03", "date": "2019-06-03"},
    {"market": "United States", "case": "luld", "label": "The same stock and time in 2025",
     "scope": "us_stock", "exchange": "XNAS", "price": "40.00", "tier": "tier_2", "time": "15:50",
     "constant_day": "2025-06-03", "date": "2025-06-03"},
    {"market": "United States", "case": "hours", "label": "A stock listed on Nasdaq: extended trading hours",
     "scope": "us_stock", "exchange": "XNAS", "constant_day": "2025-06-03", "constant_exchange": "XNAS",
     "date": "2025-06-03"},
    {"market": "United States", "case": "hours", "label": "A stock listed on NYSE: extended trading hours",
     "scope": "us_stock", "exchange": "XNYS", "constant_day": "2025-06-03", "constant_exchange": "XNAS",
     "date": "2025-06-03"},
]


def _ask(rule: str, row: dict, date: str, contract: str | None = None, exchange: str | None = None) -> dict:
    return resolve(rule, date, row["scope"], exchange or row["exchange"],
                   context={"contract": contract} if contract else None)


def _value(decision: dict):
    if decision["status"] != "DETERMINED":
        raise ValueError(f"expected an answer, got {decision['status']}: {decision['reason']}")
    return decision["result"]["value"]


def _d(x) -> Decimal:
    return Decimal(str(x))


def _money(x: Decimal) -> str:
    """Two decimals; every amount here is exact at two decimals (anything finer raises)."""
    q = x.quantize(Decimal("0.01"))
    if q != x:
        raise ValueError(f"{x} is not exact at two decimals")
    return format(q, "f")


def _band(price: Decimal, pct) -> tuple:
    """(upper, lower) of a symmetric band of pct around price, before any rounding to the price step."""
    return price * (1 + _d(pct)), price * (1 - _d(pct))


def _in_bracket(bracket: dict, price: Decimal) -> bool:
    """A bracket of a price table: bounds ge / gt (lower) and le / lt (upper); other keys are its values."""
    tests = {"ge": lambda b: price >= b, "gt": lambda b: price > b, "le": lambda b: price <= b, "lt": lambda b: price < b}
    return all(tests[k](_d(v)) for k, v in bracket.items() if k in tests)


def _bracket(table: list, price: Decimal) -> dict:
    hits = [b for b in table if _in_bracket(b, price)]
    if len(hits) != 1:
        raise ValueError(f"{len(hits)} brackets of the table hold the price {price}")
    return hits[0]


def _luld(value: dict, tier: str, price: Decimal, time: str) -> tuple:
    """(percentage applied, upper, lower) of an LULD band: the bracket of the reference price, doubled inside one of
    its windows. abs_cap: the lesser of the cap and pct times the price, doubled with it."""
    b = _bracket(value[tier], price)
    doubled = any(start <= time < end for start, end in b["doubled"])
    factor = 2 if doubled else 1
    width = price * _d(b["pct"])
    if "abs_cap" in b:
        width = min(width, _d(b["abs_cap"]))
    width *= factor
    return _d(b["pct"]) * factor, price + width, price - width


def _refusal(decision: dict) -> str:
    gaps = ", ".join(decision["known_gap_ids"]) or "none"
    missing = ", ".join(decision["missing_context"])
    head = decision["reason"].split("; ")[0]
    return (f"REFUSED {decision['status']}" + (f" (missing context: {missing})" if missing else "")
            + f": {head}; known gaps: {gaps}")


def _answer(decision: dict, text: str) -> str:
    warn = f" [warnings: {', '.join(decision['warnings'])}]" if decision["warnings"] else ""
    rid = decision["record_id"] or ", ".join(decision.get("record_ids") or [])
    return f"{text}   <- {rid}{warn}"


def case(row: dict) -> dict:
    """One row: the question, the constant and Marina's answer (or refusal), as printable text and as values."""
    kind, date = row["case"], row["date"]
    out = {"label": row["label"], "market": row["market"], "date": date, "constant_day": row["constant_day"]}
    if kind == "limit":
        rule = "price_limit_pct_of_prev_settlement"
        price = _d(row["price"])
        const = _value(_ask(rule, row, row["constant_day"]))
        out["constant"] = (const, *_band(price, const))
        out["constant_text"] = f"{const} of the previous settlement: {_money(out['constant'][1])} / {_money(out['constant'][2])}"
        got = _ask(rule, row, date)
    elif kind == "fee":
        rule = "trans_fee_rate"
        turnover = _d(row["turnover"])
        const = _value(_ask(rule, row, row["constant_day"], contract=row["constant_contract"]))
        out["constant"] = (const, turnover * _d(const))
        out["constant_text"] = (f"{const} of turnover (the rate of {row['constant_contract']}, for every contract): "
                                f"{_money(out['constant'][1])}")
        got = _ask(rule, row, date, contract=row["contract"])
    elif kind == "hk_daily":
        rule = "price_limit_pct"
        const = mr.rule_at("price_limit_pct", row["constant_day"], "main_board", "XSHG")
        out["constant"] = (const,)
        out["constant_text"] = f"{const} (the mainland main-board band, carried over to Hong Kong)"
        got = _ask(rule, row, date)
    elif kind == "hk_auction":
        rule = "opening_auction_limit_pct"
        const = _value(_ask("price_limit_pct", row, row["constant_day"]))
        out["constant"] = (const,)
        out["constant_text"] = f"{const} (the daily limit, so no band in the auction either)"
        got = _ask(rule, row, date)
    elif kind == "hk_tick":
        rule = "tick_size_table"
        price = _d(row["price"])
        const = _bracket(_value(_ask(rule, row, row["constant_day"])), price)["tick"]
        out["constant"] = (const,)
        out["constant_text"] = f"{const} (the table in force on {row['constant_day']})"
        got = _ask(rule, row, date)
    elif kind == "luld":
        rule = "luld_band"
        price = _d(row["price"])
        tier1 = _bracket(_value(_ask(rule, row, row["constant_day"]))["tier_1"], price)["pct"]
        out["constant"] = (tier1, *_band(price, tier1))
        out["constant_text"] = f"{tier1} for every stock, at every time of day: {_money(out['constant'][1])} / {_money(out['constant'][2])}"
        got = _ask(rule, row, date)
    elif kind == "hours":
        rule = "extended_hours"
        const = _value(_ask(rule, row, row["constant_day"], exchange=row["constant_exchange"]))
        out["constant"] = (const["pre_market"], const["post_market"])
        out["constant_text"] = (f"pre-market {'-'.join(const['pre_market'])}, post-market "
                                f"{'-'.join(const['post_market'])} (the {row['constant_exchange']} hours, for every listing)")
        got = _ask(rule, row, date)
    else:
        raise ValueError(f"unknown case {kind!r}")
    out["rule"], out["status"] = rule, got["status"]
    out["record_id"], out["known_gap_ids"] = got["record_id"], got["known_gap_ids"]
    if got["status"] != "DETERMINED":
        out["marina"] = None
        out["marina_text"] = _refusal(got)
        return out
    v = got["result"]["value"]
    if kind in ("limit", "hk_auction"):
        if v == "unlimited":
            raise ValueError(f"{row['label']}: an unlimited band was not expected here")
        out["marina"] = (v, *_band(_d(row["price"]), v))
        what = "of the previous settlement" if kind == "limit" else "of the previous close"
        out["marina_text"] = _answer(got, f"{v} {what}: {_money(out['marina'][1])} / {_money(out['marina'][2])}")
    elif kind == "fee":
        out["marina"] = (v, _d(row["turnover"]) * _d(v))
        out["marina_text"] = _answer(got, f"{v} of turnover for {row['contract']}: {_money(out['marina'][1])}")
    elif kind == "hk_daily":
        out["marina"] = (v,)
        out["marina_text"] = _answer(got, f"{v}")
    elif kind == "hk_tick":
        tick = _bracket(v, _d(row["price"]))["tick"]
        out["marina"] = (tick,)
        out["marina_text"] = _answer(got, f"{tick}")
    elif kind == "luld":
        pct, hi, lo = _luld(v, row["tier"], _d(row["price"]), row["time"])
        out["marina"] = (pct, hi, lo)
        out["marina_text"] = _answer(got, f"{pct} ({row['tier']}, at {row['time']}): {_money(hi)} / {_money(lo)}")
    else:   # hours
        out["marina"] = (v["pre_market"], v["post_market"])
        out["marina_text"] = _answer(got, f"pre-market {'-'.join(v['pre_market'])}, post-market "
                                          f"{'-'.join(v['post_market'])}")
    return out


def cases() -> list:
    return [case(row) for row in INVENTED]


def main() -> int:
    print(mr.citation())
    print("All prices, turnovers and instruments below are INVENTED for the arithmetic; the rules are Marina's.")
    market = None
    for c in cases():
        if c["market"] != market:
            market = c["market"]
            print(f"\n== {market}")
        print(f"\n{c['label']}\n  question: {c['rule']} on {c['date']}\n"
              f"    hard-coded (read on {c['constant_day']}): {c['constant_text']}\n"
              f"    Marina:  {c['marina_text']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
