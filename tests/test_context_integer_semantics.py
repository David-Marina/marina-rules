"""Integer arguments preserve the declarative scope decisions.

The literal oracle follows cn/scopes.yaml: main_board requires day >= 2 and,
after 2023-04-10 without approval, day >= 6; delisting_day1 and resumed listing
assert day == 1. Event validity checks a lower bound only. Registry maxima are
cell-reading bounds, not new API scope constraints. No resolver builds this table.
"""
import json

import pytest

from marina_rules_core import cli, contract, mcp_server, registry


# key, value, status, result.value, ordered scope_asserts for conflicts
INTEGER_DECISIONS = [
    ('listing_day_index', -100000, 'MISSING_CONTEXT', None, ['≥ 2', "≥ 6 from 2023-04-10 unless {'issue_regime': 'approval'}"]),
    ('listing_day_index', -1, 'MISSING_CONTEXT', None, ['≥ 2', "≥ 6 from 2023-04-10 unless {'issue_regime': 'approval'}"]),
    ('listing_day_index', 0, 'MISSING_CONTEXT', None, ['≥ 2', "≥ 6 from 2023-04-10 unless {'issue_regime': 'approval'}"]),
    ('listing_day_index', 1, 'MISSING_CONTEXT', None, ['≥ 2', "≥ 6 from 2023-04-10 unless {'issue_regime': 'approval'}"]),
    ('listing_day_index', 2, 'MISSING_CONTEXT', None, ["≥ 6 from 2023-04-10 unless {'issue_regime': 'approval'}"]),
    ('listing_day_index', 5, 'MISSING_CONTEXT', None, ["≥ 6 from 2023-04-10 unless {'issue_regime': 'approval'}"]),
    ('listing_day_index', 6, 'DETERMINED', 0.1, []),
    ('listing_day_index', 99999, 'DETERMINED', 0.1, []),
    ('listing_day_index', 100000, 'DETERMINED', 0.1, []),
    ('listing_day_index', 100000000000000000000, 'DETERMINED', 0.1, []),
    ('delisting_day_index', -100000, 'MISSING_CONTEXT', None, [1]),
    ('delisting_day_index', -1, 'MISSING_CONTEXT', None, [1]),
    ('delisting_day_index', 0, 'MISSING_CONTEXT', None, [1]),
    ('delisting_day_index', 1, 'DETERMINED', 'unlimited', []),
    ('delisting_day_index', 2, 'MISSING_CONTEXT', None, [1]),
    ('delisting_day_index', 99999, 'MISSING_CONTEXT', None, [1]),
    ('delisting_day_index', 100000, 'MISSING_CONTEXT', None, [1]),
    ('delisting_day_index', 100000000000000000000, 'MISSING_CONTEXT', None, [1]),
    ('event_day_index', -100000, 'MISSING_CONTEXT', None, ['must be an integer >= 1']),
    ('event_day_index', -1, 'MISSING_CONTEXT', None, ['must be an integer >= 1']),
    ('event_day_index', 0, 'MISSING_CONTEXT', None, ['must be an integer >= 1']),
    ('event_day_index', 1, 'DETERMINED', 'unlimited', []),
    ('event_day_index', 2, 'MISSING_CONTEXT', None, [1]),
    ('event_day_index', 99999, 'MISSING_CONTEXT', None, [1]),
    ('event_day_index', 100000, 'MISSING_CONTEXT', None, [1]),
    ('event_day_index', 100000000000000000000, 'MISSING_CONTEXT', None, [1]),
]

QUERIES = {
    'listing_day_index': ('2024-06-14', 'main_board', {'board': 'main_board', 'st_status': False}),
    'delisting_day_index': ('2024-06-14', 'delisting_day1', {'board': 'main_board'}),
    'event_day_index': ('2010-06-03', 'resumed_listing_day1_main',
                        {'board': 'main_board', 'listing_event': 'resumed_listing'}),
}


class IntegralSubclass(int):
    pass


def test_integer_oracle_covers_every_registered_integer_key():
    assert {row[0] for row in INTEGER_DECISIONS} == {
        key for key in registry.context_names() if registry.context_key(key).type == 'int'}


@pytest.mark.parametrize('key,value,status,result,assertions', INTEGER_DECISIONS)
@pytest.mark.parametrize('transport', ['python', 'mcp', 'cli', 'integral'])
def test_integer_context_scope_decisions(key, value, status, result, assertions, transport, capsys):
    day, scope, facts = QUERIES[key]
    ctx = dict(facts, **{key: IntegralSubclass(value) if transport == 'integral' else value})
    args = ('price_limit_pct', day, scope, 'XSHG')
    if transport == 'cli':
        text = ','.join(k + '=' + (str(v).lower() if isinstance(v, bool) else str(v)) for k, v in ctx.items())
        assert cli.main(['query', *args, '--context', text]) == 0
        out = json.loads(capsys.readouterr().out)
    else:
        fn = mcp_server.resolve if transport == 'mcp' else contract.resolve
        out = fn(*args, context=ctx)
    assert out['status'] == status
    assert (out['result']['value'] if out['result'] is not None else None) == result
    assert out['missing_context'] == []
    assert out['context_conflicts'] == [
        {'key': key, 'supplied': value, 'scope_asserts': constraint} for constraint in assertions]


@pytest.mark.parametrize('value,status,result,assertions', [
    (-1, 'MISSING_CONTEXT', None, ['must be an integer >= 1']),
    (0, 'MISSING_CONTEXT', None, ['must be an integer >= 1']),
    (2, 'DETERMINED', 0.1, []),
    (99999, 'DETERMINED', 0.1, []),
    (100000, 'DETERMINED', 0.1, []),
])
def test_ordinary_scope_retains_event_day_lower_bound_only(value, status, result, assertions):
    out = contract.resolve('price_limit_pct', '2024-06-14', 'main_board', 'XSHG',
                           context={'board': 'main_board', 'st_status': False, 'listing_day_index': 100,
                                    'listing_event': 'relisting', 'event_day_index': value})
    assert out['status'] == status
    assert (out['result']['value'] if out['result'] is not None else None) == result
    assert out['missing_context'] == []
    assert out['context_conflicts'] == [
        {'key': 'event_day_index', 'supplied': value, 'scope_asserts': constraint} for constraint in assertions]
