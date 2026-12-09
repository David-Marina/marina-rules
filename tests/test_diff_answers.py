"""Answer intervals: oracle queries the real query layer, never diff's evaluator."""
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
import json
import subprocess
import sys
import yaml
import pytest
import marina_rules_core as mr
from marina_rules_core import diff

FIXTURE = Path(__file__).parent / 'fixtures/diff_legacy'


def record(id='a', start='2020-01-01', end=None, value=1, **kwargs):
    return dict(id=id, market='XSHG', scope='main_board', rule='price_limit_pct', value=value,
                effective_from=start, effective_to=end, verification='verified', sources=[], **kwargs)


def write(root, rows, extras=None):
    root.mkdir(parents=True, exist_ok=True)
    (root/'rules-test.yaml').write_text(yaml.safe_dump(dict(schema=1.1, records=rows)))
    for name, doc in (extras or {}).items():
        path = root/name; path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(doc))
    return str(root)


def query(rows, day, monkeypatch, key, as_of=None, strict=False):
    records = tuple(mr.Record(**dict(dict(effective_to=None, sources=(), notes='', file='fixture'), **r)) for r in rows)
    with monkeypatch.context() as patch:
        patch.setattr(mr.markets, 'records_for', lambda rule, scope: tuple(r for r in records if r.rule==rule and r.scope==scope))
        try:
            r = mr._record_one_impl(key[2], day, key[1], key[0], strict=strict, as_of=as_of)
            return 'answer', r.value, r.unit, r.verification
        except (KeyError, ValueError, mr.RuleConflict) as exc:
            return type(exc).__name__,  # diagnostic ids/dates are provenance, not a changed answer


def oracle(old, new, monkeypatch):
    result = []
    for key in sorted({(r['market'],r['scope'],r['rule']) for r in old+new}):
        rows = [r for r in old+new if (r['market'],r['scope'],r['rule'])==key]
        bounds = sorted({r[f] for r in rows for f in ('effective_from','effective_to') if r.get(f)})
        probes = sorted({(date.fromisoformat(b)+timedelta(days=i)).isoformat() for b in bounds for i in (-1,0,1)})
        cutoffs = [None]+sorted({r['published_at'] for r in rows if r.get('published_at')})
        def differs(day):
            return any(query(old,day,monkeypatch,key,c,s)!=query(new,day,monkeypatch,key,c,s)
                       for c in cutoffs for s in (False, True))
        spans=[]
        for i,b in enumerate(bounds):
            if differs(b):
                end=bounds[i+1] if i+1<len(bounds) else None
                if spans and spans[-1]['to']==b: spans[-1]['to']=end
                else: spans.append(dict(key=list(key), **{'from':b,'to':end}))
        for day in probes:
            assert differs(day)==any(s['from']<=day and (s['to'] is None or day<s['to']) for s in spans)
        result.extend(spans)
    return result


@pytest.mark.parametrize('old,new', [
    ([record()], [record(end='2020-01-04'), record('b','2020-01-04','2020-01-07'), record('c','2020-01-07',value=2)]),
    ([record()], [record(value=2)]),
    ([record(end='2020-01-04')], [record(end='2020-01-07')]),
    ([record(),record('other',value=2,unit='CNY')], [record('other',value=2,unit='CNY')]),
    ([record(end='2020-01-04'),record('b','2020-01-07')], [record(end='2020-01-04'),record('mid','2020-01-04','2020-01-07',2),record('b','2020-01-07')]),
    ([record(unit='CNY')], [record(unit='USD')]),
    ([record(published_at='2019-12-31')], [record(published_at='2020-01-03')]),
])
def test_intervals_match_independent_query_oracle(tmp_path,monkeypatch,old,new):
    expected=oracle(old,new,monkeypatch)
    actual=diff.diff_rules(write(tmp_path/'old',old),write(tmp_path/'new',new))
    assert actual['rerun_intervals']==expected


def test_closed_successor_does_not_rerun_unchanged_history(tmp_path):
    old=[record(value={'pre_market':['04:00','09:30'],'post_market':['16:00','20:00']})]
    new=[dict(old[0],effective_to='2020-01-04'),dict(old[0],id='next',effective_from='2020-01-04')]
    d=diff.diff_rules(write(tmp_path/'a',old),write(tmp_path/'b',new))
    assert d['changes'] and d['rerun_intervals']==[]


@pytest.mark.parametrize('same_id',[True,False])
@pytest.mark.parametrize('field,value',[('scope','etf'),('market','XSHE')])
def test_move_is_removal_and_addition(tmp_path,same_id,field,value):
    old=[record()]; new=[dict(old[0],id='a' if same_id else 'b', **{field:value})]
    d=diff.diff_rules(write(tmp_path/'a',old),write(tmp_path/'b',new))
    assert sorted(c['change_type'] for c in d['changes'])==['added','removed']
    assert len(d['rerun_intervals'])==2
    assert {tuple(i['key']) for i in d['rerun_intervals']}=={('XSHG','main_board','price_limit_pct'),tuple(new[0][k] for k in ('market','scope','rule'))}


def test_rename_within_scope_only(tmp_path):
    old=[record()]; new=[dict(old[0],id='b')]
    d=diff.diff_rules(write(tmp_path/'a',old),write(tmp_path/'b',new))
    assert [c['kind'] for c in d['changes']]==['rename']
    assert d['rerun_intervals']==[]


@pytest.mark.parametrize('side',['old','new','both'])
def test_empty_input_errors(tmp_path,side):
    a=tmp_path/'old'; b=tmp_path/'new'; a.mkdir(); b.mkdir()
    if side=='old': write(b,[record()])
    elif side=='new': write(a,[record()])
    elif side=='both': pass
    else: raise AssertionError(side)
    with pytest.raises(ValueError,match='no rule records found under'):
        diff.diff_rules(str(a),str(b))


@pytest.mark.parametrize('content',['hello: world','[]','schema: 1.1\nrecords: [7]','schema: 8\nrecords: []','schema: 1.1\nrecords: wrong','!!bad data'])
def test_unknown_or_broken_yaml_names_file(tmp_path,content):
    (tmp_path/'unknown.yaml').write_text(content)
    with pytest.raises(ValueError,match='unknown.yaml'): diff.load_version(str(tmp_path))


def test_digest_inventory_fails_closed(tmp_path,monkeypatch):
    path=tmp_path/'future.format'; path.write_text('new: format')
    write(tmp_path,[record()])
    iterator=mr._iter_files
    monkeypatch.setattr(mr,'_iter_files', lambda root: list(iterator(root))+[str(path)])
    with pytest.raises(ValueError,match='future.format.*no comparison rule'): diff.load_version(str(tmp_path))


@pytest.mark.parametrize('name,field,before,after,kind', [
    ('scopes.yaml','scopes',{'main_board':{'requires':[]}}, {'main_board':{'requires':['board']}},'scope_constraints'),
    ('markets.yaml','markets',{'XSHG':{'aliases':[]}}, {'XSHG':{'aliases':[{'token':'SH','accepted_by':['adapter']}]}},'exchanges'),
    ('code_allocation.yaml','allocation',[],[{'prefix':'600','exchange':'XSHG'}],'code_allocation'),
    ('rules.yaml','rules',{'price_limit_pct':{'context':[]}}, {'price_limit_pct':{'context':['board']}},'rule_registry'),
    ('known_gaps.yaml','gaps',[],[{'gap_id':'G-TEST'}],'gaps'),
    ('tracking.yaml','tracking',[],[{'market':'XSHG','tracked_through':'2020-01-02','updated':'2020-01-02','basis':'fixture'}],'tracking'),
])
def test_registry_changes_are_entry_level(tmp_path,name,field,before,after,kind):
    def document(value):
        if kind=='exchanges':
            return dict(schema=1.3,markets={m:dict(registry='cn',kind='securities',record='a',basis='convention',**spec) for m,spec in value.items()},
                        selection={k:'fixture' for k in ('unspecified_registry','unknown_registry','mixed_registry','statutory_fee_market','default_scope')})
        if kind=='rule_registry':
            return dict(schema=1.3,rules={r:dict(group='scope',context_by_registry={},**spec) for r,spec in value.items()})
        if kind=='code_allocation':
            return dict(schema=1.3,allocation=[dict(security_class='stock',board='main_board',basis='convention',**{'from':None,'to':None},**spec) for spec in value])
        if kind in ('scope_constraints','gaps','tracking'):return dict(schema=1,**{field:value})
        raise AssertionError(kind)
    a=write(tmp_path/'a',[record()],{name:document(before)})
    b=write(tmp_path/'b',[record()],{name:document(after)})
    d=diff.diff_rules(a,b)
    if kind == 'tracking':
        assert d['changes'] == [] and d['tracking_changes']
        assert d['rerun_all_dates'] == d['rerun_intervals'] == []
    elif kind == 'gaps':
        assert [c['kind'] for c in d['changes']] == [kind]
        assert d['changes'][0]['record_id'].endswith('#G-TEST')
        assert d['rerun_all_dates'] == d['rerun_intervals'] == []
    else:
        assert [c['kind'] for c in d['changes']] == [kind]
        expected = {'scope_constraints': ('XSHG', 'main_board', None),
                    'exchanges': ('XSHG', None, None),
                    'code_allocation': ('XSHG', 'main_board', None),
                    'rule_registry': (None, None, 'price_limit_pct')}[kind]
        assert len(d['rerun_all_dates']) == 1
        assert tuple(d['rerun_all_dates'][0][k] for k in ('market', 'scope', 'rule')) == expected
        assert 'every date' in d['rerun_all_dates'][0]['reason']
    if kind=='tracking':
        assert d['from']['dataset_sha256']==d['to']['dataset_sha256']
        assert d['tracking_sha256']['from']!=d['tracking_sha256']['to']


@pytest.mark.parametrize('before,after',[('2019-01-01','2019-02-01'),('2020-01-03','2019-12-31'),(None,'2019-12-31')])
def test_publication_changes_can_affect_as_of_before_or_after_trade(tmp_path,before,after):
    a=write(tmp_path/'a',[record(published_at=before)]);b=write(tmp_path/'b',[record(published_at=after)])
    d=diff.diff_rules(a,b)
    assert [c['kind'] for c in d['changes']]==['publication']
    assert d['rerun_intervals']==[dict(key=['XSHG','main_board','price_limit_pct'],**{'from':'2020-01-01','to':None})]
    assert 'as_of' in d['publication_policy']


def test_historical_file_forms():
    loaded=diff.load_version(str(FIXTURE))
    assert set(loaded['records'])=={'legacy.1','legacy.11','legacy.12'}
    assert diff.diff_rules(str(FIXTURE),str(FIXTURE))['changes']==[]


def test_bad_filters_refuse(tmp_path):
    a=write(tmp_path,[record()])
    with pytest.raises(ValueError,match='unknown rule'): diff.diff_rules(a,a,rule='typo')
    with pytest.raises(ValueError,match='unknown scope'): diff.diff_rules(a,a,scope='typo')


def test_repo_keyword_forwarded_without_running_git(monkeypatch):
    called=[]
    content=(FIXTURE/'v1.yaml').read_bytes()
    def files(ref,repo): called.append((ref,repo)); return {'v1.yaml':content}
    monkeypatch.setattr(diff,'_files_from_git',files)
    diff.diff_rules('old-tag','new-tag',repo='/chosen/clone')
    assert called==[('old-tag','/chosen/clone'),('new-tag','/chosen/clone')]


def test_cli_repo_flag_and_empty_error(tmp_path,monkeypatch,capsys):
    called=[]
    def compare(*args,**kwargs): called.append(kwargs); raise ValueError('no rule records found under empty')
    monkeypatch.setattr(diff,'diff_rules',compare)
    assert diff.main(['old','new','--repo',str(tmp_path)])==2
    assert called==[dict(rule=None,scope=None,repo=str(tmp_path))]
    err=capsys.readouterr().err
    assert 'no rule records' in err and 'Traceback' not in err


def test_git_error_diagnostic_without_running_git(tmp_path,monkeypatch):
    monkeypatch.setattr(diff.subprocess,'run',lambda *a,**kw: subprocess.CompletedProcess(a,1,b'',b'not a repository'))
    with pytest.raises(ValueError) as caught: diff.load_version('absent-tag',repo=str(tmp_path))
    assert str(tmp_path) in str(caught.value)
    assert 'not an existing directory' in str(caught.value) and '--repo' in str(caught.value)


def test_strict_query_can_change_even_when_non_strict_conflicts(tmp_path,monkeypatch):
    old=[record(),dict(record('b'),verification='unverified')]
    new=[dict(old[0],verification='unverified'),dict(old[1],verification='verified',value=2)]
    assert diff.diff_rules(write(tmp_path/'a',old),write(tmp_path/'b',new))['rerun_intervals']==oracle(old,new,monkeypatch)


def test_context_keys_are_a_distinct_change_kind(tmp_path):
    a=yaml.safe_load((Path(mr.DATA_DIR)/'cn/scopes.yaml').read_text())
    b=deepcopy(a);b['context_keys']['board']['values'].append('test_board')
    d=diff.diff_rules(write(tmp_path/'a',[record()],{'scopes.yaml':a}),write(tmp_path/'b',[record()],{'scopes.yaml':b}))
    assert {c['kind'] for c in d['changes']}=={'context_keys'}
    assert d['rerun_all_dates']


@pytest.mark.parametrize('bad',[
    'schema: 1.1\nrecords: []\nrecords: []',
    'schema: 1.1\nrecords: [{id: [], scope: s, rule: r, value: 1, effective_from: 2020-01-01, verification: verified}]',
])
def test_duplicate_keys_and_bad_ids_refuse_with_path(tmp_path,bad):
    (tmp_path/'bad.yaml').write_text(bad)
    with pytest.raises(ValueError,match='bad.yaml'):diff.load_version(str(tmp_path))


def test_external_8_nasdaq_fixture_with_real_values(monkeypatch):
    fixture=Path(__file__).parent/'fixtures/diff_nasdaq'
    a,b=(yaml.safe_load((fixture/name/'equity.yaml').read_text())['records'] for name in ('old','new'))
    expected=oracle(a,b,monkeypatch)
    actual=diff.diff_rules(str(fixture/'old'),str(fixture/'new'))
    assert actual['rerun_intervals']==expected
    starts={r['effective_from'] for r in b if 'overnight' in r['value']}
    assert {iv['from'] for iv in actual['rerun_intervals']}==starts


def test_adjacent_changed_answers_are_one_maximal_run(tmp_path):
    a=[record(end='2020-01-04'),record('b','2020-01-04')]
    b=[dict(r,value=2) for r in a]
    result=diff.diff_rules(write(tmp_path/'a',a),write(tmp_path/'b',b))
    assert result['rerun_intervals']==[{'key':['XSHG','main_board','price_limit_pct'],'from':'2020-01-01','to':None}]


def test_record_order_does_not_change_output(tmp_path):
    a=[record(end='2020-01-04'),record('b','2020-01-04')]
    result=diff.diff_rules(write(tmp_path/'a',a),write(tmp_path/'b',list(reversed(a))))
    assert result['changes']==[] and result['rerun_intervals']==[]


def test_scope_filter_limits_reruns(tmp_path):
    old=[record(),dict(record('etf'),scope='etf')];new=[dict(r,value=2) for r in old]
    d=diff.diff_rules(write(tmp_path/'a',old),write(tmp_path/'b',new),scope='etf')
    assert d['changes'] and d['rerun_intervals']
    assert {i['key'][1] for i in d['rerun_intervals']}=={'etf'}
    assert {c['key'][1] for c in d['changes']}=={'etf'}


def test_rule_registry_changes_cover_foreign_registry(tmp_path):
    old=[dict(record(),market='XNAS',scope='us_stock')]
    a=write(tmp_path/'a',old,{'cn/rules.yaml':dict(schema=1.3,rules={'price_limit_pct':dict(context=None,group='scope',context_by_registry={})})})
    b=write(tmp_path/'b',old,{'cn/rules.yaml':dict(schema=1.3,rules={'price_limit_pct':dict(context=['board'],group='scope',context_by_registry={})})})
    item = diff.diff_rules(a,b)['rerun_all_dates'][0]
    assert (item['market'], item['scope'], item['rule']) == (None, None, 'price_limit_pct')


def test_verification_only_change_alters_the_answer(tmp_path,monkeypatch):
    a=[record()];b=[dict(a[0],verification='single-source')]
    expected=oracle(a,b,monkeypatch)
    assert expected==[{'key':['XSHG','main_board','price_limit_pct'],'from':'2020-01-01','to':None}]
    result=diff.diff_rules(write(tmp_path/'a',a),write(tmp_path/'b',b))
    assert result['rerun_intervals']==expected
    assert result['changes'][0]['kind']=='verification'


@pytest.mark.parametrize('filtered',[False,True])
def test_registry_routing_scope_without_own_records_is_named(tmp_path,filtered):
    spec=dict(description='query alias',requires=[],markets=['XSHG'],security_class='stock',
              lookup={'default':'main_board'},price_lookup={})
    old=dict(schema=1.3,market='XSHG',scopes={},context_keys={})
    new=dict(old,scopes={'new_query_scope':spec})
    a=write(tmp_path/'a',[record()],{'scopes.yaml':old})
    b=write(tmp_path/'b',[record()],{'scopes.yaml':new})
    result=diff.diff_rules(a,b,scope='new_query_scope' if filtered else None)
    assert any(c['kind']=='scope_constraints' for c in result['changes'])
    assert result['rerun_all_dates'] == []
    if filtered:
        assert {c['key'][1] for c in result['changes']}=={'new_query_scope'}
