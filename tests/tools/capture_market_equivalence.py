"""Capture market-decision inputs and complete base outcomes without importing the working core.

Run from repo with --capture. Child uses only ../base/src. Compact, deduplicated
JSON stores reversible templates of whole values (resolve omits citation only) and exact exception types.
"""
import base64
import zlib
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / 'tests/fixtures/market_equivalence_v3.json'

def normalized(value):
    import marina_rules_core as mr
    if isinstance(value, mr.Record):
        from dataclasses import asdict
        result = asdict(value)
        if not result.get('record_ids'):
            result.pop('record_ids', None)
        return result
    if isinstance(value, dict):
        return {k: v for k, v in value.items() if k != 'citation'}
    return value

def outcome(fn, args, kw=None):
    try:
        value = normalized(fn(*args, **(kw or {})))
        return ['ok', value]
    except Exception as exc:
        return ['error', type(exc).__name__, dict(message=str(exc.args[0]) if exc.args else str(exc),
            **{key:getattr(exc,key) for key in ('reason_code','missing_markets','answered_markets','values','openings')
               if hasattr(exc,key)})]

def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str).encode()).hexdigest()

def boundary_days(records):
    out = {'1990-01-01', '2030-01-01'}
    for rec in records:
        for day in (rec.effective_from, rec.effective_to):
            if day:
                d = dt.date.fromisoformat(day)
                for offset in (-1, 0, 1):
                    v = (d + dt.timedelta(days=offset)).isoformat()
                    if '1990-01-01' <= v <= '2099-12-31':
                        out.add(v)
    return sorted(out)

def build_axes():
    import marina_rules_core as mr
    from marina_rules_core import registry
    from itertools import combinations
    records = mr.records()
    pairs = set()
    for rec in records:
        pairs.update('+'.join(c) for c in combinations(sorted(rec.market.split('+')), 2))
    for path in (ROOT / 'conformance/vectors').glob('*.json'):
        for v in json.loads(path.read_text()):
            pairs.update('+'.join(c) for c in combinations(sorted((v['query'].get('market') or '').split('+')), 2))
    market_axes = {}
    for s in registry.scope_names():
        prefix = registry.scope(s).registry
        singles = sorted(m for m in registry._data()['markets'] if registry.market(m).registry == prefix)
        joint = sorted(p for p in pairs if all(m in registry._data()['markets'] and registry.market(m).registry == prefix for m in p.split('+')))
        market_axes[s] = [None] + singles + joint
    days = {r: boundary_days([x for x in records if x.rule == r]) for r in registry.rule_names()}
    boards = sorted(s for s in registry.scope_names() if any(r.scope == s and r.rule == 'price_limit_pct' for r in records))
    price_days = boundary_days([r for r in records if r.rule in ('price_limit_pct', 'tick_size', 'limit_price_rounding', 'limit_price_min_tick')])
    fee_days = boundary_days([r for r in records if r.rule in ('stamp_duty_buy', 'stamp_duty_sell', 'transfer_fee_each_side', 'transfer_fee_par_value')])
    return dict(markets=market_axes, days=days, boards=boards, price_days=price_days,
                closes=[0.01,0.02,0.03,0.04,0.05,0.09,0.10,0.11,0.49,0.50,0.99,1,1.001,1.005,1.01,9.99,10,10.01,100,1000,5000],
                fee_days=fee_days, amounts=[0.01,1,99.99,100,10000,1000000])

def cases(axes):
    for scope, markets in axes['markets'].items():
        for rule, days in axes['days'].items():
            for market in markets:
                for day in days:
                    yield 'resolve', [rule, day, scope, market]
                    yield 'record_at', [rule, day, scope, market]
                    yield 'tick_size', [scope, day, market]
    for scope in axes['boards']:
        for market in axes['markets'][scope]:
            for day in axes['price_days']:
                for close in axes['closes']:
                    yield 'limit_price', [close, scope, day, market]
    for market in axes['markets']['stock']:
        for day in axes['fee_days']:
            for amount in axes['amounts']:
                for side in ('buy','sell'):
                    for fn in ('statutory_fee_components','statutory_fee_floor'):
                        yield fn, [amount,side,day,market]

def template(result, args):
    # Reversible placeholders, including dates embedded in diagnostics. No field
    # is omitted: expansion recovers the complete normalized base outcome.
    value=json.dumps(result, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str)
    for i,arg in enumerate(args):
        if isinstance(arg,str) and arg:
            value=value.replace(arg,'\u00a7'+str(i)+'\u00a7')
    return value

def expand(value, args):
    for i in reversed(range(len(args))):
        if isinstance(args[i],str) and args[i]:
            value=value.replace('\u00a7'+str(i)+'\u00a7',args[i])
    return json.loads(value)

def unpack(fixture):
    return json.loads(zlib.decompress(base64.b64decode(fixture['payload'])))

def capture():
    import marina_rules_core as mr
    from marina_rules_core.contract import resolve
    axes=build_axes()
    funcs={name:getattr(mr,name) for name in ('record_at','tick_size','limit_price','statutory_fee_components','statutory_fee_floor')}
    funcs['resolve']=resolve
    pool=[]; intern={}; runs=[]; count=0
    ticks={}
    for fn,args in cases(axes):
        key=tuple(args)
        if fn=='tick_size' and key in ticks:
            result=ticks[key]
        else:
            result=outcome(funcs[fn],args)
            if fn=='tick_size': ticks[key]=result
        value=template(result,args)
        if value not in intern:
            intern[value]=len(pool);pool.append(value)
        index=intern[value]
        if runs and runs[-1][0]==index: runs[-1][1]+=1
        else: runs.append([index,1])
        count+=1
        if count%100000==0: print(count,flush=True)
    payload=base64.b64encode(zlib.compress(json.dumps([pool,runs],separators=(',',':')).encode(),9)).decode()
    FIXTURE.write_text(json.dumps(dict(source='base',digest=mr.dataset_digest(),axes=axes,count=count,payload=payload),separators=(',',':'))+'\n')
    print('captured',count,'templates',len(pool),'bytes',FIXTURE.stat().st_size,flush=True)

if __name__=='__main__':
    if '--child' in sys.argv: capture()
    else:
        env=dict(os.environ,PYTHONPATH=str(ROOT.parent/'base/src'),PYTHONDONTWRITEBYTECODE='1')
        subprocess.run([sys.executable,'-B',str(Path(__file__).resolve()),'--child'],cwd=ROOT,env=env,check=True)
