"""Statutory fee calculations.

Former package globals are resolved through _mr at call time. Loader leaf
helpers retain their source verbatim for the precompiled revision.
"""
from __future__ import annotations

import marina_rules_core as _mr


def _transfer_fee_record(date: str, market: str, strict: bool):
    """The turnover transfer-fee record for one fill: ``bse_stock`` then ``stock`` for BJSE, ``stock`` otherwise."""
    try:
        target = _mr.registry.statutory_transfer_scope(market, date, strict)
    except _mr.registry.RecordLookupGap as exc:
        # The fee API documents a missing record as KeyError.
        raise KeyError(str(exc) + _mr._miss_hint("transfer_fee_each_side", _mr.registry.selection("default_scope"), market, date)) from exc
    return _mr._record_at_impl("transfer_fee_each_side", date, target, market, strict)


def statutory_fee_components(turnover: float, side: str, date: str, market: str | None = None,
                             strict: bool = False) -> list:
    """The statutory fees of one A-share stock fill, one dict per component, in CNY:
    ``{"rule", "record_id", "rate", "amount", "basis"}``.

    Components: stamp duty of the fill's side (``stamp_duty_sell`` for ``side == "sell"``, ``stamp_duty_buy``
    for ``buy``) and the transfer fee (``transfer_fee_each_side``), both fractions of ``turnover``;
    ``amount = turnover * rate``, unrounded. Where the transfer fee was charged on traded PAR VALUE
    (``transfer_fee_par_value``, SSE A shares before 2015-08-01) a fill's turnover cannot give the amount: that
    component is returned with ``amount`` None and ``basis`` "par_value", and is left out of the floor.
    Without ``market`` the complete component list must agree on every exchange in the stock scope
    (including BJSE). A joint market requires agreement on its members; differing rates or bases
    raise ``MarketRequired``; a missing component raises ``KeyError``. For market BJSE the transfer fee is looked up under the BSE
    family scope ``bse_stock`` first (BSE-only rate, 2021-11-15..2022-04-29), then under ``stock``.

    Handling and regulatory fees are recorded as rules but are not part of the floor, because the commission
    that carries them is contractual.

    Not included: broker commission and anything else that is contractual rather than statutory.
    Raises KeyError when a turnover-based rule is missing and no par-value rule explains the gap."""
    turnover = _mr.require(_mr.read_argument(turnover, 'turnover', optional=False))
    side = _mr.require(_mr.read_argument(side, 'side', optional=False))
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    strict = _mr.require(_mr.read_argument(strict, 'strict', optional=False))
    date = _mr.require(_mr.read_argument(date, 'date', optional=False))
    return _mr._statutory_fee_components_impl(turnover, side, date, market, strict)


def _statutory_fee_components_impl(turnover: float, side: str, date: str, market: str | None = None,
                             strict: bool = False) -> list:
    """Implementation of statutory_fee_components for already-read arguments."""
    return _mr.markets.common_results(_mr.registry.selection("default_scope"), _mr.read.market_selection(market), date,
        lambda mic: _mr._statutory_fee_components_one(turnover, side, date, mic, strict),
        key=lambda items: [(item['rule'], item['rate'], item['basis']) for item in items],
        rules=({'sell':'stamp_duty_sell', 'buy':'stamp_duty_buy'}[side],
               'transfer_fee_each_side', 'transfer_fee_par_value'), calculation='the statutory fees')


def _statutory_fee_components_one(turnover, side, date, market, strict):
    scope = _mr.registry.selection("default_scope")
    recs = [_mr._record_one_impl({"sell":"stamp_duty_sell", "buy":"stamp_duty_buy"}[side],
                            date, scope, market, strict)]
    par_rows = [r for r in _mr.markets.records_for("transfer_fee_par_value", scope)
                if _mr._market_matches(r.market, market) and r.active_on(date)
                and not (strict and r.verification == "unverified")]
    par = None
    if par_rows:
        par = _mr._record_one_impl("transfer_fee_par_value", date, scope, market, strict)
    if not par_rows:
        recs.append(_mr._transfer_fee_record(date, market, strict))
    out = [{"rule":r.rule, "record_id":r.id, "rate":r.value, "amount":turnover*r.value, "basis":"turnover"}
           for r in recs]
    if par is not None:
        out.append({"rule":par.rule, "record_id":par.id, "rate":par.value, "amount":None, "basis":"par_value"})
    return out


def statutory_fee_floor(turnover: float, side: str, date: str, market: str | None = None, strict: bool = False) -> float:
    """Lower bound on the statutory fees of one fill, in CNY: stamp duty of the fill's side + transfer fee on turnover
    — the sum of the turnover-based amounts of ``statutory_fee_components()`` (same arguments, same errors).

    Handling and regulatory fees are recorded as rules but are not part of the floor, because the commission
    that carries them is contractual.

    A fee below this is impossible; a fee above it is normal (commission is not included). On days when the transfer
    fee was a fraction of traded par value the transfer component is omitted, so the result stays a valid lower bound."""
    turnover = _mr.require(_mr.read_argument(turnover, 'turnover', optional=False))
    side = _mr.require(_mr.read_argument(side, 'side', optional=False))
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    strict = _mr.require(_mr.read_argument(strict, 'strict', optional=False))
    date = _mr.require(_mr.read_argument(date, 'date', optional=False))
    return _mr._statutory_fee_floor_impl(turnover, side, date, market, strict)


def _statutory_fee_floor_impl(turnover: float, side: str, date: str, market: str | None = None, strict: bool = False) -> float:
    """Implementation of statutory_fee_floor for already-read arguments."""
    stat = None
    for c in _mr._statutory_fee_components_impl(turnover, side, date, market, strict):
        if c["amount"] is not None:
            stat = c["amount"] if stat is None else stat + c["amount"]
    return stat

