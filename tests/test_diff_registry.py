"""Entry-sized weekly changes; expected spans are hand rules plus query-layer oracles."""
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
import shutil
import yaml
import pytest
import marina_rules_core as mr
from marina_rules_core import diff, contract

FIXTURE = Path(__file__).parent/'fixtures/diff_registry'


def pair(tmp_path):
    roots = [tmp_path/'old', tmp_path/'new']
    for root in roots:
        shutil.copytree(FIXTURE, root)
        (root/'VERSION').write_text('2020.01.10\n')
    return roots


def edit(root, filename, fn):
    path=root/filename; doc=yaml.safe_load(path.read_text()); fn(doc)
    path.write_text(yaml.safe_dump(doc, sort_keys=True))


def compare(roots, **kwargs):
    return diff.diff_rules(*(str(r) for r in roots), **kwargs)


def install_query(root, monkeypatch):
    """Independently load the fixtures into the actual query functions (no diff helpers)."""
    rows=yaml.safe_load((root/'release.yaml').read_text())['records']
    records=tuple(mr.Record(**dict(dict(notes='',file='fixture',sources=()), **r)) for r in rows)
    entries=yaml.safe_load((root/'tracking.yaml').read_text())['tracking']
    tracking=[]
    for e in entries:
        scopes=e.get('scopes')
        if scopes is not None:
            names=yaml.safe_load((root/'scopes.yaml').read_text())['scopes']
            scopes={s for pattern in scopes for s in names if s.startswith(pattern[:-1])} if any(p.endswith('*') for p in scopes) else set(scopes)
        tracking.append(dict(markets=e['market'].split('+'),scopes=scopes,tracked_through=e['tracked_through']))
    monkeypatch.setattr(mr, '_tracking_entries', lambda: tracking)
    monkeypatch.setattr(mr.markets,'records_for',lambda rule,scope:tuple(r for r in records if r.rule==rule and r.scope==scope))
    monkeypatch.setattr(contract,'_by_id',lambda:{r.id:r for r in records})
    monkeypatch.setattr(mr,'known_gaps',lambda prefix:yaml.safe_load((root/'known_gaps.yaml').read_text())['gaps'])
    mr._clear_release_date_cache()
    reader=mr._read_data_meta
    monkeypatch.setattr(mr,'_read_data_meta',lambda data,name:reader(str(root) if name=='VERSION' else data,name))


def query(root, day, monkeypatch, require_tracked=True):
    with monkeypatch.context() as patch:
        install_query(root,patch)
        try:
            return contract.resolve('session_schedule',day,'stock','XSHG',require_tracked=require_tracked)
        finally:
            mr._clear_release_date_cache()


def behavioral(answer):
    return {k:answer.get(k) for k in ('status','result','verification','reason_code','warnings')}


def covers(item, day):
    return any((iv['from'] is None or iv['from']<=day) and (iv['to'] is None or day<iv['to']) for iv in item['intervals'])


def test_tracking_only_weekly_release_exact_and_query_oracle(tmp_path,monkeypatch,capsys):
    roots=pair(tmp_path)
    edit(roots[1],'tracking.yaml',lambda d:d['tracking'][0].update(tracked_through='2020-01-08',updated='2020-01-08'))
    result=compare(roots)
    expected=[dict(market=m,scope=None,cause='tracking_entry',**{'from':'2020-01-06','to':'2020-01-09'},
                   old_tracked_through='2020-01-05',new_tracked_through='2020-01-08',
                   intervals=[{'from':'2020-01-06','to':'2020-01-09'}]) for m in ('XSHE','XSHG')]
    assert result['tracking_changes']==expected
    assert result['summary']['tracking_changes']==2
    assert result['rerun_all_dates']==result['rerun_intervals']==result['changes']==[]
    for day in ('2020-01-04','2020-01-05','2020-01-06','2020-01-07','2020-01-08','2020-01-09','2020-01-10'):
        assert (behavioral(query(roots[0],day,monkeypatch))!=behavioral(query(roots[1],day,monkeypatch)))==covers(expected[1],day)
    assert diff.main([str(r) for r in roots])==0
    assert sum(line.startswith('  tracking: ') for line in capsys.readouterr().out.splitlines())==2


@pytest.mark.parametrize('reverse',[False,True])
@pytest.mark.parametrize('closed',[False,True])
def test_tracking_entry_arrival_and_removal_query_oracle(tmp_path,monkeypatch,reverse,closed):
    roots=pair(tmp_path)
    if closed:
        for root in roots:edit(root,'release.yaml',lambda d:d['records'][0].update(effective_to='2020-01-20'))
    edit(roots[0],'tracking.yaml',lambda d:d.update(tracking=[]))
    if reverse:roots.reverse()
    result=compare(roots)
    expected={'from':'2020-01-06','to':'2020-01-20'} if closed else {'from':'2020-01-01','to':None}
    assert result['tracking_changes'][0]['intervals']==[expected]
    assert result['rerun_all_dates']==result['rerun_intervals']==[]
    for n in range(1,22):
        day=f'2020-01-{n:02}'
        assert (behavioral(query(roots[0],day,monkeypatch))!=behavioral(query(roots[1],day,monkeypatch)))==covers(result['tracking_changes'][0],day)


def test_tracking_metadata_only_has_no_affected_dates(tmp_path):
    roots=pair(tmp_path)
    edit(roots[1],'tracking.yaml',lambda d:d['tracking'][0].update(basis='read the whole notice'))
    result=compare(roots)
    assert result['tracking_changes'] == []
    assert result['rerun_all_dates']==result['rerun_intervals']==[]


@pytest.mark.parametrize('mutation',['add','remove','reason','range','selector','undated'])
def test_gap_changes_only_annotate_refusals(tmp_path,monkeypatch,mutation):
    roots=pair(tmp_path)
    gap=dict(gap_id='G-TEST',market='XSHG',scope='stock',rule='session_schedule',
             interval={'from':'2019-12-25','to':'2020-01-05'},severity='medium',status='open',reason='unread source')
    for root in roots:edit(root,'known_gaps.yaml',lambda d:d.update(gaps=[deepcopy(gap)]))
    if mutation=='add':edit(roots[0],'known_gaps.yaml',lambda d:d.update(gaps=[]))
    elif mutation=='remove':edit(roots[1],'known_gaps.yaml',lambda d:d.update(gaps=[]))
    elif mutation=='reason':edit(roots[1],'known_gaps.yaml',lambda d:d['gaps'][0].update(reason='source unavailable'))
    elif mutation=='range':edit(roots[1],'known_gaps.yaml',lambda d:d['gaps'][0]['interval'].update(to='2020-01-07'))
    elif mutation=='selector':edit(roots[1],'known_gaps.yaml',lambda d:d['gaps'][0].update(scope='main_board'))
    elif mutation=='undated':edit(roots[1],'known_gaps.yaml',lambda d:d['gaps'][0].update(interval={'from':None,'to':None}))
    else:raise AssertionError(mutation)
    result=compare(roots)
    assert result['changes'] and {c['kind'] for c in result['changes']}=={'gaps'}
    assert {c['record_id'] for c in result['changes']}=={'known_gaps.yaml#G-TEST'}
    assert result['rerun_all_dates']==result['rerun_intervals']==[]
    if mutation in ('add','remove','reason'):
        assert result['changes'][0]['key']==('XSHG','stock','session_schedule')
        assert result['changes'][0]['affected_interval']==gap['interval']
    for day in ('2019-12-24','2019-12-25','2019-12-26','2019-12-31','2020-01-01','2020-01-04','2020-01-05','2020-01-06','2020-01-07','2020-01-08'):
        for tracked in (False,True):
            assert behavioral(query(roots[0],day,monkeypatch,tracked))==behavioral(query(roots[1],day,monkeypatch,tracked))


def test_one_scope_constraint_names_only_that_scope(tmp_path):
    roots=pair(tmp_path)
    edit(roots[1],'scopes.yaml',lambda d:d['scopes']['main_board']['requires'].append('st_status'))
    result=compare(roots)
    assert {(c['kind'],c['key']) for c in result['changes']}=={('scope_constraints',(m,'main_board',None)) for m in ('XSHG','XSHE')}
    assert result['rerun_all_dates']==[dict(market=m,scope='main_board',rule=None,file='scopes.yaml',
        reason='entry changed; re-run every date of this market/scope/rule') for m in ('XSHE','XSHG')]
    assert result['rerun_intervals']==[]
    assert compare(roots,scope='stock')['rerun_all_dates']==[]


def test_comment_key_order_and_entry_order_are_not_changes(tmp_path):
    roots=pair(tmp_path)
    for path in roots[1].glob('*.yaml'):
        doc=yaml.safe_load(path.read_text())
        path.write_text('# a weekly editorial change\n'+yaml.safe_dump(doc,sort_keys=False))
    result=compare(roots)
    assert result['changes']==result['tracking_changes']==result['rerun_all_dates']==result['rerun_intervals']==[]


def market_doc(opened):
    return dict(schema=1.3,markets={'XSHG':dict(registry='cn',kind='securities',record='fixture',basis='convention',aliases=[],opened=opened)},
        selection={k:'fixture' for k in ('unspecified_registry','unknown_registry','mixed_registry','statutory_fee_market','default_scope')})


def declare_cn_tracking(root):
    (root/'cn').mkdir(exist_ok=True)
    (root/'cn/tracking.yaml').write_text('schema: 1\ntracking: []\n')


def test_exchange_opening_is_bounded(tmp_path):
    roots=pair(tmp_path)
    for root,opened in zip(roots,('2020-01-02','2020-01-06')):
        declare_cn_tracking(root)
        (root/'markets.yaml').write_text(yaml.safe_dump(market_doc(opened)))
    result=compare(roots)
    assert result['rerun_all_dates']==[]
    assert result['rerun_intervals']==[{'key':['XSHG',None,None],'from':'2020-01-02','to':'2020-01-06'}]


def test_allocation_names_only_changed_row_and_dates(tmp_path):
    roots=pair(tmp_path)
    row=dict(prefix='600',exchange='XSHG',security_class='stock',board='main_board',basis='convention',**{'from':'2020-01-03','to':'2020-01-07'})
    for root,rows in zip(roots,([], [row])):
        (root/'code_allocation.yaml').write_text(yaml.safe_dump(dict(schema=1.3,allocation=rows)))
    result=compare(roots)
    assert result['rerun_all_dates']==[]
    assert result['rerun_intervals']==[{'key':['XSHG','main_board',None],'from':'2020-01-03','to':'2020-01-07'}]
    assert len(result['changes'])==1


def test_schema_migration_is_one_notice_and_records_still_compare(tmp_path):
    roots=pair(tmp_path)
    declare_cn_tracking(roots[1])
    (roots[1]/'markets.yaml').write_text(yaml.safe_dump(market_doc('2020-01-02')))
    edit(roots[1],'release.yaml',lambda d:d['records'][0].update(value={'continuous':['09:00','15:00']}))
    result=compare(roots)
    assert result['schema_migration']==dict(from_schema='1.2',to_schema='1.3',files_added=['markets.yaml'],registry_answers_compared=False,
        message='the comparison of registry files starts with the newer version; record-level changes are complete')
    assert result['rerun_all_dates']==[]
    assert {c['kind'] for c in result['changes']}=={'correction'}
    assert result['rerun_intervals']==[{'key':['XSHG+XSHE','stock','session_schedule'],'from':'2020-01-01','to':None}]


def test_scope_wildcard_tracking_expands_and_filters(tmp_path):
    roots=pair(tmp_path)
    for root in roots:edit(root,'tracking.yaml',lambda d:d['tracking'][0].update(scopes=['sto*']))
    edit(roots[1],'tracking.yaml',lambda d:d['tracking'][0].update(tracked_through='2020-01-08',updated='2020-01-08'))
    result=compare(roots)
    assert {i['scope'] for i in result['tracking_changes']}=={'stock'}
    assert compare(roots,scope='main_board')['tracking_changes']==[]


def test_every_date_targets_are_sorted_deduped_and_null_rule_subsumes():
    def item(market,scope,rule,file):
        return dict(market=market,scope=scope,rule=rule,file=file,reason='entry changed')
    rows=[item('XSHG','stock','tick_size','a'),item('XSHG','stock',None,'b'),
          item('XSHG','stock','tick_size','a'),item('XSHE','stock','tick_size','c')]
    assert diff._aggregate_all_dates(rows)==[
        item('XSHE','stock','tick_size','c'),item('XSHG','stock',None,'a, b')]


def test_gap_edit_and_value_edit_only_reruns_changed_answer(tmp_path):
    roots=pair(tmp_path)
    edit(roots[1],'release.yaml',lambda d:d['records'][0].update(value={'continuous':['09:00','15:00']}))
    edit(roots[1],'known_gaps.yaml',lambda d:d['gaps'].append(dict(gap_id='G-TEST',market='XSHG',scope='stock',rule='session_schedule',interval={'from':'2019-01-01','to':None})))
    result=compare(roots)
    assert result['rerun_all_dates']==[]
    assert result['rerun_intervals']==[{'key':['XSHG+XSHE','stock','session_schedule'],'from':'2020-01-01','to':None}]


def test_dated_scope_assertion_has_a_bounded_interval(tmp_path):
    roots=pair(tmp_path)
    for root,flag in zip(roots,(False,True)):
        edit(root,'scopes.yaml',lambda d:d['scopes']['main_board']['asserts'].update(
            st_status={'eq':flag,'from':'2020-01-03','to':'2020-01-07'}))
    result=compare(roots)
    assert result['rerun_all_dates']==[]
    assert result['rerun_intervals']==[{'key':[m,'main_board',None],'from':'2020-01-03','to':'2020-01-07'} for m in ('XSHE','XSHG')]


def test_all_date_aggregation_keeps_each_file_provenance(tmp_path):
    roots=pair(tmp_path)
    for root in roots:
        declare_cn_tracking(root)
        shutil.copyfile(root/'scopes.yaml',root/'cn/scopes.yaml')
    for path in ('scopes.yaml','cn/scopes.yaml'):
        edit(roots[1],path,lambda d:d['scopes']['main_board']['requires'].append('st_status'))
    result=compare(roots)
    assert len(result['rerun_all_dates'])==2
    assert {i['file'] for i in result['rerun_all_dates']}=={'cn/scopes.yaml, scopes.yaml'}


def test_schema_migration_skips_new_scope_fields_but_not_existing_gaps(tmp_path):
    roots=pair(tmp_path)
    declare_cn_tracking(roots[1])
    (roots[1]/'markets.yaml').write_text(yaml.safe_dump(market_doc('2020-01-02')))
    def upgrade(doc):
        doc.update(schema=1.3, context_keys={})
        for row in doc['scopes'].values():
            row.update(markets=['XSHG'],security_class='stock',lookup={'default':'stock'},price_lookup={})
    edit(roots[1],'scopes.yaml',upgrade)
    edit(roots[1],'known_gaps.yaml',lambda d:d['gaps'].append(dict(gap_id='G-TEST',market='XSHG',scope='stock',rule='session_schedule')))
    result=compare(roots)
    assert result['schema_migration']['files_added']==['markets.yaml']
    assert {c['kind'] for c in result['changes']}=={'gaps'}
    assert result['rerun_intervals']==result['rerun_all_dates']==[]


def test_tracking_scope_repartition_does_not_change_answer(tmp_path,monkeypatch):
    roots=pair(tmp_path)
    edit(roots[1],'tracking.yaml',lambda d:d['tracking'][0].update(scopes=['stock']))
    result=compare(roots)
    assert result['tracking_changes'] == []
    assert result['rerun_intervals']==result['rerun_all_dates']==[]
    for day in ('2020-01-01','2020-01-05','2020-01-06','2020-01-11'):
        assert behavioral(query(roots[0],day,monkeypatch))==behavioral(query(roots[1],day,monkeypatch))


def test_key_order_on_unchanged_scope_does_not_ride_along_with_real_edit(tmp_path):
    roots=pair(tmp_path)
    path=roots[1]/'scopes.yaml'
    doc=yaml.safe_load(path.read_text())
    doc['scopes']['main_board']['requires'].append('st_status')
    unchanged=doc['scopes']['stock']
    doc['scopes']['stock']={k:unchanged[k] for k in reversed(list(unchanged))}
    path.write_text(yaml.safe_dump(doc,sort_keys=False))
    result=compare(roots)
    assert {c['key'][1] for c in result['changes']}=={'main_board'}
    assert {i['scope'] for i in result['rerun_all_dates']}=={'main_board'}
