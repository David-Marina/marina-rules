"""One exchange-selection policy for point queries, calculators and checking.

Only read.py constructs selections from text. Joint and Unspecified assert a
common answer; neither permits taking the first successful exchange.
"""
from dataclasses import dataclass, replace
from typing import Union
from . import registry


@dataclass(frozen=True)
class Unspecified:
    pass


@dataclass(frozen=True)
class One:
    mic: str


@dataclass(frozen=True)
class Joint:
    mics: frozenset


MarketSel = Union[Unspecified, One, Joint]


class MarketRequired(LookupError):
    def __init__(self, values, records=()):
        self.values, self.records = values, records
        self.reason_code = 'MARKET_REQUIRED'
        self.missing_markets, self.answered_markets = (), tuple(sorted(values))
        super().__init__('answers differ by exchange; name one exchange: ' + repr(values))


class NotForScope(KeyError):
    reason_code = 'NOT_FOR_SCOPE'

    def __init__(self, scope, exchanges, allowed):
        self.exchanges, self.scope_markets = tuple(exchanges), tuple(allowed)
        self.missing_markets, self.answered_markets = (), ()
        super().__init__(f'NOT_FOR_SCOPE: {scope!r} has markets {list(allowed)}; requested {list(exchanges)}')


class ExchangeNotOpen(KeyError):
    reason_code = 'EXCHANGE_NOT_OPEN'

    def __init__(self, openings):
        self.openings = dict(sorted(openings.items()))
        self.missing_markets, self.answered_markets = (), ()
        super().__init__('EXCHANGE_NOT_OPEN: ' + '; '.join(
            f'{mic} opens on {day}' for mic, day in self.openings.items()))


class Missing(KeyError):
    reason_code = 'MISSING_EXCHANGE'
    action = 'name one exchange, or a joint market of the answered ones'

    def __init__(self, rule, scope, date, errors, gaps, answered=(), single=False, calculation=None):
        self.action = 'check the rule coverage for this exchange and date' if single else type(self).action
        self.missing_markets = tuple(sorted(errors))
        self.answered_markets = tuple(sorted(answered))
        self.exchanges, self.gaps = self.missing_markets, tuple(gaps)
        detail = '; '.join(f'{mic}: {errors[mic].args[0]}' for mic in self.missing_markets)
        # a calculation needs several rules; which one is missing is in each exchange's detail
        head = (f'no record of {rule} for {scope} on {date}' if calculation is None else
                f'{calculation} for {scope} on {date} cannot be computed: at least one of the rules it needs ({rule}) has no record')
        super().__init__(f'{head}; missing exchanges {list(self.missing_markets)}; {detail}; {self.action}')


def exchanges_for(scope, sel, date):
    allowed = registry.scope(scope).markets
    if isinstance(sel, Unspecified):
        requested = tuple(sorted(allowed))
    elif isinstance(sel, One):
        if sel.mic not in allowed:
            raise NotForScope(scope, (sel.mic,), allowed)
        requested = (sel.mic,)
    elif isinstance(sel, Joint):
        if not sel.mics or not sel.mics <= set(allowed):
            raise NotForScope(scope, sorted(sel.mics), allowed)
        requested = tuple(sorted(sel.mics))
    else:
        raise TypeError('internal: expected MarketSel')
    closed = {mic: registry.market(mic).opened for mic in requested
              if registry.market(mic).opened is not None and date < registry.market(mic).opened}
    if isinstance(sel, Unspecified):
        opened = tuple(mic for mic in requested if mic not in closed)
        if opened:
            return opened
        raise ExchangeNotOpen(closed)
    if isinstance(sel, (One, Joint)):
        if closed:
            raise ExchangeNotOpen(closed)
        return requested
    raise TypeError('internal: expected MarketSel')


@dataclass(frozen=True)
class RuleAnswer:
    by_exchange: dict
    scope: str

    @property
    def records(self):
        return tuple({r.id: r for r in self.by_exchange.values()}[k]
                     for k in sorted({r.id for r in self.by_exchange.values()}))

    @property
    def record(self):
        rows = self.records
        if len(rows) == 1:
            return rows[0]
        if len(rows) > 1:
            ends = [r.effective_to for r in rows if r.effective_to is not None]
            published = [r.published_at for r in rows]
            sources = []
            for r in rows:
                for source in r.sources:
                    if source not in sources:
                        sources.append(source)
            common = replace(rows[0], id=None, market='+'.join(sorted(self.by_exchange)),
                effective_from=max(r.effective_from for r in rows), effective_to=min(ends) if ends else None,
                published_at=None if None in published else max(published), sources=tuple(sources),
                record_ids=tuple(r.id for r in rows), scope=self.scope, notes="", file=None, recorded_at=None,
                contracts=rows[0].contracts if all(r.contracts == rows[0].contracts for r in rows) else None,
                verification=max((r.verification for r in rows), key={'verified':0,'single-source':1,'unverified':2}.__getitem__))
            return common
        raise AssertionError('empty determined answer')


def answer_for(rule, scope, date, sel, *, strict=False, as_of=None, contract=None,
               require_tracked=False, lookup=True):
    """Select within each exchange, reject missing/publication errors, then compare.

    lookup=False is for the stored-scope record API and declared price lookup
    targets; the caller has already chosen the storage scope in those cases.
    """
    from . import (_record_one_impl, _require_tracked, _gaps_for_impl,
                   NotYetPublished, PublicationUnknown, ContractRequired)
    exchanges = exchanges_for(scope, sel, date)
    found, errors, gaps = {}, {}, []
    for mic in exchanges:
        target = scope
        try:
            if lookup is True:
                target = registry.lookup_scope(rule, scope, mic, date)
            elif lookup is False:
                target = scope
            elif lookup == "price":
                target = registry.price_scope(rule, scope, mic, date, strict)
            else:
                raise TypeError('internal: unknown record lookup policy')
            found[mic] = _record_one_impl(rule, date, target, mic, strict, as_of=as_of, contract=contract)
        except (NotYetPublished, PublicationUnknown, ContractRequired):
            raise
        except registry.RecordLookupGap as exc:
            errors[mic] = KeyError(str(exc))
            for gap_scope in registry.lookup_candidates(scope, mic):
                gaps.extend(_gaps_for_impl(mic, gap_scope, rule, date, date+'\x00', registry.scope(scope).registry, contract=contract))
        except KeyError as exc:
            errors[mic] = exc
            targets = set(registry.lookup_candidates(scope, mic)) | {target}
            for gap_scope in sorted(targets):
                gaps.extend(_gaps_for_impl(mic, gap_scope, rule, date, date+'\x00', registry.scope(scope).registry, contract=contract))
    if errors:
        raise Missing(rule, scope, date, errors, gaps, found, single=len(exchanges) == 1)
    if len(found) == len(exchanges) and found:
        first = found[exchanges[0]]
        if all((r.value,r.unit) == (first.value,first.unit) for r in found.values()):
            if require_tracked:
                for mic,r in found.items():
                    _require_tracked(r, date, mic, r.scope)
            return RuleAnswer(found, scope)
        if any((r.value,r.unit) != (first.value,first.unit) for r in found.values()):
            raise MarketRequired({m:{'value':r.value,'unit':r.unit} for m,r in found.items()},
                                 tuple({r.id:r for r in found.values()}.values()))
        raise AssertionError('unclassified record comparison')
    raise AssertionError('unclassified market answer')


def common_results(scope, sel, date, compute, key=lambda value: value, *, rules, calculation):
    """Complete each exchange's calculation before comparing its result."""
    try:
        exchanges = exchanges_for(scope, sel, date)
    except NotForScope as exc:
        raise public_error(exc) from exc
    from . import NotYetPublished, PublicationUnknown, ContractRequired, BeyondTracking
    results, errors = {}, {}
    for mic in exchanges:
        try:
            results[mic] = compute(mic)
        except (NotYetPublished, PublicationUnknown, ContractRequired, BeyondTracking):
            raise
        except KeyError as exc:
            errors[mic] = exc
    if errors:
        if len(exchanges) == 1:
            exc = errors[exchanges[0]]
            if hasattr(exc, 'reason_code'):
                raise public_error(exc) from exc
            missing = Missing(', '.join(rules), scope, date, errors, (), single=True, calculation=calculation)
            raise public_error(missing) from missing
        missing = Missing(', '.join(rules), scope, date, errors, (), results, calculation=calculation)
        raise public_error(missing) from missing
    if results:
        first = next(iter(results.values()))
        if all(key(value) == key(first) for value in results.values()):
            return merge_result_records(tuple(results.values()))
        if any(key(value) != key(first) for value in results.values()):
            raise MarketRequired(results)
        raise AssertionError('unclassified calculated comparison')
    raise AssertionError('empty exchange range')


def minimum_band_missing(scope, date, mic, cause):
    """One explanation shared by the calculator and the checker's RULE_MISSING."""
    declaration = registry.scope(scope).spec['price_lookup']['limit_price_min_tick']
    targets = declaration['by_market'][mic] if mic in declaration['by_market'] else declaration['order']
    first = min((r.effective_from for target in targets
                 for r in records_for('limit_price_min_tick', scope if target == 'self' else target)
                 if mic in r.market.split('+')), default=None)
    if first is not None and date < first:
        absence = f'before its first record on {first}'
    elif first is None or date >= first:
        absence = f'on {date}'
    else:
        raise AssertionError('unclassified minimum-band interval')
    error = public_error(cause)
    error.args = (f'the limit price for {scope} on {mic} on {date} depends on whether the band '
                  'was floored at one tick on that date; the limit_price_min_tick rule is not '
                  f'recorded for this exchange and scope {absence}',)
    return error


def effective_exchange(code, sel, date):
    info = registry.code(code, date)
    if isinstance(sel, One):
        if info.exchange is not None and sel.mic != info.exchange:
            raise ValueError(f'market {sel.mic} contradicts code {code} allocation {info.exchange}')
        return sel.mic
    if isinstance(sel, Joint):
        if info.exchange is not None and info.exchange in sel.mics:
            return info.exchange
        raise MarketRequired({'code':code,'exchange':info.exchange,'requested':sorted(sel.mics)})
    if isinstance(sel, Unspecified):
        if info.exchange is not None:
            return info.exchange
        raise MarketRequired({'code':code,'exchange':None})
    raise TypeError('internal: expected MarketSel')


_record_snapshot = None
_record_index = {}

def records_for(rule, scope):
    """Index the current immutable record tuple; never reuse another dataset's index."""
    from . import records
    global _record_snapshot, _record_index
    current = records()
    if current is not _record_snapshot:
        index = {}
        for rec in current:
            index.setdefault((rec.rule, rec.scope), []).append(rec)
        _record_index, _record_snapshot = index, current
    return _record_index.get((rule, scope), ())


def checking_market(sel, effective):
    """Allocation cannot turn a previously ambiguous unspecified fill into a stamp.

    Resolve identity for same-day consistency, but require a common rule answer
    for an unspecified market. Explicit joint spellings retain the checker's
    existing code-qualified exchange interpretation.
    """
    if isinstance(sel, Unspecified):
        return None
    if isinstance(sel, (One, Joint)):
        return effective
    raise TypeError('internal: expected MarketSel')


def checking_tick_scope(scope, sel, date):
    """Preserve the checker's family-grid diagnostics without widening a range.

    A named exchange has a single family grid, even if the later board-band check
    refuses that scope. A multi-exchange question must retain the asked scope's
    exchange range before family lookup happens inside answer_for.
    """
    if isinstance(sel, One):
        try:
            return registry.lookup_scope('tick_size', scope, sel.mic, date)
        except registry.RecordLookupGap as exc:
            missing = Missing('tick_size', scope, date, {sel.mic:KeyError(str(exc))}, (), single=True)
            raise public_error(missing) from exc
    if isinstance(sel, (Joint, Unspecified)):
        return scope
    raise TypeError('internal: expected MarketSel')


def merge_result_records(results):
    """Equal calculated values retain only common provenance."""
    first = results[0]
    if isinstance(first, list):
        return [merge_result_records(tuple(items[i] for items in results)) for i in range(len(first))]
    if isinstance(first, dict) and 'record_id' in first:
        ids = sorted({rid for item in results for rid in
                      ([item['record_id']] if item['record_id'] else item.get('record_ids', ()))})
        if len(ids) > 1:
            return dict(first, record_id=None, record_ids=ids)
    return first


def merge_tracking(dates, date=None, start=None, end=None, states=None):
    """The single tracking reduction for points and half-open coverage ranges."""
    dates = tuple(dates)
    tt = min(dates) if dates and None not in dates else None
    known = [d for d in dates if d is not None]
    if date is not None:
        beyond = any(date > d for d in known)
        return {'tracked_through': tt, 'beyond': True if beyond else (None if tt is None else False)}
    if start is not None and end is not None:
        import datetime as dt
        lo = max(start, (dt.date.fromisoformat(min(known)) + dt.timedelta(days=1)).isoformat()) if known else end
        beyond = {'from':lo, 'to':end} if lo < end else None
        if states is not None:
            beyond = min((s['beyond'] for s in states if s['beyond'] is not None),
                         key=lambda iv:iv['from'], default=None)
        return {'tracked_through': tt, 'beyond': beyond}
    raise TypeError('tracking requires a point or interval')


def tracking_dates(rule, scope, date, sel):
    """Storage-aware tracking; a missing storage selection is explicitly untracked."""
    from . import _tracked_one
    try:
        exchanges = exchanges_for(scope, sel, date)
    except (NotForScope, ExchangeNotOpen):
        return ()
    dates = []
    for mic in exchanges:
        if rule is None:
            dates.append(_tracked_one(mic, scope))
        else:
            target = registry.tracking_scope(rule, scope, mic, date)
            if target is None:
                dates.append(None)  # Explicitly no record-bearing scope on this date.
            else:
                dates.append(_tracked_one(mic, target))
    return tuple(dates)


def exception_fields(exc):
    return {key: getattr(exc, key) for key in
            ('reason_code', 'missing_markets', 'answered_markets', 'values', 'openings') if hasattr(exc, key)}


def public_error(exc):
    """Retain the historical KeyError API and its machine-readable refusal."""
    error = KeyError(exc.args[0])
    for key, value in exception_fields(exc).items():
        setattr(error, key, value)
    return error


def exchange_ranges(scope, sel, start, end):
    """Named unopened exchanges remain as gaps; unspecified ones enter at opening."""
    import datetime as dt
    last = (dt.date.fromisoformat(end) - dt.timedelta(days=1)).isoformat()
    if isinstance(sel, Unspecified):
        members = exchanges_for(scope, sel, last)
    elif isinstance(sel, (One, Joint)):
        members = exchanges_for(scope, sel, '9999-12-31')
    else:
        raise TypeError('internal: expected MarketSel')
    return tuple((mic, min(end, max(start, registry.market(mic).opened or start)),
                  not isinstance(sel, Unspecified)) for mic in members)


def has_untracked_answer(answer, date):
    """Only an untracked exchange's own carry-forward triggers this warning."""
    from . import _tracked_one, _untracked_answer
    if isinstance(answer, RuleAnswer):
        return any(_tracked_one(mic, rec.scope) is None and _untracked_answer(rec, date)
                   for mic,rec in answer.by_exchange.items())
    from . import RuleConflict
    if answer is None or isinstance(answer, (KeyError, registry.RegistryGap, MarketRequired, RuleConflict)):
        return False  # Refusal outcomes never carry a carry-forward warning.
    raise TypeError('unclassified tracking outcome')
