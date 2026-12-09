"""Full base capture; exceptions require a decision-table explanation.

Universal normalizations are the contract version and the two approved compatibility
registry edits' dataset digest; both new values are separately asserted.
No semantic field (including reason, alternatives or tracking) is discarded.
"""
from collections import Counter, defaultdict
from dataclasses import asdict
import time
import importlib.util
from functools import lru_cache
import json
import os
from pathlib import Path
import marina_rules_core as mr
from marina_rules_core import markets, read, registry
from marina_rules_core.contract import resolve

HERE=Path(__file__).parent
spec=importlib.util.spec_from_file_location('market_capture',HERE/'tools/capture_market_equivalence.py')
capture=importlib.util.module_from_spec(spec);spec.loader.exec_module(capture)
# The earlier registry capture preserves the pre-ruling storage descriptors.
# Use it only to distinguish newly added routing from already-declared routing.
_baseline_registry = json.loads((HERE/'fixtures/registry_equivalence.json').read_text())
_BASE_TARGETS = {(scope, rule, mic): target
    for _, scope, rule, outcomes, _ in _baseline_registry['grid']
    for mic, target in zip(_baseline_registry['markets'], outcomes)
    if mic in registry.scope(scope).spec.get('lookup_candidates', {})}
del _baseline_registry



def _tracking(dates, day):
    tt = min(dates) if dates and None not in dates else None
    return dict(tracked_through=tt, beyond=True if any(d and day > d for d in dates)
                else (None if tt is None else False))


def _record_groups(rule, scope, exchanges, day, stored=False):
    groups, dates = {}, []
    for mic in exchanges:
        if stored:
            target = scope
        else:
            choices = registry.scope(scope).spec.get('lookup_candidates', {})
            if mic in choices:
                targets = {scope if t == 'self' else t for t in choices[mic]}
                winners = {r.scope for target in targets for r in _record_index().get((rule,target),())
                           if mic in r.market.split('+') and r.active_on(day)}
                assert len(winners) <= 1
                target = next(iter(winners)) if winners else None
            else:
                target = registry.lookup_scope(rule, scope, mic, day)
        groups[mic] = [r for r in _record_index().get((rule,target),())
                       if mic in r.market.split('+') and r.active_on(day)]
        dates.append(_tracked_from_file(mic,target) if target is not None else None)
    return groups, _tracking(dates,day)


@lru_cache(maxsize=None)
def _tracking_file_entries():
    """data/*/tracking.yaml read by the test itself, not through the code under test."""
    import yaml
    out = []
    for path in sorted(Path(mr.DATA_DIR).glob('*/tracking.yaml')):
        for entry in yaml.safe_load(path.read_text(encoding='utf-8'))['tracking']:
            out.append((tuple(entry['market'].split('+')), tuple(entry['scopes']) if 'scopes' in entry else None,
                        entry['tracked_through']))
    return tuple(out)


def _tracked_from_file(mic, scope):
    hits = [day for mics, patterns, day in _tracking_file_entries() if mic in mics and (patterns is None or any(
        scope.startswith(p[:-1]) if p.endswith('*') else scope == p for p in patterns))]
    assert len(hits) <= 1, (mic, scope, hits)
    return hits[0] if hits else None

def _missing(exchanges, missing):
    return dict(kind='OUT_OF_COVERAGE', reason_code='MISSING_EXCHANGE',
                missing_markets=sorted(missing), answered_markets=sorted(set(exchanges)-set(missing)), error='KeyError')


def _calculated(fn, args, scope, exchanges):
    outputs, missing, deciding = {}, [], []
    for mic in exchanges:
        single = list(args); single[-1] = mic
        result = _SINGLE[(fn, tuple(single))]
        if result[0] == 'error':
            missing.append(mic)
            continue
        value = result[1]
        if fn == 'limit_price' and value is not None:
            close, _, day, _ = args
            try: registry.price_scope('limit_price_min_tick',scope,mic,day)
            except registry.RecordLookupGap:
                # Base's successful pair is the floor-off alternative. The
                # rounding grid is a record or the declared G-0005 substitute.
                basis, grid = registry.rounding_tick_basis(scope,mic,day)
                if basis == 'record':
                    rows = [r for r in _record_index().get(('tick_size',grid),())
                            if mic in r.market.split('+') and r.active_on(day)]
                    assert len(rows) == 1
                    grid = rows[0].value
                from decimal import Decimal, ROUND_HALF_UP
                quantum = Decimal(str(grid))
                hi = float((Decimal(str(close))+quantum).quantize(quantum,rounding=ROUND_HALF_UP)) if value[0]-close < grid-1e-12 else value[0]
                lo = float((Decimal(str(close))-quantum).quantize(quantum,rounding=ROUND_HALF_UP)) if close-value[1] < grid-1e-12 else value[1]
                if [hi,lo] != value:
                    missing.append(mic); deciding.append(mic); continue
        outputs[mic] = value
    if missing:
        row = ('missing minimum-band record where it decides' if deciding else
               'single-exchange refusal metadata' if len(exchanges)==1 else '3 missing exchange')
        return row, _missing(exchanges,missing)
    def key(value):
        if fn == 'statutory_fee_components':
            return [(i['rule'],i['rate'],i['basis']) for i in value]
        return value
    if any(key(value) != key(next(iter(outputs.values()))) for value in outputs.values()):
        # fee_floor compares the complete component calculation before summing.
        return '4 differing values', dict(kind='MARKET_REQUIRED',error='MarketRequired',values=outputs)
    value = next(iter(outputs.values()))
    if fn == 'statutory_fee_components':
        value = [dict(item) for item in value]
        for i,item in enumerate(value):
            ids = sorted({items[i]['record_id'] for items in outputs.values()})
            if len(ids)>1: item.update(record_id=None,record_ids=ids)
    return '2 agreeing records', dict(kind='DETERMINED',value=value)


def _derive_expected(case):
    """Return (table row, expected outcome), using only inputs, records and frozen base.

    The expected payload is an oracle, never a label inferred from new output.
    """
    fn,args=case
    if fn in ('resolve','record_at'):
        rule,day,scope,market=args
    elif fn=='tick_size':
        scope,day,market=args;rule='tick_size'
    elif fn=='limit_price':
        close,scope,day,market=args;rule='price_limit_pct'
    else:
        amount,side,day,market=args;scope='stock';rule={'buy':'stamp_duty_buy','sell':'stamp_duty_sell'}[side]
    allowed=registry.scope(scope).markets
    selected=tuple(market.split('+')) if market else allowed
    if set(selected)-set(allowed):
        return '1 NOT_FOR_SCOPE', dict(kind='OUT_OF_COVERAGE',reason_code='NOT_FOR_SCOPE',error='KeyError',tracking=_tracking((),day))
    closed={mic:registry.market(mic).opened for mic in selected if registry.market(mic).opened and day<registry.market(mic).opened}
    exchanges=sorted(mic for mic in selected if mic not in closed)
    if (market is not None and closed) or not exchanges:
        return 'exchange not open', dict(kind='OUT_OF_COVERAGE',reason_code='EXCHANGE_NOT_OPEN',error='ExchangeNotOpen',openings=closed,tracking=_tracking((),day))
    if fn in ('limit_price','statutory_fee_components','statutory_fee_floor'):
        if fn == 'statutory_fee_floor':
            row, expected = _calculated('statutory_fee_components',args,scope,exchanges)
            if expected['kind']=='DETERMINED':
                # Frozen base floor is compared in full after component agreement.
                expected['value'] = _SINGLE[(fn,tuple(list(args[:-1])+[exchanges[0]]))][1]
            return row,expected
        return _calculated(fn,args,scope,exchanges)
    groups, tracking = _record_groups(rule,scope,exchanges,day,stored=fn=='record_at')
    # Resolve has no supplied context in this fixture. Reconstruct its inventory
    # from declarations and records, including candidate scopes, independently.
    if fn=='resolve':
        required=registry.required_context(rule,scope,registry.scope(scope).registry)
        targets=registry.storage_scopes(rule,scope,market) if rule in mr._FAMILY_RULES else (scope,)
        inventory=[r for target in targets for r in _record_index().get((rule,target),())
                   if market is None or set(market.split('+'))<=set(r.market.split('+'))]
        if required and inventory:
            return 'tracking range / storage scope', dict(kind='MISSING_CONTEXT',tracking=tracking)
    absent=[mic for mic,rows in groups.items() if not rows]
    if absent:
        expected=_missing(exchanges,absent);expected['tracking']=tracking
        return ('single-exchange refusal metadata' if market is not None and '+' not in market else '3 missing exchange'),expected
    if any(any(r.contracts is not None for r in rows) for rows in groups.values()):
        return 'tracking range / storage scope', dict(kind='MISSING_CONTEXT',error='ContractRequired',tracking=tracking)
    assert all(len(rows)==1 for rows in groups.values()), groups
    records={mic:rows[0] for mic,rows in groups.items()}
    values={mic:dict(value=r.value,unit=r.unit) for mic,r in records.items()}
    if any(v != next(iter(values.values())) for v in values.values()):
        return '4 differing values',dict(kind='MARKET_REQUIRED',error='MarketRequired',values=values,tracking=tracking)
    recs={r.id:r for r in records.values()}
    ids=sorted(recs)
    first=recs[ids[0]]
    level=max((r.verification for r in recs.values()),key={'verified':0,'single-source':1,'unverified':2}.__getitem__)
    merged = _common_record(records, scope)
    expected=dict(record=merged, kind='UNVERIFIED' if fn=='resolve' and level=='unverified' else 'DETERMINED',
                  value=first.value,unit=first.unit,record_id=ids[0] if len(ids)==1 else None,
                  record_ids=ids if len(ids)>1 else [],tracking=tracking)
    if fn=='resolve':
        expected['warnings'] = []
        if expected['kind']=='DETERMINED':
            if tracking['beyond'] is True: expected['warnings'].append('CARRY_FORWARD_BEYOND_TRACKED')
            # Independently derive the release day from the package
            # version; do not call the production carry-forward predicate.
            release_day = '-'.join(mr.DATA_VERSION.split('.')[:3])
            if any((r.effective_to is None or day > release_day) and _tracked_from_file(mic,r.scope) is None
                   for mic,r in records.items()):
                expected['warnings'].append('CARRY_FORWARD_UNTRACKED')
    if fn=='resolve' and market is None and registry.scope(scope).registry!='cn':
        row='7 own registry'
    elif any(r.scope != _BASE_TARGETS.get((scope,rule,mic),r.scope) for mic,r in records.items()) and fn!='record_at':
        row='registry: stock on BJSE finds bse_stock'
    elif len(ids)>1 or (market is None and len(selected)>len(exchanges)):
        row='2 agreeing records'
    else:
        row='tracking range / storage scope'
    return row,expected


@lru_cache(maxsize=8192)
def _expected_cached(fn, args):
    return _derive_expected((fn, args))


def expected_outcome(case):
    fn,args=case
    return _expected_cached(fn,tuple(args))


def expected_change(case):
    """The public classifier returns exactly (row, expected kind)."""
    row,expected=expected_outcome(case)
    return row,expected['kind']


def _plain(value):
    return json.loads(json.dumps(value))


def _common_record(records, scope):
    """SCHEMA.md's field table, evaluated from the stored records, never an answer."""
    rows = {r.id: asdict(r) for r in records.values()}
    rows = [rows[rid] for rid in sorted(rows)]
    if len(rows) == 1:
        row = dict(rows[0])
        row.pop('record_ids')
        return _plain(row)
    common = {}
    for field in ('rule', 'value', 'unit'):
        assert all(row[field] == rows[0][field] for row in rows)
        common[field] = rows[0][field]
    common.update(id=None, record_ids=[row['id'] for row in rows],
                  market='+'.join(sorted(records)), scope=scope,
                  effective_from=max(row['effective_from'] for row in rows),
                  effective_to=min((row['effective_to'] for row in rows if row['effective_to']), default=None),
                  published_at=None if any(row['published_at'] is None for row in rows)
                               else max(row['published_at'] for row in rows),
                  verification=next(level for level in ('unverified','single-source','verified')
                                    if any(row['verification']==level for row in rows)),
                  notes='', file=None, recorded_at=None,
                  contracts=rows[0]['contracts'] if all(row['contracts']==rows[0]['contracts'] for row in rows) else None)
    common['sources'] = []
    for row in rows:
        for source in row['sources']:
            if source not in common['sources']: common['sources'].append(source)
    assert set(common) == set(rows[0]), (set(common),set(rows[0]))
    return _plain(common)


@lru_cache(maxsize=8192)
def _inventory(scope, market):
    """Inventory declarations, independent of the resolver's alternatives renderer."""
    out = {}
    for rule in registry.rule_names():
        targets = registry.storage_scopes(rule,scope,market) if rule in mr._FAMILY_RULES else (scope,)
        rows = [r for target in targets for r in _record_index().get((rule,target),())
                if market is None or set(market.split('+')) <= set(r.market.split('+'))]
        if rows:
            out[rule] = [list(iv) for iv in sorted({(r.effective_from,r.effective_to) for r in rows},
                                                  key=lambda iv:(iv[0],iv[1] or '9999-12-31'))]
    return out


@lru_cache(maxsize=None)
def _gaps_index(prefix):
    index=defaultdict(list)
    for gap in mr.known_gaps(prefix): index[(gap['rule'],gap['scope'])].append(gap)
    return index


def _gap_ids(rule, scope, day, market, missing=None):
    prefix=registry.scope(scope).registry
    questions = [(scope,market)]
    if missing is not None:
        questions=[]
        for mic in missing:
            targets=set(registry.lookup_candidates(scope,mic))
            choices=registry.scope(scope).spec.get('lookup_candidates',{})
            if mic not in choices: targets.add(registry.lookup_scope(rule,scope,mic,day))
            questions.extend((target,mic) for target in targets)
    return sorted({g['gap_id'] for target,mic in questions for g in _gaps_index(prefix).get((rule,target),())
                   if (mic is None or not g.get('market') or set(mic.split('+')) & set(g['market'].split('+')))
                   and (g['interval']['from'] or '0000-01-01') <= day < (g['interval']['to'] or '9999-12-31')})


def _decision(case, expected):
    """Complete contract envelope; no resolver or market evaluator is used here.

    Text for newly introduced refusals is allowed to change, as M2 specifies.
    All other keys, including diagnostics/alternatives, are part of the oracle.
    """
    _,(rule,day,scope,market)=case
    kind=expected['kind']
    required=registry.required_context(rule,scope,registry.scope(scope).registry)
    value=dict(contract_version='2',status=kind,rule=rule,trade_date=day,market=market,scope=scope,
               result=None,record_id=None,required_context=list(required),missing_context=[],context_conflicts=[],
               known_gap_ids=[],evidence_refs=[],verification=None,ruleset_version=mr.DATA_VERSION,
               ruleset_hash=mr.dataset_digest(),tracking=expected['tracking'],warnings=expected.get('warnings',[]),
               alternatives={})
    if kind in ('DETERMINED','UNVERIFIED'):
        record=expected['record']
        value['record_id']=record['id']
        if record.get('record_ids'): value['record_ids']=record['record_ids']
        value['verification']=record['verification']
        for source in record['sources']:
            ref={k:source.get(k) for k in ('url','publisher','date','kind','content_sha256')}
            if not record.get('record_ids') or ref not in value['evidence_refs']: value['evidence_refs'].append(ref)
        if record['contracts'] is not None: value['required_context'] += ['contract']
        if kind=='DETERMINED':
            value['result']={k:record[k] for k in ('value','unit','effective_from','effective_to','published_at')}
            if record['contracts'] is not None: value['result']['contracts']=record['contracts']
            value['reason']=(f"{record['id'] or record['record_ids']} in force [{record['effective_from']}, "
                             f"{record['effective_to'] or '∞'}), {record['verification']}, {len(record['sources'])} source(s)")
        else:
            value['reason']=f"record {record['id']} is {record['verification']!r}; caller requires at least 'single-source'"
    elif kind=='OUT_OF_COVERAGE':
        code=expected['reason_code'];value['reason_code']=code
        value['known_gap_ids']=_gap_ids(rule,scope,day,market,expected.get('missing_markets') if code=='MISSING_EXCHANGE' else None)
        if code=='NOT_FOR_SCOPE': value['alternatives']={'markets':list(registry.scope(scope).markets)}
        elif code=='EXCHANGE_NOT_OPEN': pass
        elif code=='MISSING_EXCHANGE':
            value.update({k:expected[k] for k in ('missing_markets','answered_markets')})
            have=_inventory(scope,market)
            alt={'scope_rules':sorted(have)}
            if rule in have: alt['rule_intervals']=have[rule]
            else: alt['similar_rules']=mr.similar_names(rule,have)
            on=sorted({mic for (rul,target),rows in _record_index().items() if target==scope for r in rows for mic in r.market.split('+')}) if market else []
            if on and not set(market.split('+')) <= set(on): alt['markets']=on
            value['alternatives']=alt
        else: raise AssertionError(code)
    elif kind=='MARKET_REQUIRED': value['market_values']=expected['values']
    elif kind=='MISSING_CONTEXT':
        if expected.get('error')=='ContractRequired':
            value['required_context'] += ['contract'];value['missing_context']=['contract']
        else:
            value['missing_context']=list(required)
            # The fixture supplies no context. Required assertion clauses are
            # also declarations, and may contribute another missing key.
            for spec in (registry.scope(scope).spec.get('asserts',{}),
                         registry.scope(scope).spec.get('rule_asserts',{}).get(rule,{}).get('asserts',{})):
                for key,entries in spec.items():
                    for entry in entries if isinstance(entries,list) else [entries]:
                        if isinstance(entry,dict) and entry.get('required') and ('from' not in entry or day>=entry['from']) and ('to' not in entry or day<entry['to']) and not entry.get('when'):
                            if key not in value['missing_context']: value['missing_context'].append(key)
    else: raise AssertionError(kind)
    return value


def expected_normalized(case, expected):
    fn,args=case
    if fn=='resolve': return ['ok',_decision(case,expected)]
    if expected['kind']=='DETERMINED':
        return ['ok',expected['record'] if fn=='record_at' else expected['value']]
    fields={}
    if expected['kind']=='MARKET_REQUIRED':
        fields.update(reason_code='MARKET_REQUIRED',missing_markets=[],answered_markets=sorted(expected['values']),values=expected['values'])
    elif expected.get('reason_code') in ('NOT_FOR_SCOPE','EXCHANGE_NOT_OPEN'):
        fields.update(missing_markets=[],answered_markets=[])
    for key in ('reason_code','missing_markets','answered_markets','openings'):
        if key in expected: fields[key]=expected[key]
    return ['error',expected['error'],fields]


def _without_message(outcome):
    if outcome[0]=='error': return outcome[:2]+[{k:v for k,v in outcome[2].items() if k!='message'}]
    if isinstance(outcome[1],dict) and 'contract_version' in outcome[1]:
        return ['ok',{k:v for k,v in outcome[1].items() if k!='reason'}]
    return outcome


def assert_expected(case, outcome, expected, *, wanted=None, normalized=False):
    """Compare every normalized field; only changed refusal prose is flexible."""
    wanted=expected_normalized(case,expected) if wanted is None else wanted
    got=outcome if normalized else _plain(outcome)
    if case[0]=='resolve' and not normalized:
        got[1]=dict(got[1],contract_version='2',ruleset_hash=mr.dataset_digest())
    if wanted[0]=='ok' and case[0]=='resolve' and 'reason' not in wanted[1]:
        got=_without_message(got)
    elif wanted[0]=='error': got=_without_message(got)
    assert got==wanted,(case,got,wanted)


_INDEX=None
_SINGLE={}

def _record_index():
    global _INDEX
    if _INDEX is None:
        _INDEX=defaultdict(list)
        for r in mr.records(): _INDEX[(r.rule,r.scope)].append(r)
    return _INDEX


def test_full_market_equivalence():
    fixture=json.loads((HERE/'fixtures'/os.environ.get('MARINA_EQ_FIXTURE','market_equivalence_v3.json')).read_text())
    assert fixture['digest']=='e1c70b4f530619402d94c4eb910e762c55f0fa6b4e0542fccb756a4f8394f2df'
    current_digest = mr.dataset_digest()
    pool,runs=capture.unpack(fixture)
    functions={name:getattr(mr,name) for name in ('record_at','tick_size','limit_price','statutory_fee_components','statutory_fee_floor')}
    functions['resolve']=resolve
    # Frozen base single-exchange calculations are the independent arithmetic
    # oracle: classification never calls the new calculators.
    ri=0;left=runs[0][1]
    for fn,args in capture.cases(fixture['axes']):
        if fn in ('limit_price','statutory_fee_components','statutory_fee_floor'):
            scope=args[1] if fn=='limit_price' else 'stock'
            if args[-1] in registry.scope(scope).markets:
                _SINGLE[(fn,tuple(args))]=capture.expand(pool[runs[ri][0]],args)
        left-=1
        if left==0 and ri+1<len(runs):ri+=1;left=runs[ri][1]
    counts=Counter();samples=defaultdict(list);changed=0
    run_index=0;remaining=runs[0][1];verified_ticks={};verified_empty_ranges=set();started=time.monotonic()
    for count,(fn,args) in enumerate(capture.cases(fixture['axes']),1):
        template_id=runs[run_index][0]
        remaining-=1
        if remaining==0 and run_index+1<len(runs):
            run_index+=1;remaining=runs[run_index][1]
        key=(tuple(args),template_id)
        # All repeated tick calls with the same frozen template and arguments
        # are identical derivations. Count every occurrence, validate once.
        if fn=='tick_size' and key in verified_ticks:
            row,is_changed=verified_ticks[key]
            if is_changed: changed+=1;counts[row]+=1
            continue
        old=capture.expand(pool[template_id],args)
        new=capture.outcome(functions[fn],args)
        if fn=='record_at': new=_plain(new)
        elif fn=='limit_price' and new[0]=='ok' and new[1] is not None: new=['ok',list(new[1])]
        elif new[0]=='error': new=_plain(new)
        if fn=='resolve' and new[0]=='ok':
            assert new[1]['contract_version']=='2'
            assert new[1]['ruleset_hash'] == current_digest
            new=['ok',dict(new[1],contract_version='1',ruleset_hash=fixture['digest'])]
        row,expected=expected_outcome((fn,args))
        if fn=='resolve' and expected.get('reason_code') in ('NOT_FOR_SCOPE','EXCHANGE_NOT_OPEN'):
            rule,day,scope,market=args
            range_key=(scope,day,market)
            if range_key not in verified_empty_ranges:
                # White-box guard, not a public-behaviour check: the decision renders both alike.
                # No exchange range was evaluated. An empty range is not one
                # untracked exchange: both currently render beyond=None, so
                # check the per-exchange provenance as well as the whole decision.
                assert markets.tracking_dates(rule,scope,day,read.market_selection(market))==(), (fn,args)
                verified_empty_ranges.add(range_key)
        wanted=expected_normalized((fn,args),expected)
        if fn=='resolve':
            wanted[1]=dict(wanted[1],contract_version='1',ruleset_hash=fixture['digest'])
        # Decide from the independent oracle and frozen base, NEVER from new.
        if _without_message(old)==_without_message(wanted):
            assert new==old, (fn,args,old,new)
        else:
            assert_expected((fn,args),new,expected,wanted=wanted,normalized=True)
        is_changed=old!=new
        if fn=='tick_size': verified_ticks[key]=(row,is_changed)
        if is_changed:
            changed+=1
            if row=='3 missing exchange': assert args[-1] is None or '+' in args[-1], (fn,args)
            if row=='single-exchange refusal metadata':
                if fn=='resolve': assert old[0]=='ok' and old[1]['status']=='OUT_OF_COVERAGE', (fn,args,old,new)
                else: assert old[0]=='error' and old[1]=='KeyError', (fn,args,old,new)
            counts[row]+=1
            if len(samples[row])<5: samples[row].append({'function':fn,'args':args,'old':old,'new':new})
    assert count==fixture['count']
    report=dict(captured=count,changed=changed,asserted=count,counts=counts,samples=samples,unexplained=[],
                comparison_seconds=time.monotonic()-started)
    if 'MARINA_EQ_REPORT' in os.environ:
        Path(os.environ['MARINA_EQ_REPORT']).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')


def test_enriched_base_fixture_preserves_all_frozen_outcomes():
    """Only exception detail was added by rerunning pristine base, never repo."""
    old=json.loads((HERE/'fixtures/market_equivalence.json').read_text())
    rich=json.loads((HERE/'fixtures/market_equivalence_v3.json').read_text())
    assert old['axes']==rich['axes'] and old['count']==rich['count'] and old['digest']==rich['digest']
    old_pool,old_runs=capture.unpack(old);new_pool,new_runs=capture.unpack(rich)
    old_keys=[capture.fingerprint(json.loads(item)) for item in old_pool]
    new_keys=[]
    for item in new_pool:
        value=json.loads(item)
        if value[0]=='error':
            assert len(value)==3 and 'message' in value[2]
            value=value[:2]
        new_keys.append(capture.fingerprint(value))
    i=j=0;left_old=old_runs[0][1];left_new=new_runs[0][1];total=0
    while i<len(old_runs) and j<len(new_runs):
        assert old_keys[old_runs[i][0]]==new_keys[new_runs[j][0]], (i,j,total)
        step=min(left_old,left_new);total+=step;left_old-=step;left_new-=step
        if left_old==0:
            i+=1
            if i<len(old_runs):left_old=old_runs[i][1]
        if left_new==0:
            j+=1
            if j<len(new_runs):left_new=new_runs[j][1]
    assert i==len(old_runs) and j==len(new_runs) and total==old['count']
