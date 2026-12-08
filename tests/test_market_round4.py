"""Second-review closure: public refusals and explicitly declared tracking."""
import copy
from dataclasses import asdict
import json
from pathlib import Path
import shutil

import pytest
import yaml
import marina_rules_core as mr
from marina_rules_core import markets, registry, read, contract, _precompiled


@pytest.mark.parametrize('entry',['lookup','tick'])
@pytest.mark.parametrize('market',['BJSE','BJSE+XSHE'])
def test_dated_descriptor_has_opening_refusal(entry,market):
    call=(lambda: mr.lookup_scope('tick_size','stock',market,date='2021-11-12')) if entry=='lookup' else (
        lambda: mr.tick_family('stock',market,date='2021-11-12'))
    with pytest.raises(markets.ExchangeNotOpen) as caught: call()
    assert markets.exception_fields(caught.value)==dict(reason_code='EXCHANGE_NOT_OPEN',
        missing_markets=(),answered_markets=(),openings={'BJSE':'2021-11-15'})
    assert mr.lookup_scope('tick_size','stock','BJSE',date='2021-11-15')=='bse_stock'


def test_floor_refusal_sentence_is_shared_by_checker():
    from marina_rules_core.check import check_rows
    with pytest.raises(KeyError) as caught: mr.limit_price(.05,'main_board','2000-01-04','XSHG')
    text=caught.value.args[0]
    assert 'depends on whether the band was floored at one tick on that date' in text
    assert 'limit_price_min_tick' in text and 'before its first record' in text
    row=dict(date='2000-01-04',code='600001',side='buy',price=.05,prev_close=.05,
             scope='main_board',market='XSHG',st=False,list_date='1997-01-01')
    out=check_rows([row])
    assert out['stamp'] is None
    assert any(f['check']=='RULE_MISSING' and text in str(f) for f in out['findings'])


@pytest.mark.parametrize('call',[
    lambda:mr.statutory_fee_components(100000,'sell','2004-01-05','XSHE'),
    lambda:mr.limit_price(.05,'main_board','2000-01-04','XSHG+XSHE'),
    lambda:registry.price_scope('limit_price_min_tick','main_board','XSHG','2000-01-04'),
    lambda:registry.lookup_scope('commission_cap','stock','BJSE','2024-06-14'),
    lambda:registry.lookup_scope('regulatory_fee_each_side','stock','BJSE'),
])
def test_refusals_use_public_rule_scope_exchange_names(call):
    with pytest.raises((KeyError,registry.RegistryGap)) as caught: call()
    text=str(caught.value)
    for internal in ('calculation/','declared lookup','candidate','storage scope'):
        assert internal not in text
    assert any(scope in text for scope in ('main_board','stock'))


def test_tracking_all_scope_exchange_pairs_preserves_declared_results():
    """Compare the prior tracking policy over every declared scope/exchange/rule.

    Missing candidate intervals are explicit None; no other RegistryGap is
    expected on the valid dataset. Boundary dates cover both candidate scopes.
    """
    dates=('2000-01-04','2021-11-12','2021-11-15','2022-04-28','2022-04-29','2030-01-01')
    for scope in registry.scope_names():
        for mic in registry._data()['markets']:
            for day in dates:
                sel=read.market_selection(mic)
                try: members=markets.exchanges_for(scope,sel,day)
                except (markets.NotForScope,markets.ExchangeNotOpen): members=()
                for rule in (None,)+tuple(registry.rule_names()):
                    previous=[]
                    for member in members:
                        if rule is None: target=scope
                        else:
                            try: target=registry.lookup_scope(rule,scope,member,day)
                            except registry.RecordLookupGap: target=None
                        previous.append(mr._tracked_one(member,target) if target is not None else None)
                    assert markets.tracking_dates(rule,scope,day,sel)==tuple(previous),(rule,scope,mic,day)


def test_unexpected_registry_gaps_propagate(monkeypatch):
    def broken(*args,**kwargs): raise registry.RegistryGap('broken declaration')
    monkeypatch.setattr(registry,'lookup_scope',broken)
    with pytest.raises(registry.RegistryGap,match='broken declaration'):
        markets.tracking_dates('tick_size','main_board','2024-06-14',read.market_selection('XSHG'))
    with pytest.raises(registry.RegistryGap,match='unknown rule'):
        registry.tracking_scope('unknown_rule','stock','BJSE','2024-06-14')


def test_require_tracked_requires_selected_exchange():
    rec=mr.record_at('tick_size','2024-06-14','stock','XSHG')
    with pytest.raises(ValueError,match='exchange selected'):
        mr._require_tracked(rec,'2024-06-14',None,'stock')
    assert mr._require_tracked(rec,'2024-06-14','XSHG','stock')==rec


def test_unknown_rule_keeps_the_decision_refusal_boundary():
    out=contract.resolve('missing_rule','2024-06-14','stock','XSHG')
    assert out['status']=='OUT_OF_COVERAGE' and out['result'] is None
    assert out['tracking']==dict(tracked_through=None,beyond=None)
    assert 'unknown rule' in out['reason']


@pytest.mark.parametrize('declaration',['without_self','second_exchange'])
def test_candidate_lists_load_and_select_identically_on_three_paths(tmp_path,monkeypatch,declaration):
    data=tmp_path/'data';shutil.copytree(mr.DATA_DIR,data)
    path=data/'cn/scopes.yaml';doc=yaml.safe_load(path.read_text())
    candidates=doc['scopes']['stock']['lookup_candidates']
    if declaration=='without_self': candidates['BJSE']=['bse_stock']
    else: candidates['XSHG']=['self','main_board']
    path.write_text(yaml.safe_dump(doc,sort_keys=False))
    rows=mr._records_from_yaml(str(data))
    payload=registry._from_yaml(str(data))
    loaded=registry._load.__wrapped__(str(data))
    compiled=_precompiled.build(str(data));(data/_precompiled.FILE).write_bytes(compiled)
    decoded=_precompiled.load(str(data/_precompiled.FILE),str(data))
    assert tuple(asdict(r) for r in decoded['records'])==tuple(asdict(r) for r in rows)
    indexes=(registry._index(payload,rows),loaded,registry._index(decoded['registry'],decoded['records']))
    selected=[]
    for index in indexes:
        monkeypatch.setattr(registry,'_data',lambda:index)
        results=[]
        for mic,targets in candidates.items():
            scopes={ 'stock' if t=='self' else t for t in targets }
            for rule in registry.rule_names():
                for day in ('2021-11-15','2022-04-28','2022-04-29','2024-06-14'):
                    active={r.scope for r in rows if r.rule==rule and r.scope in scopes
                            and mic in r.market.split('+') and r.active_on(day)}
                    assert len(active)<=1
                    if active:
                        answer=registry.lookup_scope(rule,'stock',mic,day)
                        assert {answer}==active
                        results.append((rule,mic,day,answer))
                    else:
                        with pytest.raises(registry.RecordLookupGap): registry.lookup_scope(rule,'stock',mic,day)
                        results.append((rule,mic,day,None))
        selected.append(results)
    assert selected[0]==selected[1]==selected[2]


def test_calculation_refusal_does_not_say_every_rule_is_missing():
    # only price_limit_pct has no record in 1990; the tick and rounding rules do
    with pytest.raises(KeyError) as caught:
        mr.limit_price(10, 'main_board', '1990-01-02')
    text = caught.value.args[0]
    assert text.startswith('the limit price for main_board on 1990-01-02 cannot be computed: at least one of the rules')
    assert not text.startswith('no record of')
    assert 'XSHE: no record of price_limit_pct for main_board' in text
    with pytest.raises(KeyError) as caught:
        mr.statutory_fee_components(100000, 'sell', '2004-01-05', 'XSHE')
    assert caught.value.args[0].startswith('the statutory fees for stock on 2004-01-05 cannot be computed')


def test_beyond_tracking_names_the_exchange_asked_about():
    # the stamp-duty record covers three exchanges; only the one asked about is untracked
    with pytest.raises(mr.BeyondTracking) as caught:
        mr.rule_at('stamp_duty_sell', '2024-06-14', 'stock', 'BJSE', require_tracked=True)
    assert caught.value.market == 'BJSE'
    assert 'market BJSE is not tracked' in caught.value.args[0] and 'XSHG' not in caught.value.args[0]
    assert mr.rule_at('stamp_duty_sell', '2024-06-14', 'stock', 'XSHG', require_tracked=True) == 0.0005
