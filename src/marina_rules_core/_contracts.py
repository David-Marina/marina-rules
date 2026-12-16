"""Contract parsing entry points and selector leaf helpers.

Former package globals are resolved through _mr at call time. Loader leaf
helpers retain their source verbatim for the precompiled revision.
"""
from __future__ import annotations

import marina_rules_core as _mr


def _scope_product(scope: str) -> str | None:
    """'shfe_au' → 'au'. Only an ``<exchange>_<product>`` scope names one product; umbrella scopes return None."""
    parts = scope.split("_")
    return parts[1] if len(parts) == 2 and parts[1].isalpha() else None


def parse_contract(code: str, trade_date: str, scope: str | None = None) -> tuple:
    """Parse a futures contract code against a trade date → (product, delivery_year, delivery_month).

    'au2606' (YYMM: SHFE, INE, DCE, GFEX, CFFEX) → ('au', 2026, 6). Three digits (YMM: CZCE, 'SR605') take the
    first year ending in Y whose delivery month is not before the trade month. With ``scope``, the product
    letters must be that scope's product (scope shfe_au accepts only au contracts). Bad input → ValueError."""
    trade_date = _mr.require(_mr.read_argument(trade_date, 'trade_date', optional=False))
    code = _mr.argument_text(code)
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    return _mr._parse_contract_impl(code, trade_date, scope)


def contract_matches(selector: dict, contract: str, date: str, scope: str | None = None) -> bool:
    """Does a ``contracts`` selector cover ``contract`` on trade date ``date``? (``scope`` checks the product.)"""
    date = _mr.require(_mr.read_argument(date, 'date', optional=False))
    contract = _mr.argument_text(contract)
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    return _mr._contract_matches_impl(selector, contract, date, scope)


def _month_iter(start: str, end: str):
    """First day of every calendar month that meets [start, end) — the grain at which selector features change."""
    y, m = int(start[:4]), int(start[5:7])
    while True:
        first = f"{y:04d}-{m:02d}-01"
        if first >= end:
            return
        yield max(first, start)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)

