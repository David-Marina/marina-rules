"""Tracking queries and release-date policy.

Former package globals are resolved through _mr at call time. Loader leaf
helpers retain their source verbatim for the precompiled revision.
"""
from __future__ import annotations

import marina_rules_core as _mr
from . import Record


@_mr.lru_cache(maxsize=None)
def _tracking_entries() -> tuple:
    c = _mr._compiled()
    if c is not None:
        return c["tracking"]
    return _mr._tracking_from_yaml(_mr.DATA_DIR, _mr.records(), _mr.scopes)


def _check_tracking_overlaps(entries: list) -> None:
    """No two entries may cover the same (market, scope); an entry without ``scopes`` covers every scope."""
    for i, a in enumerate(entries):
        for b in entries[i + 1:]:
            common = set(a["markets"]) & set(b["markets"])
            if not common:
                continue
            if a["scopes"] is None or b["scopes"] is None or a["scopes"] & b["scopes"]:
                both = "every scope" if a["scopes"] is None or b["scopes"] is None else sorted(a["scopes"] & b["scopes"])
                raise ValueError(f"tracking registry: entries for {a['market']} ({a['file']}) and {b['market']} "
                                 f"({b['file']}) both cover market {sorted(common)} / {both}")


def tracking_registry(market_prefix: str | None = None) -> list:
    """The tracking registry as a list of ``{market, scopes, tracked_through, basis, updated}`` (``scopes`` None = every
    scope of the market; otherwise the scope names or ``family_*`` patterns as written). ``market_prefix`` 'cn' / 'hk' /
    'us' limits it to one data/<prefix>/tracking.yaml. A market that appears in no entry is untracked."""
    if market_prefix is not None:
        _mr.registry.require_prefix(market_prefix)
    return [{"market": e["market"], "scopes": None if e["scope_patterns"] is None else list(e["scope_patterns"]),
             "tracked_through": e["tracked_through"], "basis": e["basis"], "updated": e["updated"]}
            for e in _mr._tracking_entries() if market_prefix is None or e["file"].startswith(market_prefix + "/")]


def _tracked_one(mic: str, scope: str | None) -> str | None:
    es = [e for e in _mr._tracking_entries() if mic in e["markets"]]
    if scope is not None:
        hit = [e for e in es if e["scopes"] is None or scope in e["scopes"]]
        return hit[0]["tracked_through"] if hit else None
    if not es:
        return None
    if any(e["scopes"] is None for e in es):
        return next(e for e in es if e["scopes"] is None)["tracked_through"]
    covered = frozenset().union(*(e["scopes"] for e in es))
    needed = {r.scope for r in _mr.records() if mic in (r.market or "").split("+")}
    return min(e["tracked_through"] for e in es) if needed <= covered else None


def tracked_through(market: str | None, scope: str | None = None) -> str | None:
    """Last date (ISO) up to which the official sources for ``market`` (and ``scope``) were checked for rule changes, or
    ``None`` when untracked. A '+' market ('XNYS+XNAS') takes the earliest of its members and is untracked if any member
    is. ``scope`` None asks about every scope of the market: the earliest date of the entries, or None if some scope with
    records is not covered. ``market`` None → None (no market, no tracking statement).
    Use ``tracked_scopes(market)`` for the scope → date map of scope-level entries, even when this returns None
    for the whole market (for example BJSE)."""
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    return _mr._tracked_through_impl(market, scope)


def _tracked_through_impl(market: str | None, scope: str | None = None) -> str | None:
    """Implementation of tracked_through for already-read arguments."""
    if market is None:
        return None
    dates = [_mr._tracked_one(m, scope) for m in str(market).split("+")]
    return None if any(d is None for d in dates) else min(dates)


def tracked_scopes(market: str) -> dict[str, str]:
    """Scope → tracked-through date for scope-level registry entries of ``market``; empty if none.

    Family patterns are expanded by the registry loader. A '+' market includes only scopes tracked on every
    member, using the earliest date, just like ``tracked_through(market, scope)``.
    """
    market = _mr.require(_mr.read_argument(market, 'market', optional=False))
    return _mr._tracked_scopes_impl(market)


def _tracked_scopes_impl(market: str) -> dict[str, str]:
    """Implementation of tracked_scopes for already-read arguments."""
    members = set(str(market).split("+"))
    names = {s for e in _mr._tracking_entries() if members.intersection(e["markets"]) and e["scopes"] is not None
             for s in e["scopes"]}
    dates = {s: _mr._tracked_through_impl(market, s) for s in sorted(names)}
    return {s: date for s, date in dates.items() if date is not None}


def tracking_state(market: str | None, scope: str | None, date: str) -> dict:
    """``{tracked_through, beyond}`` for a query date: ``beyond`` is True when ``date`` > tracked_through, False when on
    or before it, None when the market (or scope) is untracked."""
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    date = _mr.require(_mr.read_argument(date, 'date', optional=False))
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    return _mr._tracking_state_impl(market, scope, date)


def _tracking_state_impl(market: str | None, scope: str | None, date: str) -> dict:
    """Implementation of tracking_state for already-read arguments."""
    if scope is None:
        tt = _mr._tracked_through_impl(market, scope)
        return _mr.markets.merge_tracking((tt,), date=date)
    exchanges = _mr.markets.exchanges_for(scope, _mr.read.market_selection(market), date)
    return _mr.markets.merge_tracking((_mr._tracked_one(mic, scope) for mic in exchanges), date=date)


def _release_date() -> str:
    """Dataset release day, using the existing metadata reader (never the wall clock)."""
    return _mr._release_date_for(_mr.DATA_DIR)


@_mr.lru_cache(maxsize=None)
def _release_date_for(data_dir: str) -> str:
    import datetime
    return datetime.date(*_mr._version_key(_mr._read_data_meta(data_dir, "VERSION"))[:3]).isoformat()


def _clear_release_date_cache():
    """Internal hook for tests or callers replacing a dataset in place."""
    _mr._release_date_for.cache_clear()


def _untracked_answer(rec: "Record", date: str) -> bool:
    # Historical open-ended warnings stay intact, including dates before release.
    return rec.effective_to is None or date > _mr._release_date()


def _require_tracked(rec: "Record", date: str, market: str | None, scope: str) -> "Record":
    if market is None:
        raise ValueError('tracking requires the exchange selected for this answer')
    tt = _mr._tracked_through_impl(market, scope)
    if tt is None:
        if _mr._untracked_answer(rec, date):
            raise _mr.BeyondTracking(rec, date, tt, market)
    elif date > tt:                    # after tracked_through an end date is an announcement too, not yet checked
        raise _mr.BeyondTracking(rec, date, tt, market)
    return rec

