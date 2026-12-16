"""Record queries, coverage, and discovery.

Former package globals are resolved through _mr at call time. Loader leaf
helpers retain their source verbatim for the precompiled revision.
"""
from __future__ import annotations

import marina_rules_core as _mr
from . import Record, Iterable


def _market_set(m: str | None) -> frozenset | None:
    """'XSHG+XSHE' → {'XSHG', 'XSHE'}; None (any market) → None."""
    return None if m is None else frozenset(m.split("+"))


def _check_as_of(as_of):
    return _mr.require(_mr.read_argument_date(as_of, "as_of", optional=True))


def _check_date(date, name="date"):
    return _mr.require(_mr.read_argument_date(date, name))


def publication_state(rec: "Record", as_of: str | None) -> str:
    """'visible' | 'unknown' (published_at null) | 'not_yet' (published after as_of). as_of None → 'visible'."""
    if as_of is None:
        return "visible"
    if rec.published_at is None:
        return "unknown"
    return "visible" if rec.published_at <= as_of else "not_yet"


def _require_published(rec: "Record", as_of: str | None) -> "Record":
    st = _mr.publication_state(rec, as_of)
    if st == "unknown":
        raise _mr.PublicationUnknown(rec, as_of)
    if st == "not_yet":
        raise _mr.NotYetPublished(rec, as_of)
    return rec


def _market_matches(record_market: str | None, wanted: str | None) -> bool:
    """A record applies to the wanted market iff the wanted set is a subset of the record's set.

    'XSHG+XSHE' record ⊇ 'XSHE' request → match. 'XSHE' record vs 'XSHG+XSHE' request → NO match: a
    ChiNext-only rule must never satisfy a query about both main boards. ``wanted=None`` matches all.
    """
    if wanted is None or record_market is None:
        return True
    return set(wanted.split("+")) <= set(record_market.split("+"))


def gaps_for(market: str | None, scope: str, rule: str, start: str, end: str, market_prefix: str | None = None,
             *, contract: str | None = None) -> list:
    """Known gaps overlapping [start, end); both boundaries use the complete query-date grammar."""
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    market_prefix = _mr.require(_mr.read_argument(market_prefix, 'market_prefix', optional=True))
    start = _mr.require(_mr.read_argument(start, 'start', optional=False))
    end = _mr.require(_mr.read_argument(end, 'end', optional=False))
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    rule = _mr.argument_text(rule)
    contract = _mr.argument_text(contract)
    return _mr._gaps_for_impl(market, scope, rule, start, end, market_prefix, contract=contract)


def _gaps_for_impl(market: str | None, scope: str, rule: str, start: str, end: str, market_prefix: str | None = None,
             *, contract: str | None = None) -> list:
    """Implementation of gaps_for for already-read arguments."""
    return _mr._gaps_for(market, scope, rule, start, end, market_prefix, contract=contract)


def _gaps_for(market: str | None, scope: str, rule: str, start: str, end: str, market_prefix: str | None = None,
             *, contract: str | None = None) -> list:
    """Known gaps overlapping [start, end) for this (market, scope, rule). Market matching is set-overlap.
    ``market_prefix`` None: the registry of ``market`` (``market_prefix_for``). With ``contract``, a gap that carries
    a ``contracts`` selector counts only if it covers that contract on ``start`` (callers cut ranges at month
    boundaries, where selector features change); without one, every overlapping gap counts."""
    # Internal callers may use [d, d + "\x00") for a single already-read day.
    hits = []
    for g in _mr.known_gaps(market_prefix or _mr._market_prefix_for_impl(market)):
        if g["scope"] != scope or g["rule"] != rule:
            continue
        if market is not None and g.get("market") and not (set(market.split("+")) & set(g["market"].split("+"))):
            continue
        g0, g1 = g["interval"]["from"] or "0000-01-01", g["interval"]["to"] or "9999-12-31"
        if g0 < end and start < g1:
            if contract is not None and g.get("contracts") is not None and \
                    not _mr._contract_matches_impl(g["contracts"], contract, max(start, g0)[:10], scope):
                continue
            hits.append(g)
    return hits


def record_at(rule: str, date: str, scope: str = "stock", market: str | None = None,
              strict: bool = False, *, as_of: str | None = None, contract: str | None = None,
              require_tracked: bool = False) -> Record:
    """The record for ``rule``/``scope`` in force on ``date``.

    ``market=None`` asserts a common answer on every exchange declared by the scope.
    A joint market asserts a common answer on its members. ``strict=True`` ignores ``unverified`` records.
    Raises ``KeyError`` if nothing is in force — callers must not substitute a default.
    Raises ``RuleConflict`` for overlapping records within one exchange (data error),
    and ``MarketRequired`` when the exchanges have different answers.

    ``as_of`` (ISO date, keyword-only): answer using only rules officially published on or before ``as_of``.
    The record in force on ``date`` is found exactly as without ``as_of``; then, if its ``published_at`` is
    null → ``PublicationUnknown``, if later than ``as_of`` → ``NotYetPublished`` (both subclass ``KeyError``;
    no fallback to an older record). ``as_of=None`` (default): unchanged. See docs/SCHEMA.md "as_of".

    ``contract`` (keyword-only, futures): the exchange contract code, e.g. ``'au2606'``. Needed when the records in
    force carry a ``contracts`` selector (the rule differs between contracts that day); otherwise
    ``ContractRequired`` (a ``KeyError``). Records without a selector cover every contract, so passing a contract
    is always safe for futures scopes. Its product must be the scope's (``ValueError`` otherwise).
    See docs/SCHEMA.md "Contract selectors".

    ``require_tracked`` (keyword-only, default False = unchanged): refuse a carry-forward. When ``date`` is after
    ``tracked_through(market or record.market, scope)`` - or the market is untracked and the record is open-ended or the trade date is after the dataset release day - raise ``BeyondTracking`` (a ``KeyError``). A closed record answering a date on or before
    ``tracked_through``, or on an untracked market on or before the dataset release day, is never refused.
    See docs/SCHEMA.md "Tracking registry".
    """
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    strict = _mr.require(_mr.read_argument(strict, 'strict', optional=False))
    require_tracked = _mr.require(_mr.read_argument(require_tracked, 'require_tracked', optional=False))
    date = _mr.require(_mr.read_argument(date, 'date', optional=False))
    as_of = _mr.require(_mr.read_argument(as_of, 'as_of', optional=True))
    rule = _mr.argument_text(rule)
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    contract = _mr.argument_text(contract)
    return _mr._record_at_impl(rule, date, scope, market, strict, as_of=as_of, contract=contract, require_tracked=require_tracked)


def _record_at_impl(rule, date, scope="stock", market=None, strict=False, *, as_of=None,
                    contract=None, require_tracked=False):
    try:
        return _mr.markets.answer_for(rule, scope, date, _mr.read.market_selection(market), strict=strict,
                                  as_of=as_of, contract=contract, require_tracked=require_tracked,
                                  lookup=False).record
    except (_mr.markets.Missing, _mr.markets.NotForScope) as exc:
        raise _mr.markets.public_error(exc) from exc



def _record_one_impl(rule: str, date: str, scope: str = "stock", market: str | None = None,
              strict: bool = False, *, as_of: str | None = None, contract: str | None = None,
              require_tracked: bool = False) -> Record:
    """Implementation of record_at for already-read arguments."""
    d = date
    if contract is not None:
        _mr._parse_contract_impl(contract, d, scope)
    hits: list[Record] = []
    for r in _mr.markets.records_for(rule, scope):
        if not _mr._market_matches(r.market, market):
            continue
        if strict and r.verification == "unverified":
            continue
        if r.active_on(d):
            hits.append(r)
    keyed = [h for h in hits if h.contracts is not None]
    if keyed and contract is None:
        raise _mr.ContractRequired(f"{rule}/{scope} differs by contract on {d} ({', '.join(h.id for h in keyed)}); "
                               "supply contract=<code>", tuple(hits))
    if contract is not None:
        hits = [h for h in hits if h.applies_to(contract, d)]
    if not hits:
        raise KeyError(f"no {rule}/{scope} rule in force on {d}" + (" (strict)" if strict else "")
                       + (f" for contract {contract}" if keyed else "") + _mr._miss_hint(rule, scope, market, d))
    if _mr._conflicting(hits, market):
        raise _mr.RuleConflict(f"{len(hits)} records of {rule}/{scope} in force on {d}: " + ", ".join(h.id for h in hits))
    rec = _mr._require_published(hits[0], as_of)
    return _mr._require_tracked(rec, d, market, scope) if require_tracked else rec


def _conflicting(hits, market):
    """Candidates have already been selected for one exchange."""
    if len(hits) <= 1:
        return False
    if len(hits) > 1:
        return True
    raise AssertionError('invalid record count')


def coverage(market: str | None, scope: str, rules: Iterable[str], start: str, end: str,
             strict: bool = False, market_prefix: str | None = None, *, as_of: str | None = None,
             contract: str | None = None, require_tracked: bool = False) -> dict:
    """Pre-flight for a backtest window: can Marina answer every (rule, day) in [start, end)?

    Returns a dict:
      status            complete | partial | unsupported
      gaps              [{rule, market, reason_code, from, to}] half-open date ranges with no record in force
      conflicts         [{rule, date, record_ids}] days where more than one record is in force
      verification      lowest level among records used (verified > single-source > unverified)
      required_context  what the caller must know per security to legitimately select ``scope``
      excludes          scopes that must not be selected together with ``scope``
      records           ids of every record touched
      known_gap_ids     declared gaps (data/<market>/known_gaps.yaml) overlapping the gaps/unsupported scope —
                        a gap with an id is a known unknown; a gap without one is a genuine blind spot
      dataset_digest / citation
    The scope's own registry supplies the scope metadata and known gaps.
    With ``as_of`` (ISO date, keyword-only) three more keys are returned — ``as_of``, ``publication_unknown``
    and ``not_yet_published`` ([{rule, from, to, record_ids}]): ranges whose in-force record has
    ``published_at`` null, or was published after ``as_of``. Both make the status ``partial``. Without
    ``as_of`` the result is unchanged (these keys are absent).
    Futures rules that differ by contract (records with a ``contracts`` selector): pass ``contract`` (keyword-only,
    e.g. ``'au2606'``) to check that one contract; the result then carries ``contract``. Without it, the ranges
    where the answer depends on the contract are listed under ``contract_required`` ([{rule, from, to,
    record_ids}]), ``contract`` joins ``required_context`` and the status is ``partial``. Neither key appears
    when no selector is involved, so existing output is unchanged.
    Tracking (docs/SCHEMA.md "Tracking registry"; additive keys, always present): ``tracking`` = ``{tracked_through,
    beyond}`` for (market, scope) — ``beyond`` is the part ``{from, to}`` of the window after ``tracked_through`` (None if
    there is none; both None when the market is untracked) — and ``beyond_tracking`` ([{rule, from, to, record_ids}]):
    ranges answered after ``tracked_through``; when untracked, open-ended records at any date
    and closed records after the data package's release day are carry-forwards.
    They do not change ``status`` unless ``require_tracked=True`` (keyword-only), which makes them ``partial``.
    ``complete`` means: no gaps, no conflicts, for exactly these rules, this scope, this interval.
    It says nothing about rules or scopes not asked for. ``unsupported`` means no record of any asked
    rule exists for this scope at all — the scope/market is not covered, not merely gappy.
    """
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    market_prefix = _mr.require(_mr.read_argument(market_prefix, 'market_prefix', optional=True))
    strict = _mr.require(_mr.read_argument(strict, 'strict', optional=False))
    require_tracked = _mr.require(_mr.read_argument(require_tracked, 'require_tracked', optional=False))
    start = _mr.require(_mr.read_argument(start, 'start', optional=False))
    end = _mr.require(_mr.read_argument(end, 'end', optional=False))
    as_of = _mr.require(_mr.read_argument(as_of, 'as_of', optional=True))
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    contract = _mr.argument_text(contract)
    return _mr._coverage_impl(market, scope, rules, start, end, strict, market_prefix, as_of=as_of, contract=contract, require_tracked=require_tracked)


def _coverage_impl(market, scope, rules, start, end, strict=False, market_prefix=None, *,
                   as_of=None, contract=None, require_tracked=False):
    sel = _mr.read.market_selection(market)
    if end <= start:
        raise ValueError("end must be after start (half-open interval)")
    ranges = _mr.markets.exchange_ranges(scope, sel, start, end)
    exchanges = [mic for mic, _, _ in ranges]
    rules = list(rules)
    outputs = []
    for mic, opened_start, named in ranges:
        out = _mr._coverage_one_impl(mic, scope, rules, opened_start, end, strict,
            _mr.registry.scope(scope).registry, as_of=as_of, contract=contract,
            require_tracked=require_tracked)
        if named and opened_start > start:
            out['status'] = 'partial'
            out['gaps'][:0] = [dict(rule=rule, market=mic, **{'from':start, 'to':opened_start},
                                   reason_code='EXCHANGE_NOT_OPEN', known_gap_ids=[], known=[])
                               for rule in rules]
        outputs.append(out)
    if len(outputs) == 1:
        out = outputs[0]
        out['market'], out['start'] = market, start
        return out
    if len(outputs) > 1:
        out = dict(outputs[0], market=market, start=start)
        for key in ('gaps','conflicts','records','beyond_tracking','known_gap_ids',
                    'publication_unknown','not_yet_published','contract_required','known'):
            if any(key in item for item in outputs):
                merged = []
                for mic,item in zip(exchanges,outputs):
                    for value in item.get(key,[]):
                        if key in ('gaps','conflicts'):
                            value = dict(value, market=mic)
                        if value not in merged:
                            merged.append(value)
                out[key] = sorted(merged) if key in ('records','known_gap_ids') else merged
        levels = {'verified':0,'single-source':1,'unverified':2,None:3}
        out['verification'] = max((item['verification'] for item in outputs),key=levels.__getitem__)
        statuses = {item['status'] for item in outputs}
        if statuses == {'complete'}:
            out['status'] = 'complete'
        elif statuses == {'unsupported'}:
            out['status'] = 'unsupported'
        elif statuses <= {'complete','partial','unsupported'}:
            out['status'] = 'partial'
        else:
            raise AssertionError('unknown coverage status')
        states = [item['tracking'] for item in outputs]
        out['tracking'] = _mr.markets.merge_tracking(
            (state['tracked_through'] for state in states), start=start, end=end, states=states)
        return out
    raise AssertionError('empty coverage range')


def _coverage_one_impl(market: str | None, scope: str, rules: Iterable[str], start: str, end: str,
             strict: bool = False, market_prefix: str | None = None, *, as_of: str | None = None,
             contract: str | None = None, require_tracked: bool = False) -> dict:
    """Implementation of coverage for already-read arguments."""
    import datetime as _dt
    market_prefix = _mr.registry.scope(scope).registry
    rules = list(rules)
    s0, s1 = _dt.date.fromisoformat(start), _dt.date.fromisoformat(end)
    if s1 < s0:
        raise ValueError("end must be after start (half-open interval)")
    reg = _mr._scopes(market_prefix)[scope]
    out = {"market": market, "scope": scope, "rules": rules, "start": s0.isoformat(), "end": s1.isoformat(),
           "status": "complete", "gaps": [], "conflicts": [], "records": [], "verification": None,
           "required_context": list(reg["requires"]), "excludes": list(reg["excludes"]),
           "scope_known": True, "dataset_digest": _mr.dataset_digest(), "citation": _mr._citation_impl()}
    if as_of is not None:
        out.update({"as_of": as_of, "publication_unknown": [], "not_yet_published": []})
    out["beyond_tracking"] = []
    levels = {"verified": 0, "single-source": 1, "unverified": 2}
    worst = -1
    touched: set[str] = set()
    any_record_for_scope = False
    need_contract: list = []
    keyed_used = False
    tracking_dates = []
    release_next = _dt.date.fromisoformat(_mr._release_date()) + _dt.timedelta(days=1)
    for rule in rules:
        targets = _mr.registry.storage_scopes(rule, scope, market)
        if contract is not None:
            for target in targets:
                _mr._parse_contract_impl(contract, s0.isoformat(), target)
        cands = [r for r in _mr.records() if r.rule == rule and _mr._market_matches(r.market, market)
                 and r.scope in targets and not (strict and r.verification == "unverified")]
        if cands:
            any_record_for_scope = True
        selectors = any(r.contracts is not None for r in cands) or any(
            g.get("contracts") is not None for target in targets for g in _mr._gaps_for_impl(market, target, rule, s0.isoformat(), s1.isoformat(), market_prefix))
        # walk day by day over interval boundaries only (records change at effective_from/effective_to)
        cuts = {s0, s1}
        for r in cands:
            for b in (r.effective_from, r.effective_to):
                if b:
                    bd = _dt.date.fromisoformat(b)
                    if s0 < bd < s1:
                        cuts.add(bd)
        if contract is not None and selectors:   # selector features change at month boundaries
            cuts.update(_dt.date.fromisoformat(x) for x in _mr._month_iter(s0.isoformat(), s1.isoformat()))
        cuts = sorted(cuts)
        for a, b in zip(cuts, cuts[1:]):
            try:
                lscope = _mr.registry.lookup_scope(rule, scope, market, a.isoformat())
            except _mr.registry.RecordLookupGap:
                tt = None
            else:
                tt = _mr._tracked_through_impl(market, lscope)
            tracking_dates.append(tt)
            tt_next = None if tt is None else _dt.date.fromisoformat(tt) + _dt.timedelta(days=1)
            active = [r for r in cands if r.active_on(a.isoformat())]
            if contract is None and any(r.contracts is not None for r in active):
                need_contract.append({"rule": rule, "from": a.isoformat(), "to": b.isoformat(),
                                      "record_ids": [r.id for r in active]})
                continue
            if contract is not None:
                keyed_used |= any(r.contracts is not None for r in active)
                active = [r for r in active if r.applies_to(contract, a.isoformat())]
            if not active:
                kg = [g for target in targets
                      for g in _mr._gaps_for_impl(market, target, rule, a.isoformat(), b.isoformat(), market_prefix, contract=contract)]
                out["gaps"].append({"rule": rule, "market": market, "reason_code": "MISSING_EXCHANGE",
                                    "from": a.isoformat(), "to": b.isoformat(),
                                    "known_gap_ids": [g["gap_id"] for g in kg],
                                    "known": [{"gap_id": g["gap_id"], "severity": g["severity"], "status": g["status"],
                                               "reason": g["reason"]} for g in kg]})
            elif _mr._conflicting(active, market):
                out["conflicts"].append({"rule": rule, "from": a.isoformat(), "to": b.isoformat(),
                                         "record_ids": [r.id for r in active]})
            else:
                if as_of is not None:
                    for key, st in (("publication_unknown", "unknown"), ("not_yet_published", "not_yet")):
                        ids = [r.id for r in active if _mr.publication_state(r, as_of) == st]
                        if ids:
                            out[key].append({"rule": rule, "from": a.isoformat(), "to": b.isoformat(), "record_ids": ids})
                # Tracked records share one boundary. Untracked open records retain
                # their historical warning; closed records start at release day + 1.
                carried = {}
                for r in active:
                    boundary = tt_next if tt_next is not None else (a if r.effective_to is None else release_next)
                    lo = max(a, boundary)
                    if lo < b:
                        carried.setdefault(lo, []).append(r.id)
                for lo, ids in sorted(carried.items()):
                    out["beyond_tracking"].append({"rule": rule, "from": lo.isoformat(), "to": b.isoformat(),
                                                   "record_ids": ids})
            for r in active:
                touched.add(r.id); worst = max(worst, levels[r.verification])
    out["tracking"] = _mr.markets.merge_tracking(tracking_dates, start=start, end=end)
    out["records"] = sorted(touched)
    if contract is not None:
        out["contract"] = contract
    if need_contract:
        out["contract_required"] = need_contract
    if (need_contract or keyed_used) and "contract" not in out["required_context"]:
        out["required_context"].append("contract")
    out["known_gap_ids"] = sorted({gid for g in out["gaps"] for gid in g["known_gap_ids"]})
    if not any_record_for_scope:
        # unsupported — but is it a *known* unknown? An agent should report G-xxxx, not just "no rule".
        kg = [g for r in rules
              for target in _mr.registry.storage_scopes(r, scope, market)
              for g in _mr._gaps_for_impl(market, target, r, s0.isoformat(), s1.isoformat(), market_prefix)]
        out["known_gap_ids"] = sorted({g["gap_id"] for g in kg})
        out["known"] = [{"gap_id": g["gap_id"], "severity": g["severity"], "status": g["status"], "reason": g["reason"]} for g in kg]
    out["verification"] = {0: "verified", 1: "single-source", 2: "unverified"}.get(worst)
    if not any_record_for_scope:
        out["status"] = "unsupported"
    elif out["gaps"] or out["conflicts"] or out.get("publication_unknown") or out.get("not_yet_published") \
            or out.get("contract_required") or (require_tracked and out["beyond_tracking"]):
        out["status"] = "partial"
    return out


def rule_at(rule: str, date: str, scope: str = "stock", market: str | None = None, strict: bool = False,
            *, as_of: str | None = None, contract: str | None = None, require_tracked: bool = False):
    """Value of ``rule`` in force on ``date``. See ``record_at`` (including ``as_of``, ``contract`` and
    ``require_tracked``). A rule recorded per instrument family (ticks, China member fees/holding/sessions)
    is looked up under the family of ``scope``, as ``tick_size()``, ``resolve()`` and ``rules_for()`` do; ``record_at`` itself reads exactly the scope
    it is given."""
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    strict = _mr.require(_mr.read_argument(strict, 'strict', optional=False))
    require_tracked = _mr.require(_mr.read_argument(require_tracked, 'require_tracked', optional=False))
    date = _mr.require(_mr.read_argument(date, 'date', optional=False))
    as_of = _mr.require(_mr.read_argument(as_of, 'as_of', optional=True))
    rule = _mr.argument_text(rule)
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    contract = _mr.argument_text(contract)
    return _mr._rule_at_impl(rule, date, scope, market, strict, as_of=as_of, contract=contract, require_tracked=require_tracked)


def _rule_at_impl(rule: str, date: str, scope: str = "stock", market: str | None = None, strict: bool = False,
            *, as_of: str | None = None, contract: str | None = None, require_tracked: bool = False):
    """Implementation of rule_at for already-read arguments."""
    try:
        return _mr.markets.answer_for(rule, scope, date, _mr.read.market_selection(market), strict=strict,
                                  as_of=as_of, contract=contract, require_tracked=require_tracked,
                                  lookup=True).record.value
    except (_mr.markets.Missing, _mr.markets.NotForScope) as exc:
        raise _mr.markets.public_error(exc) from exc



@_mr.lru_cache(maxsize=None)
def _rules_recorded(scope: str, market: str | None) -> dict:
    """rule → sorted tuple of (effective_from, effective_to) of the records stored under exactly ``scope``."""
    out: dict = {}
    for r in _mr.records():
        if r.scope == scope and _mr._market_matches(r.market, market):
            out.setdefault(r.rule, set()).add((r.effective_from, r.effective_to))
    return {k: tuple(sorted(v, key=lambda t: (t[0], t[1] or "9999-12-31"))) for k, v in sorted(out.items())}


def rules_for(scope: str = "stock", market: str | None = None) -> dict:
    """Rule names the dataset holds for ``scope`` → their intervals ``[[effective_from, effective_to], …]``
    (``effective_to`` None = open-ended), both sorted.

    This inventory lists all matching records (None = all markets); it does not assert a common value.
    Rules recorded per instrument family
    (ticks, China member fees/holding/sessions) are listed from the family of ``scope``, as ``tick_size()`` and ``resolve()`` look them up. An empty dict means
    the dataset holds nothing for that scope / market — not that the instrument has no rules.

    Ask for a rule by the exact name listed here: a name that is absent cannot be answered, and a similar-looking
    name is a different rule (``price_limit_pct`` is a fraction of the previous close; futures scopes carry
    ``price_limit_pct_of_prev_settlement``)."""
    market = _mr.require(_mr.read_argument(market, 'market', optional=True))
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    return _mr._rules_for_impl(scope, market)


def _rules_for_impl(scope: str = "stock", market: str | None = None) -> dict:
    """Implementation of rules_for for already-read arguments."""
    out = {k: [list(iv) for iv in v] for k, v in _mr._rules_recorded(scope, market).items()}
    for rule in _mr._FAMILY_RULES:
        targets = _mr.registry.storage_scopes(rule, scope, market)
        ivs = {iv for target in targets for iv in _mr._rules_recorded(target, market).get(rule, ())}
        if ivs:
            out[rule] = [list(iv) for iv in sorted(ivs, key=lambda iv: (iv[0], iv[1] or '9999-12-31'))]
    return dict(sorted(out.items()))


@_mr.lru_cache(maxsize=None)
def _market_codes() -> tuple:
    """Every market code a record carries (ISO 10383 MICs), sorted; a '+'-joined market counts once per code."""
    return tuple(sorted({m for r in _mr.records() for m in r.market.split("+")}))


@_mr.lru_cache(maxsize=None)
def _scopes_recording(rule: str) -> tuple:
    return tuple(sorted({r.scope for r in _mr.records() if r.rule == rule}))


def markets_recorded(scope: str) -> list:
    """Market codes on which the dataset holds any record stored under ``scope`` (sorted; [] = none)."""
    scope = _mr.argument_text(scope)
    if scope is not None:
        _mr.registry.scope(scope)
    return _mr._markets_recorded_impl(scope)


def _markets_recorded_impl(scope: str) -> list:
    """Implementation of markets_recorded for already-read arguments."""
    return sorted({m for r in _mr.records() if r.scope == scope for m in r.market.split("+")})


def _family_scope(rule: str, scope: str, market: str | None, date: str) -> str | None:
    """The family scope holding ``rule`` for ``scope`` when that is another scope, else None (see tick_family)."""
    if rule not in _mr._FAMILY_RULES:
        return None
    try:
        fam = _mr.registry.lookup_scope(rule, scope, market, date)
    except _mr.registry.RecordLookupGap:
        return None  # No candidate exists: there is no alternative family to suggest.
    return fam if fam != scope else None


def similar_names(name: str, candidates: Iterable[str], n: int = 3) -> list:
    """Candidates that contain ``name`` or are contained in it, then close spellings; at most ``n``."""
    import difflib
    cands = sorted(set(candidates) - {name})
    hits = [c for c in cands if name in c or c in name]
    hits += [c for c in difflib.get_close_matches(name, cands, n=n, cutoff=0.6) if c not in hits]
    return hits[:n]


def _miss_hint(rule: str, scope: str, market: str | None, date: str) -> str:
    """Why a lookup found nothing, as a clause appended to the KeyError message ('' when there is nothing to add)."""
    have = _mr._rules_recorded(scope, market)
    where = f"scope {scope!r}" + (f" on market {market}" if market else "")
    if rule in have:
        ivs = have[rule]
        if any(a <= date and (b is None or date < b) for a, b in ivs):
            return ""   # an interval covers the date: the miss is about strict / contract, already said
        if len(ivs) <= 4:
            return "; records of this rule exist for " + ", ".join(f"[{a}, {b or '∞'})" for a, b in ivs)
        last = ivs[-1][1]
        return f"; {len(ivs)} intervals of this rule exist between {ivs[0][0]} and {last or '∞'}, none covers {date}"
    fam = _mr._family_scope(rule, scope, market, date)
    if fam:
        return f"; {rule} is recorded per instrument family — ask under scope {fam!r} (tick queries and rule decisions select this family automatically)"
    if not have:
        on = _mr._markets_recorded_impl(scope) if market else []
        if on:   # the scope is recorded, only not on this market: say where, and whether the code is one we use at all
            known = market in _mr._market_codes()
            return (f"; scope {scope!r} is recorded on market(s) {', '.join(on)}, not on {market!r}"
                    + ("" if known else f" — {market!r} is not a market code used in the dataset (codes are ISO 10383 "
                                        f"MICs: {', '.join(_mr._market_codes())})"))
        return f"; the dataset holds no rule at all for {where}"
    close = _mr.similar_names(rule, have)
    # the scopes of the asked market's own family first, and `stock` before the rest: a fee asked under a board scope
    # (main_board) must be told to ask under `stock`, however many other scopes record the rule
    own = _mr._scopes(_mr._market_prefix_for_impl(market))
    others = sorted(_mr._scopes_recording(rule), key=lambda x: (x not in own, x != "stock"))
    return (f"; {where} has no rule named {rule!r}" + (f" — closest name(s): {', '.join(close)}" if close else "")
            + f"; rules recorded for it: {', '.join(have)}"
            + (f"; {rule} is recorded under scope(s): {', '.join(others[:5])}"
               + (f" and {len(others) - 5} more" if len(others) > 5 else "") if others else ""))

