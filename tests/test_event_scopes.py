"""Listing decisions and unreformed S shares: boundaries, explicit facts, and unchanged ordinary checks."""
import csv
import datetime as dt
import json
import os
from pathlib import Path
import sys

import pytest
import yaml
import marina_rules as mr
from marina_rules.contract import resolve
from marina_rules.check import check_rows
from marina_rules_core import adapt

ROOT = Path(__file__).resolve().parents[1]
SCOPES = ('resumed_listing_day1_main', 'relisted_day1_main', 's_unreformed_main')
RECORDS = [r for r in mr.records() if r.scope in SCOPES]
GAPS = [g for g in yaml.safe_load((ROOT / 'data/cn/known_gaps.yaml').read_text())['gaps'] if g['scope'] in SCOPES]


def context(scope):
    return dict(mr.scopes()[scope]['asserts'])


def day_before(day):
    return (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()


@pytest.mark.parametrize('r', RECORDS, ids=lambda r: r.id)
def test_record_boundaries(r):
    for day in (r.effective_from, day_before(r.effective_to) if r.effective_to else '2026-12-01'):
        out = resolve('price_limit_pct', day, r.scope, r.market, context(r.scope))
        assert out['status'] == 'DETERMINED' and out['result']['value'] == r.value
        assert mr.rule_at('price_limit_pct', day, r.scope, r.market) == r.value
    if r.effective_to:
        out = resolve('price_limit_pct', r.effective_to, r.scope, r.market, context(r.scope))
        assert out['status'] == 'OUT_OF_COVERAGE' and out['known_gap_ids']
        with pytest.raises(KeyError):
            mr.rule_at('price_limit_pct', r.effective_to, r.scope, r.market)
    assert resolve('price_limit_pct', r.effective_from, r.scope, r.market, context(r.scope),
                   min_verification='verified')['status'] == 'UNVERIFIED'


@pytest.mark.parametrize('g', GAPS, ids=lambda g: g['gap_id'])
def test_every_gap(g):
    for day in (g['interval']['from'], day_before(g['interval']['to']) if g['interval']['to'] else '2026-12-01'):
        out = resolve('price_limit_pct', day, g['scope'], g['market'], context(g['scope']))
        assert out['status'] == 'OUT_OF_COVERAGE'
        assert out['known_gap_ids'] == [g['gap_id']]


@pytest.mark.parametrize('mic', ['XSHG', 'XSHE'])
@pytest.mark.parametrize('scope', SCOPES)
def test_timelines_tile(mic, scope):
    intervals = [(r.effective_from, r.effective_to) for r in RECORDS if r.market == mic and r.scope == scope]
    intervals += [(g['interval']['from'], g['interval']['to']) for g in GAPS if g['market'] == mic and g['scope'] == scope]
    intervals.sort()
    assert intervals[0][0] == '2006-07-01' and intervals[-1][1] is None
    assert all(a[1] == b[0] for a, b in zip(intervals, intervals[1:]))


@pytest.mark.parametrize('r', RECORDS, ids=lambda r: r.id)
def test_required_and_conflicting_context(r):
    ctx = context(r.scope)
    for key in ctx:
        missing = dict(ctx); del missing[key]
        out = resolve('price_limit_pct', r.effective_from, r.scope, r.market, missing)
        assert out['status'] == 'MISSING_CONTEXT' and key in out['missing_context']
        wrong = {'board': 'star', 'listing_event': 'ordinary_resumption', 'event_day_index': 2,
                 'share_reform_completed': True}[key]
        if key == 'listing_event':
            with pytest.raises(ValueError, match='bad_enum'):
                resolve('price_limit_pct', r.effective_from, r.scope, r.market, dict(ctx, **{key: wrong}))
            continue
        out = resolve('price_limit_pct', r.effective_from, r.scope, r.market, dict(ctx, **{key: wrong}))
        assert out['status'] == 'MISSING_CONTEXT'
        assert any(c['key'] == key for c in out['context_conflicts'])


@pytest.mark.parametrize('value', [True, 1.0, '1'])
def test_event_day_index_type(value):
    with pytest.raises(ValueError, match='event_day_index'):
        resolve('price_limit_pct', '2010-06-03', SCOPES[0], 'XSHG',
                dict(context(SCOPES[0]), event_day_index=value))



@pytest.mark.parametrize('value', [0, -1])
def test_event_day_index_outside_range_retains_context_conflict(value):
    out = resolve('price_limit_pct', '2010-06-03', SCOPES[0], 'XSHG',
                  dict(context(SCOPES[0]), event_day_index=value))
    assert out['status'] == 'MISSING_CONTEXT' and out['context_conflicts']


@pytest.mark.parametrize('scope,market,date', [(SCOPES[0], 'XSHG', '2010-06-03'),
                                              (SCOPES[0], 'XSHE', '2010-06-03'),
                                              (SCOPES[1], 'XSHG', '2024-06-03'),
                                              (SCOPES[1], 'XSHE', '2026-07-06')])
def test_unlimited_prices(scope, market, date):
    assert mr.limit_price(10, scope, date, market) is None


def test_s_share_half_up_prices():
    assert mr.limit_price(4.10, SCOPES[2], '2010-06-03', 'XSHE') == (4.31, 3.90)
    assert mr.limit_price(10, SCOPES[2], '2010-06-03', 'XSHE') == (10.5, 9.5)


def row(scope, **cells):
    return dict(dict(date='2010-06-03', code='000001', market='XSHE', side='buy',
                     price='10.00', prev_close='10.00', scope=scope), **cells)


@pytest.mark.parametrize('scope', SCOPES)
def test_named_scope_declared_and_supplied(scope):
    cells = dict(date='2024-06-03', code='600001', market='XSHG') if scope == SCOPES[1] else {}
    r = row(scope, **cells)
    declared = check_rows([r], per_row=True)
    assert declared['stamp_kind'] == 'as_declared' and declared['stamp'].startswith('rules-checked-as-declared@')
    supplied = check_rows([dict(r, **context(scope))], per_row=True)
    assert supplied['stamp_kind'] == 'verified' and supplied['stamp'].startswith('rules-verified@')
    assert supplied['row_status'][0]['facts']['board'] == 'supplied'
    assert all(v == 'supplied' for k, v in supplied['row_status'][0]['facts'].items() if k != 'board')
    for key in set(context(scope)) - {'board'}:
        assert declared['row_status'][0]['facts'][key] == 'declared'


def test_scope_selection_changes_the_applicable_band_only_when_stated():
    relisted = row(SCOPES[1], date='2024-06-03', code='600001', market='XSHG', price='13.00')
    assert check_rows([relisted])['clean']
    assert check_rows([dict(relisted, scope='main_board')])['counts']['PRICE_OUTSIDE_BAND'] == 1
    s = row(SCOPES[2], price='10.70')
    assert check_rows([s])['counts']['PRICE_OUTSIDE_BAND'] == 1
    assert check_rows([dict(s, scope='main_board')])['clean']


@pytest.mark.parametrize('scope,facts', [(SCOPES[0], dict(listing_event='resumed_listing', event_day_index='1')),
                                        (SCOPES[1], dict(listing_event='relisting', event_day_index='1')),
                                        (SCOPES[2], dict(share_reform_completed='false'))])
@pytest.mark.parametrize('named', ['main_board', 'st_main', 'ipo_first5_main', 'stock', ''])
def test_self_contradictions_and_no_ordinary_derivation(scope, facts, named):
    r = row(named, **facts)
    out = check_rows([r], per_row=True)
    expected = 'SCOPE_CONTEXT_CONFLICT' if named else 'SCOPE_UNDETERMINED'
    assert out['counts'] == {expected: 1}
    assert scope in out['findings'][0]['detail']
    assert out['stamp'] is None


@pytest.mark.parametrize('scope', SCOPES)
def test_other_boards_unsupported(scope):
    r = row(scope, code='300001', **{k: v for k, v in context(scope).items() if k != 'board'})
    assert check_rows([r])['counts'] == {'SCOPE_CONTEXT_CONFLICT': 1}


@pytest.mark.parametrize('cells', [dict(event_day_index='0'), dict(event_day_index='1.5'),
                                  dict(listing_event='resumption'), dict(share_reform_completed='unknown')])
def test_bad_context_cells(cells):
    assert check_rows([row('main_board', **cells)])['counts'] == {'ROW_INVALID': 1}


def test_s_and_listing_event_are_distinct_facts():
    assert check_rows([row(SCOPES[0], listing_event='resumed_listing', event_day_index=1,
                           share_reform_completed=False)])['counts'] == {'SCOPE_CONTEXT_CONFLICT': 1}
    assert check_rows([row(SCOPES[2], listing_event='relisting', event_day_index=1)])['counts'] == {'SCOPE_CONTEXT_CONFLICT': 1}


def test_adapter_keeps_context_and_csv_output(tmp_path):
    r = row(SCOPES[0], listing_event='resumed_listing', event_day_index='1', share_reform_completed='true')
    rows, report = adapt.adapt_rows([r])
    for key in adapt.EVENT_CONTEXT_FIELDS:
        assert rows.to_records()[0][key] == r[key]
    assert check_rows(rows)['stamp_kind'] is None
    path = tmp_path / 'input.csv'; output = tmp_path / 'output.csv'
    with path.open('w') as f:
        w = csv.DictWriter(f, fieldnames=list(r)); w.writeheader(); w.writerow(r)
    assert adapt.main([str(path), '-o', str(output)]) == 0
    with output.open() as f:
        rows = list(csv.DictReader(f))
    assert check_rows(rows)['stamp_kind'] == 'as_inferred'
    assert all(rows[0][k] == r[k] for k in adapt.EVENT_CONTEXT_FIELDS)


def test_ordinary_derivation_with_no_event_cells_is_unchanged():
    out = check_rows([row('', st_status=False, listing_day_index=100)], per_row=True)
    assert out['stamp_kind'] == 'as_inferred' and out['row_status'][0]['scope'] == 'main_board'


def test_ordinary_logs_keep_their_full_stamp():
    """Logs with no event or reform cell are classified as before the three scopes existed: fully supplied, verified.
    (The stamp string itself follows the dataset digest, as with every data release.)"""
    logs = [[dict(date='2024-06-03', code='603001', side='buy', price='10.00', prev_close='10.00',
                  scope='main_board', market='XSHG', st='false', list_date='2001-01-01')],
            [dict(date='2024-06-03', code='603001', side='buy', price='15.00', prev_close='10.00',
                  scope='ipo_first5_main', market='XSHG', listing_day_index='3', issue_regime='registration')],
            [dict(date='2024-06-14', code='600001', side='sell', price='10.00', prev_close='10.00',
                  scope='main_board', market='XSHG', fee='5.1', turnover='10000', st='false', listing_day_index='100')]]
    for log in logs:
        out = check_rows(log, per_row=True)
        assert out['stamp_kind'] == 'as_inferred' and out['stamp'].startswith('rules-checked-as-inferred@') and out['findings'] == []
        assert not set(out['row_status'][0]['facts']) & set(adapt.EVENT_CONTEXT_FIELDS)


@pytest.mark.parametrize('left,right', [('false', '0'), ('false', 'true')])
def test_duplicate_context_headers_are_file_errors(left, right):
    r = row(SCOPES[2], share_reform_completed=left, **{' SHARE_REFORM_COMPLETED ': right})
    with pytest.raises(ValueError, match='more than once'):
        adapt.adapt_rows([r])


def test_adapter_event_mapping(tmp_path):
    r = row(SCOPES[0], event='resumed_listing', event_day='1')
    path = tmp_path / 'mapped.csv'; output = tmp_path / 'mapped_out.csv'
    with path.open('w') as f:
        w = csv.DictWriter(f, fieldnames=list(r)); w.writeheader(); w.writerow(r)
    assert adapt.main([str(path), '--map', 'listing_event=event', '--map', 'event_day_index=event_day', '-o', str(output)]) == 0
    with output.open() as f:
        rows = list(csv.DictReader(f))
    assert check_rows(rows)['stamp_kind'] == 'as_inferred'


@pytest.mark.parametrize('scope', SCOPES)
def test_checker_cli_reads_event_context(tmp_path, capsys, scope):
    from marina_rules.check import main
    cells = dict(date='2024-06-03', code='600001', market='XSHG') if scope == SCOPES[1] else {}
    r = row(scope, **cells, **context(scope))
    path = tmp_path / 'fills.csv'
    with path.open('w') as f:
        w = csv.DictWriter(f, fieldnames=list(r)); w.writeheader(); w.writerow(r)
    assert main([str(path)]) == 0
    assert json.loads(capsys.readouterr().out)['stamp_kind'] == 'verified'


# ---- review of 2026-12-01: the guard binds the API path too, and half-given event context decides nothing ----

class _BoolLike:                      # what a DataFrame cell is (numpy.bool_): truthy / falsy, but not a Python bool
    def __init__(self, v): self.v = v
    def __bool__(self): return self.v
_BoolLike.__name__ = 'bool_'


class _IntLike(int):                  # numpy.int64 and friends: an Integral that is not exactly int
    pass


ORDINARY = {'board': 'main_board', 'st_status': False, 'listing_day_index': 1000}


def _limit(scope, date, market, **extra):
    return resolve('price_limit_pct', date, scope, market, dict(ORDINARY, **extra))


@pytest.mark.parametrize('extra, key, says', [
    ({'share_reform_completed': False}, 'share_reform_completed', 's_unreformed_main'),
    ({'share_reform_completed': _BoolLike(False)}, 'share_reform_completed', 's_unreformed_main'),
    ({'listing_event': 'relisting', 'event_day_index': 1}, 'listing_event', 'relisted_day1_main'),
    ({'listing_event': 'resumed_listing', 'event_day_index': _IntLike(1)}, 'listing_event', 'resumed_listing_day1_main'),
    ({'share_reform_completed': 'false'}, 'share_reform_completed', 'true or false'),
    ({'listing_event': 'relisting', 'event_day_index': '1'}, 'event_day_index', 'integer'),
    ({'listing_event': 'relisting'}, 'listing_event', 'without event_day_index'),
    ({'event_day_index': 1}, 'event_day_index', 'without listing_event'),
])
def test_resolve_does_not_answer_an_ordinary_scope_against_the_callers_own_event_facts(extra, key, says):
    for scope in ('main_board', 'st_main'):
        ctx = dict(extra, st_status=(scope == 'st_main'))
        if 'share_reform_completed' in extra and type(extra['share_reform_completed']) is not bool:
            with pytest.raises(ValueError, match='bad_bool'):
                _limit(scope, '2010-03-01', 'XSHE', **ctx)
            continue
        if isinstance(extra.get('event_day_index'), str):
            with pytest.raises(ValueError, match='bad_integer'):
                _limit(scope, '2010-03-01', 'XSHE', **ctx)
            continue
        d = _limit(scope, '2010-03-01', 'XSHE', **ctx)
        assert d['status'] != 'DETERMINED' and d['result'] is None
        hit = [c for c in d['context_conflicts'] if c['key'] == key]
        assert len(hit) == 1 and says in hit[0]['scope_asserts'], d['context_conflicts']


def test_resolve_still_answers_where_the_facts_do_not_bear_on_the_rule_or_the_day():
    assert _limit('main_board', '2010-03-01', 'XSHE', share_reform_completed=True)['result']['value'] == 0.1
    assert _limit('main_board', '2024-06-04', 'XSHG', listing_event='relisting', event_day_index=2)['result']['value'] == 0.1
    # a fee or a tick does not depend on these facts: one context dict serves every rule asked of a security
    ctx = dict(ORDINARY, share_reform_completed=False, listing_event='relisting', event_day_index=1)
    assert resolve('stamp_duty_sell', '2010-03-01', 'stock', 'XSHE', ctx)['status'] == 'DETERMINED'
    assert resolve('tick_size', '2010-03-01', 'main_board', 'XSHE', ctx)['status'] == 'DETERMINED'


def test_resolve_takes_dataframe_scalars_for_the_scopes_that_assert_the_facts():
    d = resolve('price_limit_pct', '2024-06-03', 'relisted_day1_main', 'XSHG',
                {'board': 'main_board', 'listing_event': 'relisting', 'event_day_index': _IntLike(1)})
    assert d['status'] == 'DETERMINED' and d['result']['value'] == 'unlimited' and d['context_conflicts'] == []
    with pytest.raises(ValueError, match='bad_bool'):
        resolve('price_limit_pct', '2010-03-01', 's_unreformed_main', 'XSHE',
                {'board': 'main_board', 'share_reform_completed': _BoolLike(False)})
    d = resolve('price_limit_pct', '2010-03-01', 's_unreformed_main', 'XSHE',
                {'board': 'main_board', 'share_reform_completed': False})
    assert d['status'] == 'DETERMINED' and d['result']['value'] == 0.05
    with pytest.raises(ValueError, match='bad_integer'):
        resolve('price_limit_pct', '2024-06-03', 'relisted_day1_main', 'XSHG',
                {'board': 'main_board', 'listing_event': 'relisting', 'event_day_index': True})
    # the two facts together: no scope covers both, and neither scope answers
    for scope in ('s_unreformed_main', 'relisted_day1_main'):
        d = resolve('price_limit_pct', '2010-03-01', scope, 'XSHE', {'board': 'main_board', 'share_reform_completed': False,
                                                                       'listing_event': 'relisting', 'event_day_index': 1})
        assert d['status'] != 'DETERMINED' and d['context_conflicts']


@pytest.mark.parametrize('cells, lacks', [({'listing_event': 'relisting'}, 'event_day_index'),
                                          ({'event_day_index': '1'}, 'listing_event'),
                                          ({'event_day_index': '3'}, 'listing_event')])
@pytest.mark.parametrize('scope', ['main_board', '', 'relisted_day1_main'])
def test_half_given_event_cells_make_the_row_invalid_under_any_scope(cells, lacks, scope):
    r = row(scope, **cells)
    r.update(st='false', listing_day_index='1000')
    out = check_rows([r])
    assert out['stamp'] is None and [f['check'] for f in out['findings']] == ['ROW_INVALID']
    assert f'without {lacks}' in json.dumps(out['findings'][0], ensure_ascii=False)


def test_a_row_stating_both_facts_is_not_derived_and_says_why():
    r = row('', listing_event='relisting', event_day_index='1', share_reform_completed='false')
    r.update(st='false', listing_day_index='1000')
    out = check_rows([r])
    assert [f['check'] for f in out['findings']] == ['SCOPE_UNDETERMINED']
    assert 'no scope covers the two' in json.dumps(out['findings'][0], ensure_ascii=False)


def test_an_unreformed_share_under_st_is_refused_not_guessed():
    """S*ST: st_main does not assert the reform fact, so a row carrying the cell is a conflict. Documented: name
    s_unreformed_main where it has a record, or leave the cell out to have the ST band checked."""
    r = row('st_main', share_reform_completed='false'); r.update(st='true')
    assert [f['check'] for f in check_rows([r])['findings']] == ['SCOPE_CONTEXT_CONFLICT']
    r = row('st_main'); r.update(st='true')
    assert 'SCOPE_CONTEXT_CONFLICT' not in [f['check'] for f in check_rows([r])['findings']]


def test_list_date_reset_to_the_relisting_day_does_not_turn_the_row_into_an_ipo_day():
    """Vendors often give a relisted stock its relisting date as list_date. Under the named scope that is no conflict
    and the row is not re-scoped; the calendar check on listing_day_index still applies."""
    r = row('relisted_day1_main', listing_event='relisting', event_day_index='1', date='2024-06-03', code='600001',
            market='XSHG', price='13.00')
    r['list_date'] = r['date']
    out = check_rows([r], per_row=True)
    assert out['stamp_kind'] == 'as_inferred' and out['findings'] == []
    assert out['row_status'][0]['facts'] == {'board': 'code', 'listing_event': 'supplied', 'event_day_index': 'supplied'}
    r['listing_day_index'] = '1'
    assert check_rows([r])['stamp_kind'] == 'as_inferred'


@pytest.mark.parametrize('cell, expected, finding', [(False, 'false', None), ('False', 'false', None),
    ('0', 'false', None), ('否', '否', 'ROW_INVALID'), ('N/A', 'N/A', 'ROW_INVALID'),
    ('1.00', '1.00', 'ROW_INVALID')])
def test_adapter_never_drops_an_event_cell_it_cannot_read(cell, expected, finding):
    r = row('s_unreformed_main'); r['share_reform_completed'] = cell
    rows, report = adapt.adapt_rows([r])
    assert rows.to_records()[0]['share_reform_completed'] == expected
    out = check_rows(rows)
    assert [f['check'] for f in out['findings']] == ([] if finding is None else [finding])
    assert out['stamp'] is None
    if str(cell) != expected:
        assert report['conversions']['boolean_alias'] == 1


def test_exclusions_are_mutual():
    reg = mr.scopes()
    for s in SCOPES:
        for other in reg[s]['excludes']:
            assert s in reg[other]['excludes'], (s, other)
