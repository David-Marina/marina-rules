"""Ticks, rounding, and limit prices.

Former package globals are resolved through _mr at call time. Loader leaf
helpers retain their source verbatim for the precompiled revision.
"""
from __future__ import annotations

import marina_rules_core as _mr


def round_half_up(x: float, decimals: int = 2) -> float:
    """Exchange rounding for limit prices (half away from zero), not banker's rounding."""
    x = _mr.require(_mr.read_argument(x, 'x', optional=False))
    decimals = _mr.require(_mr.read_rounding_decimals(decimals))
    return _mr._round_half_up_impl(x, decimals)


def _round_half_up_impl(x: float, decimals: int = 2) -> float:
    """Implementation of round_half_up for already-read arguments."""
    f = 10.0 ** decimals
    return _mr.math.floor(float(x) * f + 0.5 + 1e-9) / f


def tick_family(scope: str, market: str | None = None, *, date: str | None = None) -> str:
    """Instrument family storing tick_size for this scope and exchange.

    A date is required when the declared candidates select different storage
    scopes over time. Unknown scopes and indeterminate descriptors refuse.
    """
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    date = _mr.require(_mr.read_argument(date, 'date', optional=True))
    return _mr._tick_family_impl(scope, market, date)


def _tick_family_impl(scope: str, market: str | None = None, date: str | None = None) -> str:
    """Implementation of tick_family for already-read arguments."""
    return _mr.registry.lookup_scope("tick_size", scope, market, date)



def lookup_scope(rule: str, scope: str, market: str | None = None, *, date: str | None = None) -> str:
    """Storage scope selected by the registry for a rule and exchange.

    Pass date when storage changes over time. An undated descriptor requires
    exactly one candidate storage scope; ambiguity or absence asks for a date.
    Inventory APIs enumerate candidates without selecting an undated winner.
    """
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    rule = _mr.argument_text(rule)
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    date = _mr.require(_mr.read_argument(date, 'date', optional=True))
    return _mr._lookup_scope_impl(rule, scope, market, date)


def _lookup_scope_impl(rule: str, scope: str, market: str | None = None, date: str | None = None) -> str:
    """Implementation of lookup_scope for already-read arguments."""
    return _mr.registry.lookup_scope(rule, scope, market, date)


def tick_size(scope: str, date: str, market: str | None = None, strict: bool = False,
              *, as_of: str | None = None) -> float:
    """Minimum price increment for ``scope`` on ``date`` (CNY for A-shares/funds/convertibles; USD/HKD for B shares).

    Looks up rule ``tick_size`` under the instrument family of ``scope`` (stock / bse_stock / etf / b_share /
    convertible; BSE board scopes, and family stock with market BJSE, map to ``bse_stock``).
    Raises ``KeyError`` when no tick is recorded for that date — callers must not assume 0.01.
    """
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    strict = _mr.require(_mr.read_argument(strict, 'strict', optional=False))
    date = _mr.require(_mr.read_argument(date, 'date', optional=False))
    as_of = _mr.require(_mr.read_argument(as_of, 'as_of', optional=True))
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    return _mr._tick_size_impl(scope, date, market, strict, as_of=as_of)


def _tick_size_impl(scope: str, date: str, market: str | None = None, strict: bool = False,
              *, as_of: str | None = None) -> float:
    """Implementation of tick_size for already-read arguments."""
    try:
        return _mr.markets.answer_for("tick_size", scope, date, _mr.read.market_selection(market), strict=strict,
                                  as_of=as_of).record.value
    except (_mr.markets.Missing, _mr.markets.NotForScope) as exc:
        raise _mr.markets.public_error(exc) from exc



@_mr.lru_cache(maxsize=None)
def _tick_intervals(family: str) -> tuple:
    """[effective_from, effective_to) of every ``tick_size`` record of ``family``, whatever its verification."""
    return tuple((r.effective_from, r.effective_to) for r in _mr.records() if r.rule == "tick_size" and r.scope == family)


def _rounding_tick(scope: str, date: str, market: str | None = None, strict: bool = False,
                   as_of: str | None = None) -> float:
    """The tick ``limit_price`` rounds at when the caller gives no ``decimals``: the ``tick_size`` in force
    (``tick_size``), with one substitution.

    Family ``stock`` on a date before the first ``tick_size`` record of that family (before 2006-07-01) rounds
    at 0.01: the A-share tick before the 2006 rules is not sourced, and 0.01 is the only value it ever had (known gap
    G-0005). Nothing else is substituted — every other family (funds, B shares, convertible bonds, BSE stocks), and a
    stock date whose record exists but may not be used (``strict`` and ``unverified``), raises ``KeyError``: those
    instruments traded on 0.001 or on a grid that differs by exchange, so 0.01 would be a guess that moves the limit
    price. ``NotYetPublished`` / ``PublicationUnknown`` and ``RuleConflict`` propagate unchanged."""
    basis, value = _mr.registry.rounding_tick_basis(scope, market, date)
    if basis == "substitute":
        return value
    if basis != "record":
        raise _mr.registry.RegistryGap(f"unknown rounding tick basis {basis!r}")
    try:
        return _mr._tick_size_impl(scope, date, market, strict, as_of=as_of)
    except (_mr.NotYetPublished, _mr.PublicationUnknown):
        raise
    except KeyError as e:
        fam = _mr.registry.lookup_scope("tick_size", scope, market, date)
        why = e.args[0] if e.args else str(e)
        raise KeyError(f"the limit price cannot be rounded for scope {scope!r} on {date}: no usable tick_size for "
                       f"instrument family {fam!r}{' (strict: unverified records are not used)' if strict else ''} "
                       f"— {why}. 0.01 is assumed only for A-share stocks before their first tick record (known gap "
                       "G-0005); pass decimals= only if you know the grid the exchange used") from e


def _min_tick_value(scope, date, market, as_of=None):
    try:
        return _mr.markets.answer_for("limit_price_min_tick", scope, date, _mr.read.market_selection(market),
                                  as_of=as_of, lookup="price").record.value
    except (_mr.markets.Missing, _mr.markets.NotForScope) as exc:
        raise _mr.markets.public_error(exc) from exc


def min_tick_band(scope: str, date: str, market: str | None = None, *, as_of: str | None = None) -> bool:
    """Does the exchange floor the band at one tick on ``date``? (SZSE since 2011-02-28, SSE since 2023-04-10;
    SSE delisting board 2013-01-01..2023-04-10 conditionally, see ``limit_price``.)

    Uses the registry's declared lookup order separately for every selected exchange. False requires an
    explicit false record (rounding only); a missing record raises KeyError. A conditional (dict) value
    counts as True. None and joint markets require common record values, or raise MarketRequired.
    """
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    date = _mr.require(_mr.read_argument(date, 'date', optional=False))
    as_of = _mr.require(_mr.read_argument(as_of, 'as_of', optional=True))
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    return _mr._min_tick_band_impl(scope, date, market, as_of=as_of)


def _min_tick_band_impl(scope: str, date: str, market: str | None = None, *, as_of: str | None = None) -> bool:
    """Implementation of min_tick_band for already-read arguments."""
    return bool(_mr._min_tick_value(scope, date, market, as_of))


def _rounding_record(scope: str, date: str, market: str | None, strict: bool, as_of: str | None):
    """The ``limit_price_rounding`` record in force for ``scope``: the scope's own record, then the BSE family
    ``bse_stock`` (a BSE scope, or market BJSE), then ``stock``. No record: ``KeyError`` - Marina has no rounding to
    substitute."""
    try:
        rec = _mr.markets.answer_for("limit_price_rounding", scope, date, _mr.read.market_selection(market),
                                 strict=strict, as_of=as_of, lookup="price").record
    except (_mr.markets.Missing, _mr.markets.NotForScope) as exc:
        raise _mr.markets.public_error(exc) from exc
    if rec.value not in _mr._ROUNDING:
        raise ValueError(f"limit_price_rounding {rec.value!r} is not one of {_mr._ROUNDING}")
    return rec


def _rounding_mode(scope: str, date: str, market: str | None, strict: bool, as_of: str | None) -> str:
    return _mr._rounding_record(scope, date, market, strict, as_of).value


def _decimal(value):
    from decimal import Decimal
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _round_limits(prev_close, up, dn, decimals, mode):
    """Exact decimal endpoints; public limit_price converts only the final pair to floats."""
    from decimal import Decimal, localcontext, ROUND_FLOOR, ROUND_CEILING, ROUND_HALF_UP
    prev_close, up, dn = map(_mr._decimal, (prev_close, up, dn))
    with localcontext() as ctx:
        ctx.prec = max(50, *(len(x.as_tuple().digits) + abs(x.adjusted()) + abs(decimals) + 10
                             for x in (prev_close, up, dn)))
        quantum = Decimal(1).scaleb(-decimals)
        if mode == "toward_prev_close":
            up_round, down_round = ROUND_FLOOR, ROUND_CEILING
        elif mode == "half_up_2dp":
            up_round = down_round = ROUND_HALF_UP
        else:
            raise ValueError(f"unknown limit-price rounding {mode!r}")
        return ((prev_close * (1 + up)).quantize(quantum, rounding=up_round),
                (prev_close * (1 - dn)).quantize(quantum, rounding=down_round))


def limit_price(prev_close: float, scope: str, date: str, market: str | None = None,
                decimals: int | None = None, strict: bool = False,
                *, as_of: str | None = None) -> tuple[float, float] | None:
    """(limit_up, limit_down) for ``scope`` on ``date``; ``None`` when the band is unlimited.

    Four separately-sourced rules compose here:
      price_limit_pct        the band
      tick_size              rounding unit (``decimals`` overrides it only if you pass one explicitly)
      limit_price_rounding   how the band is put on that grid: ``half_up_2dp`` (SSE, SZSE: half up) or
                             ``toward_prev_close`` (BSE: limit-up rounded down, limit-down rounded up). Looked up for
                             ``scope``, then ``bse_stock`` (a BSE scope or market BJSE), then ``stock``; none in force:
                             ``KeyError``. ``as_of`` does not apply to it (see the comment in the body).
      limit_price_min_tick   exchange floor: if |limit − prev_close| rounds below one tick, use ± one tick.
                             Looked up for ``scope`` first, then ``bse_stock`` (market BJSE), then ``stock``. A dict value
                             ``{prev_close_lt|prev_close_lte: x, band: b}`` is a board-specific absolute band
                             (SSE delisting board 2013-01-01..2023-04-10: ±¥0.01 when preclose < / ≤ ¥0.05).
    Compute the complete band separately for every selected exchange, then compare the price pairs.
    Equal pairs are returned; unequal pairs raise MarketRequired. A missing minimum-band record
    refuses only when applying the floor could change an endpoint; min_tick_band itself always requires a record.
    ``as_of``: every composed record must have been published by then (see ``record_at``); otherwise
    ``NotYetPublished`` / ``PublicationUnknown`` propagate — the 0.01 pre-2006 tick fallback never masks them.

    Where no ``tick_size`` is usable and ``decimals`` is not given: an A-share stock scope on a date with no tick
    record at all rounds at 0.01 (known gap G-0005, the one value Marina substitutes); any other case raises
    ``KeyError`` — a fund, a B share or a convertible bond did not trade on the 0.01 grid, so there is nothing to
    round at. See ``_rounding_tick``.
    """
    prev_close = _mr.require(_mr.read.read_argument_number(prev_close, 'prev_close', preserve_decimal=True))
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    decimals = _mr.require(_mr.read_argument(decimals, 'decimals', optional=True))
    strict = _mr.require(_mr.read_argument(strict, 'strict', optional=False))
    date = _mr.require(_mr.read_argument(date, 'date', optional=False))
    as_of = _mr.require(_mr.read_argument(as_of, 'as_of', optional=True))
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    return _mr._limit_price_impl(prev_close, scope, date, market, decimals, strict, as_of=as_of)


def _limit_price_impl(prev_close, scope, date, market=None, decimals=None, strict=False, *, as_of=None):
    return _mr.markets.common_results(scope, _mr.read.market_selection(market), date,
        lambda mic: _mr._limit_price_one(prev_close, scope, date, mic, decimals, strict, as_of=as_of),
        rules=('price_limit_pct', 'tick_size', 'limit_price_rounding', 'limit_price_min_tick'),
        calculation='the limit price')


def _limit_price_one(prev_close, scope, date, market=None, decimals=None, strict=False, *, as_of=None):
    from decimal import Context, localcontext
    price = _mr._decimal(prev_close)
    precision = max(50, len(price.as_tuple().digits) + abs(price.as_tuple().exponent) + 20)
    with localcontext(Context(prec=precision)):
        return _mr._limit_price_decimal(price, scope, date, market, decimals, strict, as_of=as_of)


def _limit_price_decimal(prev_close: float, scope: str, date: str, market: str | None = None,
                decimals: int | None = None, strict: bool = False,
                *, as_of: str | None = None) -> tuple[float, float] | None:
    """Implementation of limit_price for already-read arguments."""
    from decimal import Decimal, ROUND_HALF_UP
    prev_close = _mr._decimal(prev_close)
    v = _mr._rule_at_impl("price_limit_pct", date, scope, market, strict, as_of=as_of)
    if v == "unlimited":
        return None
    up = v["up"] if isinstance(v, dict) else v
    dn = v["down"] if isinstance(v, dict) else v
    if decimals is None:
        tick = _mr._decimal(_mr._rounding_tick(scope, date, market, strict, as_of))
        decimals = max(0, -tick.normalize().as_tuple().exponent)
        if tick != Decimal(1).scaleb(-decimals):
            raise ValueError(f"unsupported non-decimal limit-price tick {tick}")
    else:
        tick = Decimal(1).scaleb(-decimals)
    # The rounding record is looked up without as_of: the 1996 SSE/SZSE record has no located publication date (its
    # wording is restated in the 2012 and 2026 rules), and before 1.0.0 rounding was not a looked-up record at all.
    hi, lo = _mr._round_limits(prev_close, up, dn, decimals, _mr._rounding_mode(scope, date, market, strict, None))
    floor_hit = (hi - prev_close < tick) or (prev_close - lo < tick)
    rounded = hi, lo
    missing_minimum = None
    try:
        mt = _mr._min_tick_value(scope, date, market, as_of)
    except KeyError as exc:
        if getattr(exc, 'reason_code', None) != 'MISSING_EXCHANGE':
            raise
        # Evaluate the floor-on alternative using the unchanged arithmetic below.
        # The already rounded pair is floor-off. Only their common result is usable.
        missing_minimum = _mr.markets.minimum_band_missing(scope, date, market, exc)
        mt = True
    if isinstance(mt, dict):
        # Board-specific absolute band (SSE risk-warning-board measures art. 7): applies when the previous
        # close is below (2013 text) / at or below (2020 text) the threshold, regardless of rounding.
        if "prev_close_lt" in mt:
            applies = prev_close < _mr._decimal(mt["prev_close_lt"])
        elif "prev_close_lte" in mt:
            applies = prev_close <= _mr._decimal(mt["prev_close_lte"])
        else:
            raise ValueError("minimum-band rule requires prev_close_lt or prev_close_lte")
        if applies:
            band = _mr._decimal(mt["band"])
            hi = (prev_close + band).quantize(tick, rounding=ROUND_HALF_UP)
            lo = (prev_close - band).quantize(tick, rounding=ROUND_HALF_UP)
    elif mt is True and floor_hit:
        if hi - prev_close < tick:
            hi = (prev_close + tick).quantize(tick, rounding=ROUND_HALF_UP)
        if prev_close - lo < tick:
            lo = (prev_close - tick).quantize(tick, rounding=ROUND_HALF_UP)
    elif mt is False or mt is True:
        pass
    else:
        raise ValueError(f"unknown minimum-band rule {mt!r}")
    if missing_minimum is not None and (hi, lo) != rounded:
        raise missing_minimum
    return float(hi), float(lo)

