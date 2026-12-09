"""Release-only answer changes, legacy scope upgrades, strict inputs and query routes."""
from copy import deepcopy
import json

import pytest
import yaml

from marina_rules_core import diff
from test_diff_registry import pair, edit, compare, query, behavioral, covers, market_doc


@pytest.mark.parametrize('tracking_change', [False, True])
@pytest.mark.parametrize('reverse', [False, True])
def test_release_date_exact_daily_query_oracle(tmp_path, monkeypatch, tracking_change, reverse):
    roots = pair(tmp_path)
    for root in roots:
        edit(root, 'release.yaml', lambda d: d['records'][0].update(effective_to='2020-01-20'))
        edit(root, 'tracking.yaml', lambda d: d.update(tracking=[]))
    (roots[1]/'VERSION').write_text('2020.01.14\n')
    if tracking_change:
        edit(roots[1], 'tracking.yaml', lambda d: d.update(tracking=[dict(
            market='XSHG+XSHE', scopes=['stock'], tracked_through='2020-01-12',
            updated='2020-01-12', basis='fixture')]))
    if reverse:
        roots.reverse()
    result = compare(roots)
    items = [i for i in result['tracking_changes'] if i['market'] == 'XSHG']
    expected = {'release_date': [{'from':'2020-01-11', 'to':'2020-01-15'}]}
    if tracking_change:
        # New tracking covers both sides of the release-only counterfactual.
        expected = ({'release_date': [{'from':'2020-01-11', 'to':'2020-01-15'}],
                     'tracking_entry': [{'from':'2020-01-15', 'to':'2020-01-20'}]} if reverse else
                    {'tracking_entry': [{'from':'2020-01-11', 'to':'2020-01-20'}]})
    assert {i['cause']: i['intervals'] for i in items} == expected
    for n in range(1, 23):
        day = f'2020-01-{n:02}'
        for strict in (True, False):
            changed = behavioral(query(roots[0],day,monkeypatch,strict)) != behavioral(query(roots[1],day,monkeypatch,strict))
            assert changed == any(covers(i,day) for i in items), (day, strict)
            assert sum(covers(i,day) for i in items) <= 1, (day, strict)
    assert result['rerun_intervals'] == result['rerun_all_dates'] == []


@pytest.mark.parametrize('reverse', [False, True])
def test_release_date_unknown_is_explicit(tmp_path, capsys, reverse):
    roots = pair(tmp_path)
    for root in roots:
        edit(root,'release.yaml',lambda d:d['records'][0].update(effective_to='2020-01-20'))
        edit(root,'tracking.yaml',lambda d:d.update(tracking=[]))
    (roots[0]/'VERSION').unlink()
    if reverse:
        roots.reverse()
    result = compare(roots)
    assert result['release_date'] == {
        'from':'2020-01-10' if reverse else None, 'to':None if reverse else '2020-01-10'}
    assert len(result['tracking_changes']) == 2
    for item in result['tracking_changes']:
        assert item['cause'] == 'release_date'
        assert item['intervals'] is item['from'] is item['to'] is None
        assert 'release date unknown' in item['note']
    assert diff.main([str(p) for p in roots]) == 0
    assert 'release_date:' in capsys.readouterr().out


def upgrade(doc):
    doc.update(schema=1.3, context_keys={})
    for name, row in doc['scopes'].items():
        row.update(markets=['XSHG','XSHE'], security_class='stock', lookup={'default':'self'}, price_lookup={})


@pytest.mark.parametrize('new_kind', [False, True])
@pytest.mark.parametrize('field,value', [('requires',['board','st_status']), ('asserts',{'board':'changed'}),
    ('rule_asserts',{'session_schedule':{'requires':['st_status']}}), ('excludes',['session_schedule'])])
def test_scope_upgrade_still_compares_existing_constraints(tmp_path, new_kind, field, value):
    roots = pair(tmp_path)
    edit(roots[1], 'scopes.yaml', upgrade)
    if new_kind:
        (roots[1]/'markets.yaml').write_text(yaml.safe_dump(market_doc('2020-01-02')))
        # The registry declares cn; put the registry files under that prefix.
        for root in roots:
            (root/'cn').mkdir()
            for name in ('scopes.yaml','tracking.yaml'):
                (root/name).rename(root/'cn'/name)
    scope_file = 'cn/scopes.yaml' if new_kind else 'scopes.yaml'
    baseline = compare(roots)
    assert baseline['changes'] == baseline['rerun_all_dates'] == []
    assert (baseline['schema_migration'] is not None) == new_kind
    edit(roots[1], scope_file, lambda d:d['scopes']['main_board'].update({field:deepcopy(value)}))
    result = compare(roots)
    assert {c['key'] for c in result['changes']} == {(m,'main_board',None) for m in ('XSHG','XSHE')}
    assert {c['kind'] for c in result['changes']} == {'scope_constraints'}
    assert {(i['market'],i['scope']) for i in result['rerun_all_dates']} == {(m,'main_board') for m in ('XSHG','XSHE')}


@pytest.mark.parametrize('case,filename', [('unknown_key','tracking.yaml'), ('scope_typo','tracking.yaml'),
    ('bad_date','tracking.yaml'), ('bad_updated','tracking.yaml'), ('after_updated','tracking.yaml'),
    ('missing_gap_id','known_gaps.yaml'), ('bad_schema','SCHEMA'), ('bad_version','VERSION')])
def test_invalid_input_names_file_without_traceback(tmp_path, capsys, case, filename):
    roots = pair(tmp_path)
    if case in ('unknown_key','scope_typo','bad_date','bad_updated','after_updated'):
        changes = {'unknown_key':{'mystery':True}, 'scope_typo':{'scope':['stock']},
                   'bad_date':{'tracked_through':'not-a-date'}, 'bad_updated':{'updated':'2020-02-30'},
                   'after_updated':{'tracked_through':'2020-01-20'}}
        edit(roots[1], filename, lambda d:d['tracking'][0].update(changes[case]))
    elif case == 'missing_gap_id':
        edit(roots[1],filename,lambda d:d.update(gaps=[{'market':'XSHG'}]))
    elif case == 'bad_schema':
        (roots[1]/filename).write_text('9.9\n')
    elif case == 'bad_version':
        (roots[1]/filename).write_text('2020.02.30\n')
    else:
        raise AssertionError(case)
    with pytest.raises(ValueError, match=filename):
        compare(roots)
    assert diff.main([str(p) for p in roots]) == 2
    stderr = capsys.readouterr().err
    assert filename in stderr and 'Traceback' not in stderr


def test_partial_tracking_file_missing_but_entire_kind_may_be_absent(tmp_path):
    roots = pair(tmp_path)
    for root in roots:
        for prefix in ('cn','hk'):
            (root/prefix).mkdir()
            (root/prefix/'scopes.yaml').write_bytes((root/'scopes.yaml').read_bytes())
            (root/prefix/'tracking.yaml').write_text('schema: 1\ntracking: []\n')
        (root/'scopes.yaml').unlink()
        (root/'tracking.yaml').unlink()
    (roots[1]/'cn/tracking.yaml').unlink()
    with pytest.raises(ValueError, match='cn/tracking.yaml.*unreadable registry'):
        compare(roots)
    (roots[1]/'hk/tracking.yaml').unlink()
    assert compare(roots)['schema_migration']['files_removed'] == ['cn/tracking.yaml','hk/tracking.yaml']


def test_non_yaml_notes_ignored(tmp_path):
    roots = pair(tmp_path)
    (roots[1]/'notes.txt').write_text('not a data file')
    result = compare(roots)
    assert result['changes'] == result['tracking_changes'] == []
    assert result['from']['dataset_sha256'] == result['to']['dataset_sha256']


@pytest.mark.parametrize('legacy', [False, True])
def test_scope_filter_follows_both_versions_storage_routes(tmp_path, legacy):
    roots = pair(tmp_path)
    for root in roots:
        def rounding(doc):
            doc['records'][0].update(rule='limit_price_rounding', value='half_up_2dp')
        edit(root,'release.yaml',rounding)
        edit(root,'scopes.yaml', lambda d:d['scopes'].update(st_main=dict(description='ST', requires=[])))
        edit(root,'scopes.yaml',upgrade)
    def route(doc):
        doc['scopes']['st_main']['price_lookup'] = {'limit_price_rounding':{'order':['self','stock'],'by_market':{}}}
    edit(roots[0],'scopes.yaml',route)
    # Route declared only in old version still needs to be followed.
    if legacy:
        def downgrade(doc):
            doc['schema'] = 1.1
            doc.pop('context_keys')
            for row in doc['scopes'].values():
                for field in ('markets','security_class','lookup','price_lookup'):
                    row.pop(field)
        edit(roots[1],'scopes.yaml',downgrade)
    edit(roots[1],'release.yaml', lambda d:d['records'][0].update(value='toward_prev_close'))
    result = compare(roots,scope='st_main')
    assert result['scope_filter']['requested'] == 'st_main'
    assert result['scope_filter']['expanded'] == {'limit_price_rounding': ['stock']}
    assert any(c['kind']=='correction' and c['key'][1]=='stock' for c in result['changes'])
    assert {'key':['XSHG+XSHE','stock','limit_price_rounding'],'from':'2020-01-01','to':None} in result['rerun_intervals']
    assert ('notes' in result['scope_filter']) == legacy
    if legacy:
        assert result['scope_filter']['notes'] == {'to':'this version declares no routing; literal scope only'}


def test_legacy_scope_filter_is_literal(tmp_path):
    roots = pair(tmp_path)
    edit(roots[1],'release.yaml',lambda d:d['records'][0].update(value={'continuous':['10:00','15:00']}))
    result = compare(roots,scope='main_board')
    assert result['changes'] == result['rerun_intervals'] == []
    assert result['scope_filter']['expanded'] == {}
    assert set(result['scope_filter']['notes']) == {'from','to'}


def test_public_records_clear_refreshes_rewritten_version(tmp_path, monkeypatch):
    import marina_rules_core as mr
    with monkeypatch.context() as patch:
        patch.setattr(mr, 'DATA_DIR', str(tmp_path))
        version = tmp_path / 'VERSION'
        version.write_text('2020.01.10\n')
        mr.records.cache_clear()
        try:
            assert mr._release_date() == '2020-01-10'
            version.write_text('2020.01.14\n')
            assert mr._release_date() == '2020-01-10'
            mr.records.cache_clear()
            assert mr._release_date() == '2020-01-14'
        finally:
            mr.records.cache_clear()


def test_tracking_removal_cancels_part_of_release_effect(tmp_path, monkeypatch):
    roots = pair(tmp_path)
    for root in roots:
        edit(root, 'release.yaml', lambda d: d['records'][0].update(effective_to='2020-01-20'))
    edit(roots[0], 'tracking.yaml', lambda d: d['tracking'][0].update(
        scopes=['stock'], tracked_through='2020-01-12', updated='2020-01-12'))
    edit(roots[1], 'tracking.yaml', lambda d: d.update(tracking=[]))
    (roots[1] / 'VERSION').write_text('2020.01.14\n')
    result = compare(roots)
    items = [i for i in result['tracking_changes'] if i['market'] == 'XSHG']
    assert {i['cause']: i['intervals'] for i in items} == {
        'release_date': [{'from':'2020-01-13', 'to':'2020-01-15'}],
        'tracking_entry': [{'from':'2020-01-15', 'to':'2020-01-20'}]}
    for n in range(1, 23):
        day = f'2020-01-{n:02}'
        for strict in (False, True):
            changed = behavioral(query(roots[0], day, monkeypatch, strict)) != behavioral(query(roots[1], day, monkeypatch, strict))
            assert changed == any(covers(i, day) for i in items), (day, strict)
            assert sum(covers(i, day) for i in items) <= 1, (day, strict)
