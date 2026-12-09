"""P3 maintainer rulings: dates, unordered storage candidates and structured refusals."""
import copy
from dataclasses import fields, replace
import json
from pathlib import Path

import pytest
import marina_rules_core as mr
from marina_rules_core import registry, markets, read, contract, _precompiled
from test_market_semantics import entries


@pytest.fixture(scope='module')
def payload():
    return registry._from_yaml(mr.DATA_DIR)


@pytest.mark.parametrize('change,match', [
    ({'opened': None}, 'together'),
    ({'opened_record': None}, 'together'),
    ({'opened_record': 'absent'}, 'unknown record'),
    ({'opened_record': 'cn.fee.stamp_duty_sell.2021-11-15'}, 'exactly'),
    ({'opened': '2021-11-16'}, 'effective_from'),
])
def test_invalid_opening_refuses_registry(payload, change, match):
    data = copy.deepcopy(payload)
    for key, value in change.items():
        if value is None: del data['markets']['BJSE'][key]
        else: data['markets']['BJSE'][key] = value
    with pytest.raises(ValueError, match=match):
        registry._validate_references(data, mr.DATA_DIR, mr.records())


@pytest.mark.parametrize('market', ['BJSE', 'BJSE+XSHE'])
def test_record_before_exchange_opening_refuses(payload, market):
    rec = next(r for r in mr.records() if r.rule == 'stamp_duty_sell' and r.effective_from == '2021-11-15')
    earlier = replace(rec, id='test.before.open', market=market, effective_from='2021-11-12')
    with pytest.raises(ValueError, match='earlier than opened'):
        registry._validate_references(payload, mr.DATA_DIR, mr.records() + (earlier,))


def test_overlapping_candidates_refuse_on_load(payload):
    rec = next(r for r in mr.records() if r.id == 'cn.settle.bse.2021-11-15')
    overlap = replace(rec, id='test.overlap', scope='stock')
    with pytest.raises(ValueError, match='overlapping scopes.*min_holding_days/BJSE'):
        registry._index(payload, mr.records() + (overlap,))


def test_touching_candidate_boundaries_and_order(payload):
    reversed_data = copy.deepcopy(payload)
    reversed_data['scopes']['cn']['stock']['lookup_candidates']['BJSE'].reverse()
    assert registry._index(payload, mr.records())['storage_selectors'] == registry._index(reversed_data, mr.records())['storage_selectors']
    assert registry.lookup_scope('transfer_fee_each_side', 'stock', 'BJSE', '2022-04-28') == 'bse_stock'
    assert registry.lookup_scope('transfer_fee_each_side', 'stock', 'BJSE', '2022-04-29') == 'stock'


@pytest.mark.parametrize('rule', ['handling_fee_each_side', 'regulatory_fee_each_side', 'tick_size'])
def test_removed_three_declarations_preserve_record_selection(rule):
    rows = [r for r in mr.records() if r.rule == rule and r.scope in ('stock', 'bse_stock') and 'BJSE' in r.market.split('+')]
    import datetime as dt
    days = {'1990-01-01', '2030-01-01', '2021-11-15'}
    for r in rows:
        for boundary in (r.effective_from, r.effective_to):
            if boundary:
                days.update((dt.date.fromisoformat(boundary) + dt.timedelta(days=d)).isoformat() for d in (-1, 0, 1))
    for day in days:
        old = {r.id for r in rows if r.scope == 'bse_stock' and r.active_on(day)}
        if old:
            target = registry.lookup_scope(rule, 'stock', 'BJSE', day)
            new = {r.id for r in rows if r.scope == target and r.active_on(day)}
        else:
            error=markets.ExchangeNotOpen if day < registry.market('BJSE').opened else registry.RecordLookupGap
            with pytest.raises(error): registry.lookup_scope(rule, 'stock', 'BJSE', day)
            new = set()
        assert old == new, (rule, day)


@pytest.mark.parametrize('scope,market', [('stock', 'BJSE'), ('stock', 'BJSE+XSHE'), ('bse_stock', None)])
def test_opening_refusal_entrypoints(capsys, scope, market):
    out = entries(dict(rule='tick_size', trade_date='2021-11-12', scope=scope, market=market), capsys)
    assert out['status'] == 'OUT_OF_COVERAGE'
    assert out['reason_code'] == 'EXCHANGE_NOT_OPEN'
    assert 'BJSE' in out['reason'] and '2021-11-15' in out['reason']
    assert out['result'] is None


def test_scope_membership_precedes_opening(capsys):
    out = entries(dict(rule='tick_size', trade_date='2021-11-12', scope='main_board', market='BJSE'), capsys)
    assert out['reason_code'] == 'NOT_FOR_SCOPE'


@pytest.mark.parametrize('date,exchanges', [('2021-11-12', ('XSHE','XSHG')), ('2021-11-15', ('BJSE','XSHE','XSHG'))])
def test_unspecified_opening_boundary(capsys, date, exchanges):
    assert markets.exchanges_for('stock', read.market_selection(None), date) == exchanges
    out = entries(dict(rule='stamp_duty_sell', trade_date=date, scope='stock'), capsys)
    assert out['status'] == 'DETERMINED' and out['result']['value'] == .001


@pytest.mark.parametrize('rule', ['min_holding_days', 'session_schedule', 'transfer_fee_each_side'])
def test_general_candidates_find_beijing_records(capsys, rule):
    out = entries(dict(rule=rule, trade_date='2022-04-28', scope='stock', market='BJSE'), capsys)
    rec = mr.record_at(rule, '2022-04-28', 'bse_stock', 'BJSE')
    assert out['status'] == 'DETERMINED' and out['record_id'] == rec.id
    assert mr.rule_at(rule, '2022-04-28', 'stock', 'BJSE') == rec.value


def test_common_holding_and_differing_transfer(capsys):
    out = entries(dict(rule='min_holding_days', trade_date='2024-06-14', scope='stock'), capsys)
    assert out['status'] == 'DETERMINED' and out['record_id'] is None
    assert out['record_ids'] == ['cn.settle.a_share.1995-01-01', 'cn.settle.bse.2021-11-15']
    out = entries(dict(rule='transfer_fee_each_side', trade_date='2022-04-28', scope='stock'), capsys)
    assert out['status'] == 'MARKET_REQUIRED'
    assert {mic:v['value'] for mic,v in out['market_values'].items()} == {'BJSE':.000025,'XSHE':.00002,'XSHG':.00002}


@pytest.mark.parametrize('rule', ['commission_cap', 'commission_min_per_order_cny', 'regulatory_fee_each_side'])
@pytest.mark.parametrize('market,answered', [(None, ['XSHE','XSHG']), ('BJSE', [])])
def test_missing_machine_fields(capsys, rule, market, answered):
    out = entries(dict(rule=rule, trade_date='2024-06-14', scope='stock', market=market), capsys)
    assert out['status'] == 'OUT_OF_COVERAGE' and out['reason_code'] == 'MISSING_EXCHANGE'
    assert out['missing_markets'] == ['BJSE'] and out['answered_markets'] == answered
    assert out['result'] is None and 'market_values' not in out
    assert out['reason'].endswith(markets.Missing.action if market is None else 'check the rule coverage for this exchange and date')
    with pytest.raises(markets.Missing) as caught:
        markets.answer_for(rule, 'stock', '2024-06-14', read.market_selection(market))
    assert caught.value.missing_markets == ('BJSE',)
    assert caught.value.answered_markets == tuple(answered)
    assert caught.value.args[0].endswith(caught.value.action)


@pytest.mark.parametrize('market', [None, 'BJSE', 'BJSE+XSHE'])
def test_coverage_clips_exchange_opening_and_candidate_transition(market):
    out = mr.coverage(market, 'stock', ['transfer_fee_each_side'], '2021-11-12', '2022-05-01')
    assert out['status'] == ('complete' if market is None else 'partial') and out['start'] == '2021-11-12'
    assert 'cn.fee.transfer_fee_each_side.bjse.2021-11-15' in out['records']
    assert 'cn.fee.transfer_fee_each_side.2022-04-29' in out['records']
    assert out['gaps'] == ([] if market is None else [dict(rule='transfer_fee_each_side', market='BJSE',
        reason_code='EXCHANGE_NOT_OPEN', known_gap_ids=[], known=[], **{'from':'2021-11-12','to':'2021-11-15'})])


def test_coverage_before_and_on_opening():
    before = mr.coverage(None, 'stock', ['min_holding_days'], '2021-11-12', '2021-11-15')
    assert before['status'] == 'complete' and before['records'] == ['cn.settle.a_share.1995-01-01']
    after = mr.coverage(None, 'stock', ['min_holding_days'], '2021-11-15', '2021-11-16')
    assert after['status'] == 'complete' and 'cn.settle.bse.2021-11-15' in after['records']
    closed = mr.coverage('BJSE', 'stock', ['min_holding_days'], '2021-11-12', '2021-11-15')
    assert closed['status'] == 'partial' and closed['gaps'][0]['reason_code'] == 'EXCHANGE_NOT_OPEN'
    with pytest.raises(markets.ExchangeNotOpen):
        mr.coverage(None, 'bse_stock', ['min_holding_days'], '2021-11-12', '2021-11-15')


def test_record_ids_declared_without_changing_stored_serialization():
    assert 'record_ids' in {f.name for f in fields(mr.Record)}
    assert all(r.record_ids == () for r in mr.records())
    payload = json.loads(_precompiled.build(mr.DATA_DIR).split(b'\n', 1)[1])
    assert 'record_ids' not in payload['records']['fields']
    from test_market_equivalence import capture
    rec = mr.record_at('tick_size', '2024-06-14', 'stock', 'XSHG')
    assert 'record_ids' not in capture.normalized(rec)
    # Entire unchanged stored-record fingerprint is also pinned by registry_equivalence.


def test_schema_and_capabilities_reason_codes():
    schema = contract.contract_schema()
    root = Path(__file__).resolve().parents[1]
    assert json.loads((root/'docs/decision.schema.json').read_text()) == schema
    codes = ['NOT_FOR_SCOPE','EXCHANGE_NOT_OPEN','MISSING_EXCHANGE']
    assert schema['properties']['reason_code']['enum'] == codes
    assert contract.capabilities()['entrypoints']['market_reason_codes'] == codes
    for field in ('missing_markets','answered_markets'):
        assert schema['properties'][field]['uniqueItems']


def test_no_candidate_never_uses_a_record_outside_candidates(payload, monkeypatch):
    data = copy.deepcopy(payload)
    data['scopes']['cn']['stock']['lookup_candidates']['BJSE'] = ['bse_stock']
    original = next(r for r in mr.records() if r.rule == 'commission_cap' and r.scope == 'stock')
    rows = mr.records() + (replace(original, id='test.outside.candidates', market='BJSE', effective_from='2024-01-01'),)
    index = registry._index(data, rows)
    monkeypatch.setattr(registry, '_data', lambda: index)
    monkeypatch.setattr(mr, 'records', lambda: rows)
    out = contract.resolve('commission_cap', '2024-06-14', 'stock', 'BJSE')
    assert out['status'] == 'OUT_OF_COVERAGE' and out['reason_code'] == 'MISSING_EXCHANGE'
    assert out['scope'] == 'stock' and out['missing_markets'] == ['BJSE']
    assert out['answered_markets'] == [] and out['result'] is None


def test_market_without_opening_remains_in_range():
    assert registry.market('XSHE').opened is None
    assert markets.exchanges_for('stock', read.market_selection('XSHE'), '1990-01-01') == ('XSHE',)


def test_candidate_overlap_refused_by_record_loader(tmp_path):
    import shutil
    import yaml
    data = tmp_path/'data'
    shutil.copytree(mr.DATA_DIR, data)
    (data/'cn/overlap.yaml').write_text(yaml.safe_dump(dict(schema=1.3, market='BJSE', records=[dict(
        id='test.overlap', scope='stock', rule='min_holding_days', value=1,
        effective_from='2024-01-01', effective_to=None, verification='unverified')])) )
    with pytest.raises(ValueError, match='overlapping scopes'):
        mr._records_from_yaml(str(data))
    with pytest.raises(ValueError, match='overlapping scopes'):
        _precompiled.build(str(data))


def test_opening_refused_by_record_loader(tmp_path):
    import shutil
    import yaml
    data = tmp_path/'data'
    shutil.copytree(mr.DATA_DIR, data)
    path = data/'markets.yaml'
    doc = yaml.safe_load(path.read_text())
    del doc['markets']['BJSE']['opened_record']
    path.write_text(yaml.safe_dump(doc))
    with pytest.raises(ValueError, match='together'):
        mr._records_from_yaml(str(data))


def test_coverage_tracking_follows_storage_on_each_side_of_transition():
    before = mr.coverage('BJSE', 'stock', ['transfer_fee_each_side'], '2022-04-28', '2022-04-29', require_tracked=True)
    after = mr.coverage('BJSE', 'stock', ['transfer_fee_each_side'], '2022-04-29', '2022-04-30', require_tracked=True)
    assert before['status'] == 'complete'
    assert before['tracking']['tracked_through'] == mr._tracked_one('BJSE', 'bse_stock')
    assert before['beyond_tracking'] == []
    assert after['status'] == 'partial' and after['tracking']['tracked_through'] is None
    assert after['beyond_tracking'][0]['record_ids'] == ['cn.fee.transfer_fee_each_side.2022-04-29']
