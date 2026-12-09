"""Capture reports using a checkout of the previous release (no Git/network).

Run from repo/: python -B tests/tools/capture_stamp_transition.py
    --base-dir /path/to/previous-release --output-dir tests/fixtures
Reads fixtures from this checkout; writes only inside --output-dir.
"""
import argparse
import csv
import io
import datetime as dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--base-dir', type=Path, required=True)
parser.add_argument('--output-dir', type=Path, required=True)
args = parser.parse_args()
BASE = args.base_dir.resolve()
OUTPUT = args.output_dir.resolve()
OUTPUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(BASE / 'src'))
import marina_rules_core.check as check
from marina_rules_core.read import read_csv_table
from marina_rules_core.read import Unread
from marina_rules_core import registry

GOOD = dict(date='2024-06-03', code='600001', side='buy', price='10', prev_close='10',
            scope='main_board', market='XSHG', board='main_board', st_status='false', listing_day_index='500')


def cases():
    for path in sorted((BASE / 'examples').glob('*.csv')):
        target = OUTPUT / 'stamp_examples' / path.name
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(path.read_bytes())
    for path in sorted((ROOT / 'tests/fixtures').rglob('*.csv')):
        yield dict(name=str(path.relative_to(ROOT / 'tests')), csv=path.read_text(), options={})
    corpus = json.loads((ROOT / 'tests/fixtures/check_stamp_legacy_corpus.json').read_text())
    for i, c in enumerate(corpus):
        opts = dict(c['kwargs'])
        if c['args']:
            opts['strict'] = c['args'][0]
        yield dict(name='legacy-%d' % i, rows=c['rows'], options=opts, digest=c['digest'])
    def logs(value, pointer):
        if isinstance(value, dict):
            rows = value.get('rows')
            if isinstance(rows, list) and rows and all(isinstance(r, dict) for r in rows) and any(
                    k in rows[0] for k in ('date', 'price', 'prev_close')):
                options = value.get('kwargs', value.get('options', {}))
                options = {k:v for k,v in options.items() if k in ('strict','tick','per_row','top_codes',
                    'band_tolerance_pct','assume_seasoned','assume_not_st')}
                yield dict(name=pointer,rows=rows,options=options)
            for key, item in value.items():
                yield from logs(item, pointer+'/'+str(key))
        elif isinstance(value, list):
            for i, item in enumerate(value):
                yield from logs(item,pointer+'/'+str(i))
    for path in sorted((ROOT/'tests/fixtures').rglob('*.json')):
        if path.name in ('check_stamp_legacy_corpus.json','stamp_v4.json','stamp_transition_base.json','adapter_base.json'):
            continue
        yield from logs(json.loads(path.read_text()),str(path.relative_to(ROOT/'tests')))
    for scope, code, market in [('main_board','600001','XSHG'), ('chinext','300750','XSHE'),
                                 ('star','688981','XSHG'), ('bse','830799','BJSE')]:
        row = dict(GOOD, scope=scope, code=code, market=market, board=scope)
        for mode in ('full', 'scope-inferred', 'code-board', 'declared', 'list-date', 'market-absent', 'market-joint'):
            r = dict(row)
            if mode == 'scope-inferred': r['scope'] = ''
            if mode == 'code-board': del r['board']
            if mode == 'declared': del r['st_status']; del r['listing_day_index']
            if mode == 'list-date': del r['listing_day_index']; r['list_date'] = '2000-01-01'
            if mode == 'market-absent': del r['market']
            if mode == 'market-joint': r['market'] = 'XSHG+XSHE' if market != 'BJSE' else 'XSHG+BJSE'
            yield dict(name=scope+'-'+mode, rows=[r], options={})
    for days in (0,1,4,5,6,59,60,61,62,100):
        r = dict(GOOD, list_date=(dt.date(2024,6,3)-dt.timedelta(days=days)).isoformat())
        del r['listing_day_index']
        yield dict(name='margin-%d' % days, rows=[r], options={})
    for key, values in {'fee':['0','-5','5.00000001'], 'price':['10.5','nan','1e30','12','10.001'],
                        'decimals':['2','3',''], 'memo':['', 'raw\tline\n\\text'],
                        'fees':['5'], 'prev close':['10'], 'PrevClose':['10'], 'Fee':['5'],
                        'date':['2024-06-03T09:30','2024-06-03T09:31:01.200+0800']}.items():
        for i, value in enumerate(values):
            yield dict(name='cell-'+key+'-'+str(i), rows=[dict(GOOD, **{key:value})], options={})
    for key, value in [('strict',True), ('tick',False), ('band_tolerance_pct',0.5),
                       ('assume_seasoned',True), ('assume_not_st',True), ('per_row',True), ('top_codes',0)]:
        yield dict(name='option-'+key, rows=[GOOD], options={key:value})
    yield dict(name='empty', rows=[], options={})
    yield dict(name='mixed', rows=[GOOD,dict(GOOD, code='600002', board='', scope='main_board'),
                                 dict(GOOD, code='600003', st_status='')], options={'per_row':True})
    for idx in ('3', '10'):
        yield dict(name='adapter-ipo-'+idx, rows=[dict(date='2024-06-03',code='603001',side='buy',price='15',
                   prev_close='10',scope='ipo_first5_main',market='XSHG',quantity='100',
                   listing_day_index=idx,issue_regime='registration')], options={}, adapted=True)
    for code in ('600001.xshg', 'xshg600001', '600001.XSHG', 'XSHG600001'):
        yield dict(name='code-case-'+code, rows=[dict(GOOD,code=code)], options={})
    yield dict(name='fee-negative-zero', rows=[dict(GOOD,fee=-0.0)], options={})
    yield dict(name='unknown-byte-order', rows=[dict(GOOD,Zebra=' a ',apple='b',Beta=' c ',omega='d')], options={})
    for problem in (dict(turnover='1',quantity='1000',price='10.8'), dict(st='true',st_status='false')):
        for written in (False, True):
            yield dict(name='adapter-error-'+str(len(problem))+'-'+str(written),
                       rows=[dict(GOOD,**problem)], options={}, adapted=True, written=written)
    yield dict(name='adapted-good', rows=[GOOD], options={}, adapted=True)
    yield dict(name='adapter-negative-fee',rows=[dict(GOOD,fee='-5',turnover='10000')],options={},adapted=True)

    boolean_rows = {
        'st': dict(GOOD), 'st_status': dict(GOOD),
        'share_reform_completed': dict(GOOD, date='2010-06-03', code='000001', market='XSHE', scope='s_unreformed_main'),
        'delisting_entry_before_2020_08_24': dict(GOOD, date='2020-09-01', code='300750',
            market='XSHE', board='chinext', scope='delisting_chinext_pre0824', delisting_day_index='2'),
        'underlying_t0': dict(GOOD, code='513100', scope='etf', fund_type='cross_border', fund_constituents='mixed'),
    }
    assert set(boolean_rows)=={k for k in registry.context_names() if registry.context_key(k).type=='bool'}
    for column, row in boolean_rows.items():
        if column == 'st':
            row.pop('st_status')  # avoid a contradictory twin while testing the column itself
        for token, value in [('yes','true'),('0','false'),('1.00','1.00')]:
            yield dict(name='boolean-'+column+'-'+token, rows=[dict(row,**{column:token})],
                       options={}, adapted=True, boolean_case=dict(column=column,value=value))
    yield dict(name='boolean-underlying_t0-crossborder-conflict',
               rows=[dict(boolean_rows['underlying_t0'], scope='etf_crossborder', underlying_t0='0')],
               options={}, adapted=True,
               boolean_case=dict(column='underlying_t0', value='false', scope='etf_crossborder'))


def main():
    csv.field_size_limit(2**31-1)
    captured=[]
    original_digest=check.dataset_digest
    for case in cases():
        check.dataset_digest = (lambda c=case:c['digest']) if 'digest' in case else original_digest
        try:
            rows = read_csv_table(case['csv'].encode()) if 'csv' in case else case['rows']
            if case.get('adapted'):
                from marina_rules_core.adapt import adapt_rows
                rows, adapter = adapt_rows(rows)
                case['base_adapter_rows'] = rows
                case['base_adapter_report'] = adapter
                corrected = [dict(r) for r in rows]
                for source, target in zip(case['rows'], corrected):
                    for key in ('listing_day_index', 'issue_regime', 'st_status', 'fee', 'turnover'):
                        if key in source:
                            target[key] = source[key]
                if 'boolean_case' in case:
                    # S4a exception: every context column is carried, and exact aliases
                    # yes/0 are true/false; 1.00 is outside the table. No candidate imports.
                    for source, target in zip(case['rows'], corrected):
                        for key in registry.context_names():
                            target[key] = source.get(key, target.get(key, ''))
                        target[case['boolean_case']['column']] = case['boolean_case']['value']
                        target['decimals'] = source.get('decimals', '')
                        if case['boolean_case']['column'] == 'st_status':
                            target['st'] = case['boolean_case']['value']
                case['corrected_rows'] = corrected
                case['corrected_report'] = check.check_rows(corrected, **case['options'])
                case['corrected_evidence'] = check.check_rows(corrected, **dict(case['options'], per_row=True))['row_status']
                if case.get('written'):
                    stream = io.StringIO(newline='')
                    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
                    writer.writeheader(); writer.writerows(rows)
                    case['source_rows'] = case['rows']
                    case['rows'] = rows
                    case['csv'] = stream.getvalue()
                    case['adapted'] = False
            case['report'] = check.check_rows(rows, **case['options'])
            case['evidence'] = check.check_rows(rows, **dict(case['options'],per_row=True))['row_status']
            if not case.get('adapted'):
                revised=[]
                changed=False
                originals = list(csv.DictReader(io.StringIO(case['csv'], newline=''))) if 'csv' in case else rows
                for row in originals:
                    # Alias affixes are now adapter-only; preserve row_error exactly.
                    r=dict(row)
                    code=r.get('code')
                    if isinstance(code,str):
                        tokens=re.fullmatch(r'(?:([A-Za-z]+)[.:]?)?([0-9]{6})(?:\.([A-Za-z]+))?',code)
                        if tokens and any(t and registry.alias(t.upper())!=t.upper()
                                          for t in (tokens[1],tokens[3])):
                            r['code']=Unread('code',code,'exchange_alias_requires_adapter');changed=True
                    revised.append(r)
                if changed:
                    case['p4_input_report']=check.check_rows(revised,**case['options'])
                    case['p4_input_evidence']=check.check_rows(revised,**dict(case['options'],per_row=True))['row_status']
        except ValueError as exc:
            case['error'] = str(exc)
        captured.append(case)
    path=OUTPUT/'stamp_transition_base.json'
    path.write_text('[\n'+',\n'.join(json.dumps(c,ensure_ascii=False,separators=(',',':')) for c in captured)+'\n]\n')
    print(len(captured), 'cases;', path.stat().st_size, 'bytes')
    from marina_rules_core.adapt import adapt_rows
    adapters = []
    for path in sorted((ROOT/'tests/fixtures/adapter_formats').glob('*.csv')):
        source = list(csv.DictReader(io.StringIO(path.read_text())))
        fmt = path.stem
        rows, report = adapt_rows(source, fmt)
        adapters.append(dict(name=path.name, path='adapter_formats/'+path.name,
                             format=fmt, source=source, kwargs={}, rows=rows, report=report))
    def csv_rows(name):
        return list(csv.DictReader(io.StringIO((ROOT/'tests/fixtures/documented'/name).read_text())))
    for name,fmt,kwargs in [('fills.csv','generic',{}),('trades.csv','rqalpha',{}),
        ('trades.csv','rqalpha',dict(bars=csv_rows('daily.csv'),bars_format='tushare',
                                  st=csv_rows('stock_st.csv'),st_format='tushare',
                                  listing=csv_rows('stock_basic.csv'),listing_format='tushare'))]:
        source=csv_rows(name)
        rows,report=adapt_rows(source,fmt,**kwargs)
        adapters.append(dict(name='documented/'+name+('-joined' if kwargs else ''),
            path='documented/'+name,format=fmt,source=source,kwargs=kwargs,rows=rows,report=report))
    (OUTPUT/'adapter_base.json').write_text(json.dumps(adapters,ensure_ascii=False,indent=2)+'\n')


if __name__=='__main__': main()
