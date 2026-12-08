"""Independent P4 oracle: raw logs + captured P3 facts/findings; no new checker/read imports.

Unchanged report fields come from a frozen P3 report, not from the candidate.
The expected whole report is constructed before running the candidate.
"""
import copy
import csv
import datetime as dt
import hashlib
import io
import json
import re
from decimal import Decimal

from marina_rules_core import registry

STANDARD = ('date','code','side','price','prev_close','market','scope','fee','turnover',
            'day_high','day_low','list_date','decimals','row_error')
OPTIONS = dict(strict=False, tick=True, band_tolerance_pct=0.0, per_row=False,
               assume_seasoned=False, top_codes=20, assume_not_st=False)
PREFIX = dict(verified='rules-verified', as_inferred='rules-checked-as-inferred',
              as_declared='rules-checked-as-declared')
RANK = {None:0, 'as_declared':1, 'as_inferred':2, 'verified':3}


def signature(name):
    name = re.sub(r'[\s_-]', '', name.translate(str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')))
    return name[:-1] if name.endswith('s') else name


def known():
    return STANDARD + tuple(sorted(set(registry.context_names()) - set(STANDARD)))


def column(name):
    lowered = name.strip().lower()
    return lowered if lowered in known() or lowered == '' else name


def input_rows(case):
    if case.get('adapted'):
        raw = case['corrected_rows']
    elif 'csv' in case:
        raw = list(csv.DictReader(io.StringIO(case['csv'], newline=''), strict=True))
    else:
        raw = case['rows']
    return [{column(k): v for k,v in r.items() if k is not None and column(k)} for r in raw]


def header(case, rows):
    if 'csv' in case:
        names = next(csv.reader(io.StringIO(case['csv'], newline='')), [])
        return [column(k) for k in names if column(k)]
    return list(dict.fromkeys(k for row in rows for k in row))


def empty(value):
    return value is None or isinstance(value, str) and not value.strip(' \t')


def canonical(value, key):
    if key not in known():
        return '' if value is None else str(value)
    if empty(value):
        return ''
    text = str(value).strip(' \t')
    if key in ('price','prev_close','fee','turnover','day_high','day_low'):
        d = Decimal(text)
        return '0' if d == 0 else format(d.normalize(),'f')
    if key == 'date':
        if len(text) == 10:
            return text
        text = text.replace(' ', 'T')
        if re.search(r'\+08$',text): text += ':00'
        moment = dt.datetime.fromisoformat(text)
        if moment.tzinfo is None: moment=moment.replace(tzinfo=dt.timezone(dt.timedelta(hours=8)))
        return moment.isoformat(timespec='microseconds')
    if key == 'list_date':
        return dt.datetime.strptime(text, '%Y%m%d').date().isoformat() if len(text)==8 else text
    if key == 'market':
        return '+'.join(sorted(text.upper().split('+')))
    if key == 'side': return text.lower()
    if key == 'code': return text.upper()
    if key in registry.context_names():
        typ=registry.context_key(key).type
        if typ in ('bool','enum'): return text.lower()
        if typ == 'int': return str(int(text))
        if typ == 'str': return text
        raise AssertionError(typ)
    return text


def escape(s):
    return ''.join({'\\':'\\\\','\t':'\\t','\r':'\\r','\n':'\\n'}.get(c,c) for c in s)


def table_bytes(rows, columns):
    order = [k for k in known() if k in columns] + sorted(set(columns)-set(known()),key=lambda k:k.encode())
    lines = ['\t'.join(escape(k) for k in order)]
    lines.extend('\t'.join(escape(canonical(row.get(k),k)) for k in order) for row in rows)
    return ('\n'.join(lines)+'\n').encode()


def fingerprint(rows, columns, options, kind, core, data, digest):
    checking = {k:v for k,v in options.items() if k not in ('per_row','top_codes')}
    tokens = []
    for key in sorted(checking):
        value = checking[key]
        if type(value) is bool:
            token = json.dumps(value)
        else:
            number = Decimal(str(value))
            token = '0' if number == 0 else format(number.normalize(),'f')
        tokens.append(json.dumps(key)+':'+token)
    options_json='{'+','.join(tokens)+'}'
    start=f'marina-stamp/4\ncore={core}\ndata={data}\ndigest={digest}\noptions={options_json}\nkind={kind}\n'
    return hashlib.sha256(start.encode()+table_bytes(rows,columns)).hexdigest()


# Expected findings from the named scopes' assertions and coverage, not candidate output.
# main_board asserts non-ST; s_unreformed_main asserts false;
# pre0824 delisting asserts true. Ordinary ETF has a price-limit record;
# underlying_t0 affects settlement, which the fill checker does not check.
BOOLEAN_FINDINGS = {
    'st': {'true': 'SCOPE_CONTEXT_CONFLICT', 'false': None},
    'st_status': {'true': 'SCOPE_CONTEXT_CONFLICT', 'false': None},
    'share_reform_completed': {'true': 'SCOPE_CONTEXT_CONFLICT', 'false': None},
    'delisting_entry_before_2020_08_24': {'true': None, 'false': 'SCOPE_CONTEXT_CONFLICT'},
    'underlying_t0': {'true': None, 'false': None},
}


def expected_report(case, *, core_version, data_version, digest, citation):
    csv.field_size_limit(2**31-1)
    rows = input_rows(case)
    columns = header(case, rows)
    source = case['corrected_report'] if case.get('adapted') else case.get('p4_input_report',case['report'])
    evidence = case['corrected_evidence'] if case.get('adapted') else case.get('p4_input_evidence',case['evidence'])
    if 'boolean_case' in case:
        spec=case['boolean_case']
        finding='ROW_INVALID' if spec['value']=='1.00' else BOOLEAN_FINDINGS[spec['column']][spec['value']]
        if spec.get('scope') == 'etf_crossborder':
            assert spec['column'] == 'underlying_t0' and spec['value'] == 'false'
            finding = 'SCOPE_CONTEXT_CONFLICT'  # named crossborder scope asserts underlying T+0
        assert source['counts']==({finding:1} if finding else {})
    report=copy.deepcopy(source)
    report.update(code_version=core_version, marina_rules_version=data_version, dataset_sha256=digest, citation=citation)
    if 'boolean_case' in case:
        # Adapter inventory derives from captured base mapping plus the newly carried
        # context fields. These source rows use only already canonical values except
        # the one tested boolean; its exact alias conversion contributes one count.
        adapter=copy.deepcopy(case['base_adapter_report'])
        source_row=case['rows'][0]
        for key in registry.context_names():
            if key in source_row and key != 'st':
                adapter['columns_used'][key]=key
        adapter['columns_used']['market']='market'
        adapter['columns_not_used']=[]
        adapter['conversions']={} if case['boolean_case']['value']=='1.00' else {'boolean_alias':2 if case['boolean_case']['column']=='st_status' else 1}
        adapter['source_sha256']={}
        if case['boolean_case']['value'] == '1.00':
            adapter['rows_refused']['row_error'] = {'rows': 1, 'first_rows': [1], 'row_numbers': [1]}
        report['adapter']=adapter

    options = dict(OPTIONS, **case['options'])
    options['band_tolerance_pct']=float(options['band_tolerance_pct'])
    report['options']=options
    for finding in report['findings']:
        if any(u['reason']=='exchange_alias_requires_adapter' for u in finding.get('unread', [])):
            details='; '.join(f"{u['column']}: {u['reason']} ({u['raw']})" for u in finding['unread'])
            raw_code = str(rows[finding['row']-1]['code']).strip()
            match = re.fullmatch(r'(?:([A-Za-z]+)[.:]?)?([0-9]{6})(?:\.([A-Za-z]+))?',raw_code)
            assert match is not None
            remedies = []
            for token in (match[1],match[3]):
                if token is not None:
                    mic=registry.alias(token.upper())
                    remedies.append(f'write {match[2]} with market={mic}, write {match[2]}.{mic}')
            finding['detail']=("exchange aliases are not accepted in direct codes; " +
                               '; '.join(remedies) + ", or convert with marina-rules adapt: " + details)
    unknown=sorted(set(columns)-set(known()))
    report['columns_not_read']=unknown
    bysig={signature(k):k for k in known()}
    ambiguous=[(k,bysig[signature(k)]) for k in unknown if signature(k) in bysig]
    if ambiguous:
        fs=[dict(row=0,code='',date='',check='COLUMN_NAME_AMBIGUOUS',
                 detail=f"column {k!r} resembles known column {v!r}; rename it explicitly") for k,v in ambiguous]
        report['findings']=fs+report['findings']
        report['counts']={'COLUMN_NAME_AMBIGUOUS':len(fs),**report['counts']}
        report['clean']=False
    counts = dict.fromkeys(PREFIX,0)
    statuses=copy.deepcopy(evidence)
    for r, status in zip(rows,statuses):
        # P3 records facts only when checks ran. Unknown scopes also run (without facts).
        checks=status.get('checks',[])
        admitted = bool(status.get('facts')) or not any(k in checks for k in (
            'ROW_INVALID','SCOPE_CONTEXT_CONFLICT','SCOPE_UNDETERMINED','ROWS_DISAGREE','MARKET_UNSUPPORTED','MARKET_REQUIRED'))
        if not admitted:
            continue
        facts=status.get('facts',{})
        for key, basis in list(facts.items()):
            if basis=='code' and key in r and not empty(r[key]):
                facts[key]='supplied'
            if key=='listing_day_index' and basis=='supplied' and empty(r.get(key)) and not empty(r.get('list_date')):
                facts[key]='list_date'
        if 'declared' in facts.values():
            kind='as_declared'
        elif any(b in ('code','list_date','assumed') for b in facts.values()) or empty(r.get('scope')) or empty(r.get('market')) or '+' in r['market']:
            kind='as_inferred'
        else:
            kind='verified'
        counts[kind]+=1
    report['rows_by_basis']=counts
    if options['per_row']:
        report['row_status']=statuses
    relaxations=[]
    if not options['tick']: relaxations.append('tick')
    if options['band_tolerance_pct']>0: relaxations.append('band_tolerance_pct')
    if options['assume_seasoned']: relaxations.append('assume_seasoned')
    if options['assume_not_st']: relaxations.append('assume_not_st')
    if report['decimals_override']: relaxations.append('decimals_override')
    if case.get('adapted'):
        reason='adapted input: write it with `marina-rules adapt -o FILE`, then check FILE'
    elif not rows:
        reason='NO_FILLS: no fills were supplied.'
    elif ambiguous:
        reason='COLUMN_NAME_AMBIGUOUS: a column resembles a known column.'
    elif report['unread_cells']:
        reason='UNREAD_CELLS: at least one cell could not be read.'
    elif report['findings']:
        reason='FINDINGS: at least one check refused the log.'
    elif relaxations:
        reason='RELAXED: checks were relaxed by '+', '.join(relaxations)+'.'
    elif sum(counts.values())==len(rows):
        reason=None
    else:
        raise AssertionError('clean row lacks base-captured checking evidence')
    if reason is not None: kind=None
    elif counts['as_declared']: kind='as_declared'
    elif counts['as_inferred']: kind='as_inferred'
    elif counts['verified']==len(rows) and rows: kind='verified'
    else: raise AssertionError('unclassified oracle')
    report['stamp_kind']=kind
    report['stamp_withheld']=reason
    report['rules_verified']=kind=='verified'
    report['columns_not_interpreted']=unknown
    digest=None if kind is None else fingerprint(rows,columns,options,kind,report['code_version'],
                                                  report['marina_rules_version'],report['dataset_sha256'])
    report['stamp_sha256']=digest
    report['stamp']=None if kind is None else f"{PREFIX[kind]}@{report['marina_rules_version']}+core{report['code_version']}:{digest[:32]}"
    return report


def duplicate_header(case):
    if 'csv' in case:
        names=next(csv.reader(io.StringIO(case['csv'],newline='')),[])
        groups=[names]
    else:
        groups=[list(r) for r in case['rows']]
    for group in groups:
        names=[signature(k) for k in group if k is not None and k.strip()]
        if len(names)!=len(set(names)):
            return True
    return False


def expected_file_error(case):
    if 'csv' in case:
        groups=[next(csv.reader(io.StringIO(case['csv'],newline='')),[])]
    else:
        groups=[list(r) for r in case['rows']]
    for group in groups:
        names=[signature(k) for k in group if k is not None and k.strip()]
        duplicates=list(dict.fromkeys(k for k in names if names.count(k)>1))
        if duplicates:
            return 'CSV header names a column more than once ('+', '.join(duplicates)+')'
    return case['error']
