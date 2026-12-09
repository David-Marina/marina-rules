"""Selectors for published inventory figures; all totals derive from live data."""
import importlib.util
import json
from pathlib import Path
from functools import lru_cache
import marina_rules_core as mr

ROOT=Path(__file__).resolve().parents[1]
LEVELS=('verified','single-source','unverified')
FEES={'trans_fee_rate','trans_fee_per_lot','close_today_fee_rate','close_today_fee_per_lot'}

@lru_cache(None)
def metrics():
    rows=mr.records()
    groups={'all':rows,
        'equity':[r for r in rows if set(r.market.split('+')) & {'XSHG','XSHE','BJSE'}],
        'index':[r for r in rows if r.file in {'cn/index_futures_margin_fee.yaml','cn/index_futures_trading.yaml'}],
        'bond':[r for r in rows if r.scope in {'cffex_t','cffex_tf','cffex_ts','cffex_tl'}],
        'equity_fees':[r for r in rows if r.file=='cn/equity_fees.yaml'],
        'events':[r for r in rows if r.scope in {'resumed_listing_day1_main','relisted_day1_main','s_unreformed_main'}],
        'index_holding':[r for r in rows if r.rule=='min_holding_days' and r.scope in {'cffex_if','cffex_ih','cffex_ic','cffex_im'}],
        'cm':[r for r in rows if r.scope=='shfe_cm'],
        'shfe_fee1':[r for r in rows if r.scope in {'shfe_cu','shfe_al','shfe_zn','shfe_pb','shfe_ni','shfe_sn','shfe_ao','shfe_ad','shfe_au','shfe_ag'} and r.rule in FEES],
        'shfe_fee2':[r for r in rows if r.scope in {'shfe_rb','shfe_wr','shfe_hc','shfe_ss','shfe_fu','shfe_bu','shfe_ru','shfe_sp','shfe_br','shfe_op'} and r.rule in FEES],
        'fee_zero':[r for r in rows if r.scope in {'etf','reits','convertible'} and r.rule in {'stamp_duty_buy','stamp_duty_sell','transfer_fee_each_side'} and r.value==0],
        'handling_regulatory':[r for r in rows if r.rule in {'handling_fee_each_side','regulatory_fee_each_side'}],
    }
    markets=sorted({m for r in rows for m in r.market.split('+')})
    result={'exchanges':len(markets),'products.shfe_fee1':len({r.scope for r in groups['shfe_fee1']})}
    for mic in markets:
        groups[mic]=[r for r in rows if mic in r.market.split('+')]
        groups[mic+'_fees']=[r for r in groups[mic] if r.rule in FEES]
        scopes={r.scope for r in groups[mic]}
        result['products.'+mic]=len(scopes)
        result['products.'+mic+'.no_sessions']=len(scopes-{r.scope for r in groups[mic] if r.rule=='session_schedule'})
    # Joint US records counted once, not twice.
    groups['us']=[r for r in rows if set(r.market.split('+')) & {'XNAS','XNYS'}]
    for group,rs in groups.items():
        result['records.'+group]=len(rs)
        result['records.'+group+'.selector']=sum(r.contracts is not None for r in rs)
        for level in LEVELS:result['records.'+group+'.'+level]=sum(r.verification==level for r in rs)
    result['vectors']=sum(len(json.loads(p.read_text())) for p in (ROOT/'conformance/vectors').glob('*.json'))
    return result

@lru_cache(None)
def coverage(until):
    spec=importlib.util.spec_from_file_location('doc_coverage',ROOT/'scripts/coverage_report.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module.run(until=until)


def value(key):
    if key.startswith('coverage.'):
        _,field,until=key.split('.')
        return coverage(until)[field]
    if key in metrics():return metrics()[key]
    raise AssertionError('unknown document metric: '+key)
