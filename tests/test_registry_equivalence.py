"""Frozen base behaviour, compressed by repeated date/market vectors (no exemptions)."""
import json
from pathlib import Path
import pytest
import marina_rules_core as mr
from marina_rules_core import registry, equity, contract

FIXTURE = json.loads((Path(__file__).parent / 'fixtures/registry_equivalence.json').read_text())


def _candidate_expected(rule, scope, mic, day, previous):
    candidates = registry.scope(scope).spec.get('lookup_candidates', {})
    if mic not in candidates:
        return previous
    targets = {scope if t == 'self' else t for t in candidates[mic]}
    active = {r.scope for r in mr.records() if r.rule == rule and r.scope in targets
              and mic in r.market.split('+') and (day is None or r.active_on(day))}
    return next(iter(active)) if len(active) == 1 else None


def test_lookup_cartesian_grid():
    count = 0
    for prefix, scope, rule, outcomes, required in FIXTURE['grid']:
        assert registry.required_context(rule, scope, prefix) == required, (scope, rule)
        for mic, expected in zip(FIXTURE['markets'], outcomes):
            undated = _candidate_expected(rule, scope, mic, None, expected)
            if undated is None:
                with pytest.raises(registry.RecordLookupGap, match='supply a date'): mr._lookup_scope_impl(rule, scope, mic)
            else:
                assert mr._lookup_scope_impl(rule, scope, mic) == undated, (scope, rule, mic)
            for date in FIXTURE['dates'][rule]:
                target = _candidate_expected(rule, scope, mic, date, expected)
                closed={m:registry.market(m).opened for m in mic.split('+')
                        if registry.market(m).opened and date<registry.market(m).opened} if mic else {}
                if closed:
                    from marina_rules_core.markets import ExchangeNotOpen
                    with pytest.raises(ExchangeNotOpen) as caught: registry.lookup_scope(rule,scope,mic,date)
                    assert caught.value.openings==closed
                elif target is None:
                    with pytest.raises(registry.RecordLookupGap): registry.lookup_scope(rule, scope, mic, date)
                else:
                    assert registry.lookup_scope(rule, scope, mic, date) == target, (scope, rule, mic, date)
                count += 1
    assert count == FIXTURE['case_count'] == 4203840


def test_tick_families():
    for scope, outcomes in FIXTURE['tick']:
        for mic, expected in zip(FIXTURE['markets'], outcomes):
            assert mr._tick_family_impl(scope, mic) == _candidate_expected('tick_size', scope, mic, None, expected)


def test_code_and_alias_conventions():
    for digits, board, nonstock in FIXTURE['codes']:
        assert equity.board_for_code(digits) == (tuple(board) if board else None)
        assert equity.not_a_stock_code(digits) == nonstock
    for alias, mic in FIXTURE['aliases'].items():
        assert registry.alias(alias) == mic
    for old, profile in [('suffix','board_suffix'),('tokens','code_exchange'),('adapter','adapter')]:
        assert dict(registry.aliases(profile)) == FIXTURE['alias_tables'][old]


def test_event_selection():
    for ctx, expected in FIXTURE['events']:
        assert contract.special_scope_facts(ctx) == expected


def test_registry_references_and_immutability():
    registry._validate(registry._from_yaml(mr.DATA_DIR))
    info = registry.scope('main_board')
    with pytest.raises((AttributeError, TypeError)):
        info.lookup['tick_size'] = 'no'
    with pytest.raises(AttributeError):
        info.name = 'no'


def _outcome(fn, *args):
    try:
        result = fn(*args)
        return ['ok', result.id if isinstance(result, mr.Record) else result]
    except Exception as exc:
        return ['error', type(exc).__name__]



def _price_expected(rule, scope, mic, day, previous):
    allowed = registry.scope(scope).markets
    members = mic.split('+') if mic else allowed
    if set(members) - set(allowed): return ['error', 'KeyError']
    closed = {m for m in members if registry.market(m).opened and day < registry.market(m).opened}
    if mic is not None and closed: return ['error', 'ExchangeNotOpen']
    members = [m for m in members if m not in closed]
    if not members: return ['error', 'ExchangeNotOpen']
    rows = []
    for member in members:
        try: target = registry.price_scope(rule, scope, member, day)
        except registry.RecordLookupGap: return ['error', 'KeyError']
        active = [r for r in mr.records() if r.rule == rule and r.scope == target
                  and member in r.market.split('+') and r.active_on(day)]
        if not active: return ['error', 'KeyError']
        if len(active) > 1: return ['error', 'RuleConflict']
        rows.append(active[0])
    if any((r.value,r.unit) != (rows[0].value,rows[0].unit) for r in rows):
        return ['error', 'MarketRequired']
    if rule == 'limit_price_min_tick': return ['ok', rows[0].value]
    ids = {r.id for r in rows}
    return ['ok', rows[0].id if len(ids) == 1 else None]

def test_date_dependent_arithmetic_lookups():
    for scope, mic, day, rounding, minimum in FIXTURE['price_helpers']:
        assert _outcome(mr._rounding_record, scope, day, mic, False, None) == _price_expected('limit_price_rounding', scope, mic, day, rounding), (scope, mic, day)
        assert _outcome(mr._min_tick_value, scope, day, mic, None) == _price_expected('limit_price_min_tick', scope, mic, day, minimum), (scope, mic, day)
    for mic, day, expected in FIXTURE['transfer_helpers']:
        if mic is None or '+' in mic:
            members = mic.split('+') if mic else [m for m in registry.scope('stock').markets
                if registry.market(m).opened is None or day >= registry.market(m).opened]
            per_exchange = []
            for member in members:
                rows = [r for r in mr.records() if r.rule == 'transfer_fee_each_side' and r.scope == 'stock'
                        and member in r.market.split('+') and r.active_on(day)]
                per_exchange.append(rows)
            if any(not rows for rows in per_exchange): expected = ['error', 'KeyError']
            elif any((rows[0].value,rows[0].unit) != (per_exchange[0][0].value,per_exchange[0][0].unit) for rows in per_exchange):
                expected = ['error', 'MarketRequired']
        assert _outcome(mr._transfer_fee_record, day, mic, False) == expected, (mic, day)


def test_alias_entry_point_differences_are_preserved():
    from marina_rules_core import adapt
    for token, board, exchanges, split in FIXTURE['alias_behaviour']:
        assert equity.board_for_code('600000.' + token) == (tuple(board) if board else None)
        assert sorted(equity.code_exchanges('600000.' + token)) == exchanges
        assert adapt.split_code('600000.' + token) == (tuple(split) if split else None)


def test_joint_market_spelling_does_not_change_lookup():
    # Existing market matching is by set, including on the price-lookup path.
    for scope, mic, day, rounding, minimum in FIXTURE['price_helpers']:
        if mic is None or '+' not in mic:
            continue
        reverse = '+'.join(reversed(mic.split('+')))
        assert _outcome(mr._rounding_record, scope, day, reverse, False, None) == _price_expected('limit_price_rounding', scope, mic, day, rounding)
        assert _outcome(mr._min_tick_value, scope, day, reverse, None) == _price_expected('limit_price_min_tick', scope, mic, day, minimum)


def test_allocation_classes_and_declared_tick_map():
    for digits, expected in FIXTURE['allocation_classes']:
        if expected is None:
            info = registry.code(digits)
            assert (info.exchange, info.security_class, info.board) == (None, None, None)
        else:
            info = registry.code(digits)
            assert [info.exchange, info.security_class, info.board] == expected
            assert info.basis == 'convention'
    assert registry.tick_map() == FIXTURE['explicit_tick_map']


def test_record_values_and_original_scope_constraints_are_unchanged():
    import dataclasses
    import hashlib
    def digest(value):
        return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    # Values only: the free-text notes are data edits made in ordinary data releases
    # (2026.12.14 changed the notes of four US records and nothing else).
    assert digest([{k:v for k,v in dataclasses.asdict(r).items() if k not in ('record_ids', 'notes')}
                   for r in mr.records()]) == FIXTURE['record_values_sha256']
    assert digest({p: mr.scopes(p) for p in ('cn', 'hk', 'us')}) == FIXTURE['legacy_scopes_sha256']
    from marina_rules_core import read
    assert set(read._context_specs()) == set(registry.context_names())
    assert set(FIXTURE['context_specs']) <= set(read._context_specs())
    for key in FIXTURE['context_specs']:
        kind, values = read._context_specs()[key]
        assert kind == FIXTURE['context_specs'][key][0]
        if kind == 'str':
            assert sorted(values, key=str) == FIXTURE['context_specs'][key][1]
        # Old bool/int 'values' were collected assertion examples, never admission
        # domains: bool uses the full Boolean domain; int uses the reader bounds.
