"""Frozen base behaviour, compressed by repeated date/market vectors (no exemptions)."""
import json
from pathlib import Path
import pytest
import marina_rules_core as mr
from marina_rules_core import registry, equity, contract

FIXTURE = json.loads((Path(__file__).parent / 'fixtures/registry_equivalence.json').read_text())


def test_lookup_cartesian_grid():
    count = 0
    for prefix, scope, rule, outcomes, required in FIXTURE['grid']:
        assert registry.required_context(rule, scope, prefix) == required, (scope, rule)
        for mic, expected in zip(FIXTURE['markets'], outcomes):
            assert mr._lookup_scope_impl(rule, scope, mic) == expected, (scope, rule, mic)
            for date in FIXTURE['dates'][rule]:
                assert registry.lookup_scope(rule, scope, mic, date) == expected, (scope, rule, mic, date)
                count += 1
    assert count == FIXTURE['case_count'] == 4203840


def test_tick_families():
    for scope, outcomes in FIXTURE['tick']:
        for mic, expected in zip(FIXTURE['markets'], outcomes):
            assert mr._tick_family_impl(scope, mic) == expected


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


def test_date_dependent_arithmetic_lookups():
    for scope, mic, day, rounding, minimum in FIXTURE['price_helpers']:
        assert _outcome(mr._rounding_record, scope, day, mic, False, None) == rounding, (scope, mic, day)
        assert _outcome(mr._min_tick_value, scope, day, mic, None) == minimum, (scope, mic, day)
    for mic, day, expected in FIXTURE['transfer_helpers']:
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
        assert _outcome(mr._rounding_record, scope, day, reverse, False, None) == rounding
        assert _outcome(mr._min_tick_value, scope, day, reverse, None) == minimum


def test_allocation_classes_and_declared_tick_map():
    for digits, expected in FIXTURE['allocation_classes']:
        if expected is None:
            with pytest.raises(registry.RegistryGap):
                registry.code(digits)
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
    assert digest([dataclasses.asdict(r) for r in mr.records()]) == FIXTURE['records_sha256']
    assert digest({p: mr.scopes(p) for p in ('cn', 'hk', 'us')}) == FIXTURE['legacy_scopes_sha256']
    from marina_rules_core import read
    assert set(read._context_specs()) == set(FIXTURE['context_specs'])
    for key, (kind, values) in read._context_specs().items():
        assert kind == FIXTURE['context_specs'][key][0]
        if kind == 'str':
            assert sorted(values, key=str) == FIXTURE['context_specs'][key][1]
        # Old bool/int 'values' were collected assertion examples, never admission
        # domains: bool uses the full Boolean domain; int uses the reader bounds.
