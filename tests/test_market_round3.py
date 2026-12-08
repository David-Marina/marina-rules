"""Independent review rulings: deciding records, range gaps and provenance."""
import copy
from dataclasses import replace
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import shutil

import pytest
import yaml
import marina_rules_core as mr
from marina_rules_core import markets, registry, read, contract, _precompiled, mcp_server, cli

HERE = Path(__file__).parent


def half_up(value, grid):
    places = Decimal(str(grid))
    return float(Decimal(str(value)).quantize(places, rounding=ROUND_HALF_UP))


def alternatives(close, off, tick):
    hi, lo = off
    on = (half_up(Decimal(str(close))+Decimal(str(tick)),tick) if hi-close < tick-1e-12 else hi,
          half_up(Decimal(str(close))-Decimal(str(tick)),tick) if close-lo < tick-1e-12 else lo)
    return tuple(off), on


def test_review_single_exchange_grid():
    cases = json.loads((HERE/'fixtures/market_minimum_review.json').read_text())
    counts = {'limit_price':{'restored':0,'refused':0}, 'min_tick_band':{'restored':0,'refused':0}}
    for item in cases:
        fn,args = item['case']
        assert args[-1] and '+' not in args[-1]
        if fn == 'min_tick_band':
            # A descriptor has no previous close: true vs false always differs.
            with pytest.raises(KeyError) as caught: mr.min_tick_band(*args)
            counts[fn]['refused'] += 1
        else:
            old = json.loads(item['base'][1][1])
            off,on = alternatives(args[0],old,.01)
            if off == on:
                assert mr.limit_price(*args) == off
                # Every dictionary form present in the dataset also leaves these
                # restored prices unchanged (conditional absolute-band alternative).
                for r in mr.records():
                    if r.rule=='limit_price_min_tick' and isinstance(r.value,dict):
                        mt=r.value; close=args[0]
                        applies=(close < mt['prev_close_lt']-1e-12 if 'prev_close_lt' in mt
                                 else close <= mt['prev_close_lte']+1e-12)
                        conditional=(half_up(close+mt['band'],.01),half_up(close-mt['band'],.01)) if applies else off
                        assert conditional==off, (args,mt,off,conditional)
                counts[fn]['restored'] += 1
                continue
            with pytest.raises(KeyError) as caught: mr.limit_price(*args)
            counts[fn]['refused'] += 1
        assert caught.value.reason_code == 'MISSING_EXCHANGE'
        assert caught.value.missing_markets == (args[-1],)
        assert 'limit_price_min_tick' in str(caught.value)
    assert counts == {'limit_price':{'restored':180,'refused':72},'min_tick_band':{'restored':0,'refused':222}}


def test_g0005_and_checker_restored():
    assert mr.limit_price(10,'main_board','2000-06-01','XSHG') == (11,9)
    from marina_rules_core.check import check_rows
    row=dict(date='2000-06-01',code='600001',side='buy',price='10',prev_close='10',scope='main_board',market='XSHG',st='false',list_date='1997-01-01')
    out=check_rows([row])
    assert not any(f['check']=='RULE_MISSING' and 'limit_price_min_tick' in str(f) for f in out['findings'])


@pytest.mark.parametrize('mic',['XSHG','XSHE'])
@pytest.mark.parametrize('close',[.01,.02,.03,.04,.05,.1,.11,.49,1,10,100])
def test_floor_on_off_missing_record(mic,close):
    # Independent arithmetic: the 10% band is rounded before either alternative.
    off=(half_up(Decimal(str(close))*Decimal('1.1'),.01),half_up(Decimal(str(close))*Decimal('.9'),.01))
    off,on=alternatives(close,off,.01)
    if off==on:
        assert mr.limit_price(close,'main_board','2000-06-01',mic)==off
    else:
        with pytest.raises(KeyError,match='limit_price_min_tick'): mr.limit_price(close,'main_board','2000-06-01',mic)


@pytest.mark.parametrize('rule_value',[True,False,{'prev_close_lt':.05,'band':.01},{'prev_close_lte':.05,'band':.01}])
@pytest.mark.parametrize('close',[.03,.05,.06,1,10])
def test_recorded_boolean_and_dict_forms_apply(monkeypatch,rule_value,close):
    monkeypatch.setattr(mr,'_min_tick_value',lambda *a,**kw:rule_value)
    off=(half_up(Decimal(str(close))*Decimal('1.1'),.01),half_up(Decimal(str(close))*Decimal('.9'),.01))
    if isinstance(rule_value,dict):
        applies=close<.05 if 'prev_close_lt' in rule_value else close<=.05
        expected=(half_up(close+.01,.01),half_up(close-.01,.01)) if applies else off
    else:
        expected=alternatives(close,off,.01)[1 if rule_value else 0]
    assert mr.limit_price(close,'main_board','2000-06-01','XSHG')==expected


@pytest.mark.parametrize('mic',[None,'BJSE','BJSE+XSHE'])
@pytest.mark.parametrize('end',['2021-11-15','2021-11-16'])
def test_opening_range_gaps(mic,end):
    out=mr.coverage(mic,'stock',['stamp_duty_sell'],'2021-11-01',end)
    if mic is None:
        assert out['status']=='complete' and out['gaps']==[]
    else:
        assert out['status']=='partial'
        assert out['gaps']==[dict(rule='stamp_duty_sell',market='BJSE',reason_code='EXCHANGE_NOT_OPEN',
                                 known_gap_ids=[],known=[],**{'from':'2021-11-01','to':'2021-11-15'})]


@pytest.mark.parametrize('defect',['contradiction','missing_exchange','duplicates'])
@pytest.mark.parametrize('loader',['records','registry','precompile'])
def test_identical_registry_validation(tmp_path,defect,loader):
    data=tmp_path/'data';shutil.copytree(mr.DATA_DIR,data)
    path=data/'cn/scopes.yaml';doc=yaml.safe_load(path.read_text());stock=doc['scopes']['stock']
    if defect=='contradiction':
        stock['lookup']['tick_size']={'scope':'self','by_market':{'BJSE':'bse_stock'},'by_registry':{}}
        message='contradictory'
    elif defect=='missing_exchange':
        stock['lookup_candidates']['BJSE']=['etf'];message='target does not include'
    else:
        stock['lookup_candidates']['BJSE']=['self','stock'];message='duplicate'
    path.write_text(yaml.safe_dump(doc))
    with pytest.raises(ValueError,match=message):
        {'records':mr._records_from_yaml,'registry':registry._from_yaml,'precompile':_precompiled.build}[loader](str(data))


def test_common_record_has_only_common_metadata():
    answer=markets.answer_for('session_schedule','stock','2024-06-14',read.market_selection('XSHG+XSHE'))
    rec=answer.record
    assert rec.id is None and rec.scope=='stock'
    assert rec.notes=='' and rec.file is None and rec.recorded_at is None
    assert len(rec.sources)==len({json.dumps(s,sort_keys=True) for s in rec.sources})
    out=contract.resolve('min_holding_days','2024-06-14','stock')
    assert len(out['evidence_refs'])==len({json.dumps(s,sort_keys=True) for s in out['evidence_refs']})


def test_equal_calculations_merge_record_ids(monkeypatch):
    def one(amount,side,day,mic,strict):
        return [dict(rule='stamp_duty_sell',record_id='record.'+mic,rate=.001,amount=amount*.001,basis='turnover')]
    monkeypatch.setattr(mr,'_statutory_fee_components_one',one)
    result=mr.statutory_fee_components(100,'sell','2024-06-14')
    assert result==[dict(rule='stamp_duty_sell',record_id=None,record_ids=['record.BJSE','record.XSHE','record.XSHG'],rate=.001,amount=.1,basis='turnover')]


def test_undated_ambiguous_storage_refuses_and_dated_selects():
    with pytest.raises(registry.RecordLookupGap,match='supply a date'):
        mr.lookup_scope('transfer_fee_each_side','stock','BJSE')
    assert mr.lookup_scope('transfer_fee_each_side','stock','BJSE',date='2022-04-28')=='bse_stock'
    assert mr.lookup_scope('transfer_fee_each_side','stock','BJSE',date='2022-04-29')=='stock'
    with pytest.raises(registry.RecordLookupGap,match='supply a date'):
        mr.lookup_scope('regulatory_fee_each_side','stock','BJSE')


@pytest.mark.parametrize('kind',['limit','fees'])
def test_calculator_machine_refusals(kind,capsys):
    call=(lambda:mr.limit_price(.01,'main_board','2000-06-01','XSHG')) if kind=='limit' else (lambda:mr.statutory_fee_components(10,'sell','1990-01-01','XSHG'))
    with pytest.raises(KeyError) as caught: call()
    error=caught.value
    assert error.reason_code=='MISSING_EXCHANGE'
    assert error.missing_markets==('XSHG',) and error.answered_markets==()
    assert 'name one exchange' not in str(error)
    tool='limit_price' if kind=='limit' else 'statutory_fees'
    args=dict(prev_close=.01,scope='main_board',date='2000-06-01',market='XSHG') if kind=='limit' else dict(turnover=10,side='sell',date='1990-01-01',market='XSHG')
    with pytest.raises(mcp_server.ToolFailure,match='reason_code.*MISSING_EXCHANGE'):
        mcp_server.run_tool(tool,args)
    if kind=='fees':
        cli.main(['fees','10','sell','1990-01-01','XSHG'])
        out=json.loads(capsys.readouterr().out)
        assert out['reason_code']=='MISSING_EXCHANGE' and out['missing_markets']==['XSHG']


def test_classifier_rejects_wrong_changed_answers():
    from test_market_equivalence import expected_change,expected_outcome,assert_expected
    case=('resolve',['transfer_fee_each_side','2021-11-15','stock',None])
    row,expected=expected_outcome(case)
    assert expected_change(case)==(row,expected['kind'])
    assert row=='4 differing values'
    correct=contract.resolve(*case[1])
    assert_expected(case,['ok',correct],expected)
    for patch in [dict(status='DETERMINED'),dict(market_values={'BJSE':{'value':.00002,'unit':'fraction'}})]:
        with pytest.raises(AssertionError): assert_expected(case,['ok',dict(correct,**patch)],expected)


@pytest.mark.parametrize('case',[
    ('resolve',['tick_size','2024-06-14','chinext','XSHG']),
    ('resolve',['tick_size','2021-11-12','stock','BJSE']),
    ('resolve',['commission_cap','2024-06-14','stock',None]),
    ('resolve',['min_holding_days','2024-06-14','stock',None]),
    ('resolve',['min_holding_days','2024-06-14','stock','BJSE']),
    ('resolve',['session_schedule','2024-06-14','us_stock',None]),
])
def test_classifier_asserts_each_row_payload(case):
    from test_market_equivalence import expected_change,expected_outcome,assert_expected
    row,expected=expected_outcome(case)
    assert expected_change(case)==(row,expected['kind'])
    out=contract.resolve(*case[1])
    assert_expected(case,['ok',out],expected)
    patches=[dict(status='CONFLICT')]
    for key in ('missing_markets','answered_markets','tracking'):
        if key in expected: patches.append({key:None})
    if expected['kind']=='DETERMINED':
        patches += [dict(record_id='wrong'),dict(record_ids=['wrong']),dict(result=dict(value='wrong',unit=None))]
    for patch in patches:
        with pytest.raises(AssertionError): assert_expected(case,['ok',dict(out,**patch)],expected)


def test_tick_descriptor_requires_date_when_storage_changes(monkeypatch):
    data=copy.deepcopy(registry._from_yaml(mr.DATA_DIR))
    original=next(r for r in mr.records() if r.id=='cn.tick.bse.2021-11-15')
    rows=tuple(replace(r,effective_to='2024-01-01') if r.id==original.id else r for r in mr.records())
    rows += (replace(original,id='test.tick.stock',scope='stock',effective_from='2024-01-01'),)
    index=registry._index(data,rows)
    monkeypatch.setattr(registry,'_data',lambda:index)
    with pytest.raises(registry.RecordLookupGap,match='supply a date'): mr.tick_family('stock','BJSE')
    assert mr.tick_family('stock','BJSE',date='2023-12-31')=='bse_stock'
    assert mr.tick_family('stock','BJSE',date='2024-01-01')=='stock'


def test_missing_floor_dense_non_grid_closes():
    for i in range(1,1001):
        close=i/1000
        off=(half_up(Decimal(str(close))*Decimal('1.1'),.01),half_up(Decimal(str(close))*Decimal('.9'),.01))
        off,on=alternatives(close,off,.01)
        if off==on:
            assert mr.limit_price(close,'main_board','2000-06-01','XSHG')==off
        else:
            with pytest.raises(KeyError,match='limit_price_min_tick'):
                mr.limit_price(close,'main_board','2000-06-01','XSHG')


def test_mcp_common_price_provenance(monkeypatch):
    original=mr.record_at('price_limit_pct','2024-06-14','main_board','XSHG')
    rows=tuple(r for r in mr.records() if r.id!=original.id)
    rows += tuple(replace(original,id='test.band.'+mic,market=mic) for mic in ('XSHG','XSHE'))
    monkeypatch.setattr(mr,'records',lambda:rows)
    out=mcp_server.limit_price(10,'main_board','2024-06-14','XSHG+XSHE')
    assert out['record_id'] is None and out['record_ids']==['test.band.XSHE','test.band.XSHG']
    assert (out['limit_up'],out['limit_down'])==(11,9)


def test_checker_candidate_gap_is_a_refusal_not_a_crash():
    with pytest.raises(KeyError) as caught:
        markets.checking_tick_scope('stock',read.market_selection('BJSE'),'2005-03-01')
    assert caught.value.reason_code=='EXCHANGE_NOT_OPEN'
    assert caught.value.openings=={'BJSE':'2021-11-15'}
    assert caught.value.missing_markets==()
    from marina_rules_core.check import check_rows
    row=dict(date='2005-03-01',code='430047',side='sell',price=10.5,prev_close=10,
             market='BJSE',scope='stock',fee=50,turnover=10000,st=False,listing_day_index=200)
    out=check_rows([row])
    assert out['stamp'] is None and out['findings']


def test_tracking_does_not_mix_open_records_across_exchanges(monkeypatch):
    original=mr.record_at('stamp_duty_sell','2024-06-14','stock','XSHG')
    rows=tuple(r for r in mr.records() if r.id!=original.id)
    rows += (replace(original,id='test.tracked.open',market='XSHG+XSHE'),
             replace(original,id='test.untracked.closed',market='BJSE',effective_to='2025-01-01'))
    monkeypatch.setattr(mr,'records',lambda:rows)
    monkeypatch.setattr(contract,'_by_id',lambda:{r.id:r for r in rows})
    out=contract.resolve('stamp_duty_sell','2024-06-14','stock')
    assert out['status']=='DETERMINED' and out['warnings']==[]
    assert out['tracking']==dict(tracked_through=None,beyond=None)
    assert contract.resolve('stamp_duty_sell','2024-06-14','stock',require_tracked=True)['status']=='DETERMINED'
