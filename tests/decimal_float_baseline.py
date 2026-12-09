"""Frozen float arithmetic before Decimal pricing; test helper only, never imported by production."""
from __future__ import annotations
import math
import marina_rules_core as mr
_rule_at_impl = mr._rule_at_impl
_rounding_tick = mr._rounding_tick
_rounding_mode = mr._rounding_mode
_min_tick_value = mr._min_tick_value
markets = mr.markets

def _round_half_up_impl(x,decimals):
    f=10.0**decimals
    return math.floor(float(x)*f+0.5+1e-9)/f

def _round_limits(prev_close,up,dn,decimals,mode):
    if mode=='toward_prev_close':
        f=10.0**decimals
        return (math.floor(prev_close*(1+up)*f+1e-7)/f,
                math.ceil(prev_close*(1-dn)*f-1e-7)/f)
    if mode=='half_up_2dp':
        return _round_half_up_impl(prev_close*(1+up),decimals),_round_half_up_impl(prev_close*(1-dn),decimals)
    raise ValueError(mode)

def old_limit_price_one(prev_close: float, scope: str, date: str, market: str | None = None,
                decimals: int | None = None, strict: bool = False,
                *, as_of: str | None = None) -> tuple[float, float] | None:
    """Implementation of limit_price for already-read arguments."""
    prev_close = float(prev_close)
    v = _rule_at_impl("price_limit_pct", date, scope, market, strict, as_of=as_of)
    if v == "unlimited":
        return None
    up = v["up"] if isinstance(v, dict) else v
    dn = v["down"] if isinstance(v, dict) else v
    if decimals is None:
        tick = _rounding_tick(scope, date, market, strict, as_of)
        decimals = max(0, -int(round(math.log10(tick))))
    else:
        tick = 10.0 ** -decimals
    # The rounding record is looked up without as_of: the 1996 SSE/SZSE record has no located publication date (its
    # wording is restated in the 2012 and 2026 rules), and before 1.0.0 rounding was not a looked-up record at all.
    hi, lo = _round_limits(prev_close, up, dn, decimals, _rounding_mode(scope, date, market, strict, None))
    floor_hit = (hi - prev_close < tick - 1e-12) or (prev_close - lo < tick - 1e-12)
    rounded = hi, lo
    missing_minimum = None
    try:
        mt = _min_tick_value(scope, date, market, as_of)
    except KeyError as exc:
        if getattr(exc, 'reason_code', None) != 'MISSING_EXCHANGE':
            raise
        # Evaluate the floor-on alternative using the unchanged arithmetic below.
        # The already rounded pair is floor-off. Only their common result is usable.
        missing_minimum = markets.minimum_band_missing(scope, date, market, exc)
        mt = True
    if isinstance(mt, dict):
        # Board-specific absolute band (SSE risk-warning-board measures art. 7): applies when the previous
        # close is below (2013 text) / at or below (2020 text) the threshold, regardless of rounding.
        if "prev_close_lt" in mt:
            applies = prev_close < float(mt["prev_close_lt"]) - 1e-12
        else:
            applies = prev_close <= float(mt["prev_close_lte"]) + 1e-12
        if applies:
            band = float(mt["band"])
            hi = _round_half_up_impl(prev_close + band, decimals)
            lo = _round_half_up_impl(prev_close - band, decimals)
    elif mt and floor_hit:
        if hi - prev_close < tick - 1e-12:
            hi = _round_half_up_impl(prev_close + tick, decimals)
        if prev_close - lo < tick - 1e-12:
            lo = _round_half_up_impl(prev_close - tick, decimals)
    if missing_minimum is not None and (hi, lo) != rounded:
        raise missing_minimum
    return hi, lo


