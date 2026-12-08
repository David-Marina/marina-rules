"""P3 decision-table examples, including Python/CLI/MCP agreement."""
import dataclasses
import json
from pathlib import Path
import pytest
import marina_rules_core as mr
from marina_rules_core import contract, mcp_server, registry, read

FIXTURES = Path(__file__).parent / 'fixtures'


def entries(query, capsys):
    python = contract.resolve(**query)
    args = [query['rule'], query['trade_date'], query.get('scope','stock')]
    if query.get('market') is not None:
        args.append(query['market'])
    if 'as_of' in query: args += ['--as-of',query['as_of']]
    if query.get('require_tracked'): args += ['--require-tracked']
    if query.get('context'):
        args += ['--context', ','.join(k+'='+str(v).lower() for k,v in query['context'].items())]
    assert contract.main(args) == 0
    cli=json.loads(capsys.readouterr().out)
    mcp=mcp_server.run_tool('resolve',query)
    mcp.pop('citation',None)
    assert python == cli == mcp
    return python


@pytest.mark.parametrize('context',[None, {'board':'main_board'}])
def test_not_for_scope(capsys,context):
    d=entries(dict(rule='tick_size',trade_date='2024-06-14',scope='chinext',market='XSHG',context=context),capsys)
    assert d['status']=='OUT_OF_COVERAGE' and d['reason_code']=='NOT_FOR_SCOPE'
    assert d['alternatives']['markets']==['XSHE']
    with pytest.raises(KeyError): mr.tick_size('chinext','2024-06-14','XSHG')


def test_common_joint_record_is_preserved(capsys):
    d=entries(dict(rule='stamp_duty_sell',trade_date='2024-06-14',scope='stock',market='XSHG+XSHE'),capsys)
    assert d['status']=='DETERMINED' and d['record_id']
    assert not d.get('record_ids')


def test_common_separate_records(capsys):
    d=entries(dict(rule='session_schedule',trade_date='2024-06-14',scope='stock',market='XSHG+XSHE'),capsys)
    assert d['status']=='DETERMINED' and d['record_id'] is None
    assert d['record_ids']==sorted([mr.record_at('session_schedule','2024-06-14','stock',mic).id for mic in ('XSHG','XSHE')])


def test_missing_exchange_and_gap(capsys):
    context={'board':'main_board','listing_event':'relisting','event_day_index':1}
    for market in (None,'XSHG+XSHE'):
        d=entries(dict(rule='price_limit_pct',trade_date='2024-06-14',scope='relisted_day1_main',market=market,context=context),capsys)
        assert d['status']=='OUT_OF_COVERAGE' and 'G-0521' in d['known_gap_ids']
        assert 'XSHE' in d['reason'] and d['result'] is None


def test_differing_exchange_values(capsys):
    d=entries(dict(rule='tick_size',trade_date='2022-07-29',scope='convertible',market='XSHG+XSHE'),capsys)
    assert d['status']=='MARKET_REQUIRED'
    assert d['market_values']['XSHG']['value']==0.01
    assert d['market_values']['XSHE']['value']==0.001
    with pytest.raises(mr.MarketRequired): mr.tick_size('convertible','2022-07-29')


def test_same_exchange_conflict(capsys,monkeypatch):
    rec=mr.record_at('tick_size','2024-06-14','stock','XSHG')
    rows=mr.records()+(dataclasses.replace(rec,id='test.duplicate'),)
    monkeypatch.setattr(mr,'records',lambda:rows)
    d=entries(dict(rule='tick_size',trade_date='2024-06-14',scope='stock',market='XSHG'),capsys)
    assert d['status']=='CONFLICT'


@pytest.mark.parametrize('published,status',[('2090-01-01','NOT_YET_PUBLISHED'),(None,'UNKNOWN_PUBLICATION')])
def test_publication_is_checked_per_exchange(capsys,monkeypatch,published,status):
    rec=mr.record_at('tick_size','2024-06-14','convertible','XSHE')
    rows=tuple(dataclasses.replace(r,published_at=published) if r.id==rec.id else r for r in mr.records())
    monkeypatch.setattr(mr,'records',lambda:rows)
    d=entries(dict(rule='tick_size',trade_date='2024-06-14',scope='convertible',market='XSHG+XSHE',as_of='2024-06-14'),capsys)
    assert d['status']==status and d['record_id']==rec.id


@pytest.mark.parametrize('scope,rule', [('hk_stock','min_holding_days'),('us_stock','min_holding_days')])
def test_unspecified_uses_own_registry(capsys,scope,rule):
    d=entries(dict(rule=rule,trade_date='2024-06-14',scope=scope),capsys)
    assert d['status']=='DETERMINED'
    assert 'similar_scopes' not in d['alternatives']


def test_tracking_uses_record_scope(capsys):
    answers=[entries(dict(rule='handling_fee_each_side',trade_date='2024-06-14',scope=scope,market='BJSE',require_tracked=True),capsys)
             for scope in ('stock','bse_stock')]
    assert answers[0]['status']==answers[1]['status']=='DETERMINED'
    assert answers[0]['tracking']==answers[1]['tracking']


def test_limit_price_composes_before_comparing():
    assert mr.limit_price(0.04,'main_board','2020-01-02','XSHG')==(0.04,0.04)
    assert mr.limit_price(0.04,'main_board','2020-01-02','XSHE')==(0.05,0.03)
    for market in (None,'XSHG+XSHE'):
        with pytest.raises(mr.MarketRequired): mr.limit_price(0.04,'main_board','2020-01-02',market)
    assert mr.limit_price(10,'main_board','2020-01-02','XSHG+XSHE')==(11,9)


def test_fee_components_compare_rule_rate_and_basis():
    sh=mr.statutory_fee_components(10000,'sell','2010-01-04','XSHG')
    sz=mr.statutory_fee_components(10000,'sell','2010-01-04','XSHE')
    assert sh[-1]['basis']=='par_value' and sz[-1]['basis']=='turnover'
    with pytest.raises(mr.MarketRequired): mr.statutory_fee_components(10000,'sell','2010-01-04','XSHG+XSHE')
    with pytest.raises(mr.MarketRequired): mr.statutory_fee_components(10000,'sell','2010-01-04')


def test_base_audit_reproductions_are_kept():
    old=json.loads((FIXTURES/'market_reproductions.json').read_text())
    assert old['B-H1 XSHG+XSHE']==['ok',[0.04,0.04]]
    assert old['B-M2'][1]['status']=='DETERMINED'
    assert old['B-H2 price_limit_pct None'][1]['result']['value']=='unlimited'
    assert old['B-H2 transfer_fee_each_side None'][1]['status']=='DETERMINED'
    assert old['B-M3 stock'][1]['status']=='BEYOND_TRACKING'
    assert old['B-M4 hk_stock'][1]['status']=='OUT_OF_COVERAGE'


def test_documented_complete_status_list():
    root=Path(__file__).resolve().parents[1]
    text=(root/'docs/SCHEMA.md').read_text()
    block=text.split('<!-- decision-statuses -->')[1].split('<!-- /decision-statuses -->')[0]
    import re
    assert re.findall(r'`([A-Z_]+)`',block)==contract.STATUSES
    assert contract.contract_schema()['properties']['status']['enum']==contract.STATUSES
    assert contract.capabilities()['entrypoints']['statuses']==contract.STATUSES


def test_tracking_unspecified_ranges_over_scope_and_keeps_known_beyond(monkeypatch):
    monkeypatch.setattr(mr, '_tracked_one', lambda mic, scope: None if mic == 'BJSE' else '2024-01-01')
    assert mr.tracking_state(None, 'stock', '2025-01-01') == {'tracked_through':None, 'beyond':True}
    assert mr.tracking_state('XSHG+XSHE', 'stock', '2024-01-01') == {'tracked_through':'2024-01-01', 'beyond':False}


def test_mixed_tracking_warns_for_each_exchange(capsys,monkeypatch):
    monkeypatch.setattr(mr, '_tracked_one', lambda mic, scope: None if mic == 'XSHE' else '2024-01-01')
    out=entries(dict(rule='stamp_duty_sell',trade_date='2025-01-01',scope='stock',market='XSHG+XSHE'),capsys)
    assert out['tracking']=={'tracked_through':None,'beyond':True}
    assert out['warnings']==['CARRY_FORWARD_BEYOND_TRACKED','CARRY_FORWARD_UNTRACKED']


def test_equal_complete_pairs_do_not_require_equal_component_metadata(monkeypatch):
    original=mr.record_at('price_limit_pct','2010-06-03','main_board','XSHG')
    rows=tuple(r for r in mr.records() if r.id != original.id)
    rows += (dataclasses.replace(original,id='test.band.sh',market='XSHG',value=.10),
             dataclasses.replace(original,id='test.band.sz',market='XSHE',value=.11))
    monkeypatch.setattr(mr,'records',lambda:rows)
    assert mr.limit_price(.04,'main_board','2010-06-03','XSHG+XSHE') == (.04,.04)
    out=mcp_server.run_tool('limit_price',dict(prev_close=.04,scope='main_board',date='2010-06-03',market='XSHG+XSHE'))
    assert (out['limit_up'],out['limit_down']) == (.04,.04)
    assert out['price_limit_pct'] is None
    assert out['record_id'] is None and out['record_ids']==['test.band.sh','test.band.sz']
    assert {m:v['value'] for m,v in out['price_limit_pct_by_exchange'].items()}=={'XSHG':.10,'XSHE':.11}
