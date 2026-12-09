"""Published pre-split layouts, tracking-kind migration, and scope market ownership.

All Git access is replaced by fixture bytes or a recording stub. Expected results
come from the task's rules, not snapshots of the comparison implementation.
"""
from copy import deepcopy
import json
from pathlib import Path
import shutil

import pytest
import yaml

from marina_rules_core import diff

FIXTURE = Path(__file__).parent / 'fixtures/diff_registry'
NOTE = 'release date unknown for one input; affected dates of closed records cannot be bounded'


def pair(tmp_path):
    roots = [tmp_path / 'old', tmp_path / 'new']
    for root in roots:
        shutil.copytree(FIXTURE, root)
    return roots


def edit(root, name, change):
    path = root / name
    doc = yaml.safe_load(path.read_text())
    change(doc)
    path.write_text(yaml.safe_dump(doc))


def git_files(root, project):
    files = {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()}
    if project is not None:
        files['pyproject.toml'] = project.encode()
    return files


@pytest.mark.parametrize('project,expected', [
    ('[project]\nname = "marina-rules"\nversion = "2020.01.10"\n', '2020-01-10'),
    ("[project] # published project\nversion = '2020.01.10' # release\nname = 'marina-rules'\n[tool.other]\nversion = '2099.01.01'\n", '2020-01-10'),
    ('[project]\nname = "marina-rules-core"\nversion = "2020.01.10"\n', None),
    ('[project]\nname = "marina-rules"\n', None),
    ('[tool.project]\nname = "marina-rules"\nversion = "2020.01.10"\n', None),
    (None, None),
])
def test_git_legacy_release_metadata(tmp_path, monkeypatch, project, expected):
    root = pair(tmp_path)[0]
    files = git_files(root, project)
    monkeypatch.setattr(diff, '_files_from_git', lambda ref, repo: files)
    loaded = diff.load_version('fixture-tag')
    assert loaded['release_date'] == expected
    directory = diff.load_version(root)
    assert loaded['digest'] == directory['digest']
    assert loaded['tracking_digest'] == directory['tracking_digest']
    assert loaded['documents'] == directory['documents']


def test_version_wins_and_directory_never_uses_project(tmp_path, monkeypatch):
    root = pair(tmp_path)[0]
    project = '[project]\nname="marina-rules"\nversion="2020.01.10"\n'
    (root / 'pyproject.toml').write_text(project)
    assert diff.load_version(root)['release_date'] is None
    (root / 'VERSION').write_text('2020.01.12\n')
    files = git_files(root, project)
    monkeypatch.setattr(diff, '_files_from_git', lambda ref, repo: files)
    assert diff.load_version('fixture-tag')['release_date'] == '2020-01-12'
    assert diff.load_version(root)['release_date'] == '2020-01-12'


def test_git_inventory_fetches_root_project_without_running_git(monkeypatch):
    calls = []
    def fake_git(ref, repo, *args):
        calls.append(args)
        if args == ('rev-parse', '--show-toplevel'):
            return b'/fixture/repository\n'
        if args == ('rev-parse', '--verify', '--end-of-options', 'tag^{commit}'):
            return b'commit\n'
        if args[:1] == ('ls-tree',):
            assert args == ('ls-tree', '-r', '--name-only', 'commit', 'data/', 'pyproject.toml')
            return b'data/release.yaml\ndata/tracking.yaml\npyproject.toml\n'
        if args[:1] == ('show',):
            return args[1].encode()
        raise AssertionError(args)
    monkeypatch.setattr(diff, '_git', fake_git)
    files = diff._files_from_git('tag')
    assert files == {'release.yaml': b'commit:data/release.yaml',
                     'tracking.yaml': b'commit:data/tracking.yaml',
                     'pyproject.toml': b'commit:pyproject.toml'}
    assert ('show', 'commit:pyproject.toml') in calls


@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('closed', [False, True])
def test_unknown_release_only_when_needed(tmp_path, reverse, closed, capsys):
    roots = pair(tmp_path)
    for root in roots:
        if closed:
            edit(root, 'release.yaml', lambda d: d['records'][0].update(effective_to='2020-01-20'))
    # Keep both files: this is an entry change, not a new registry kind.
    edit(roots[0], 'tracking.yaml', lambda d: d.update(tracking=[]))
    if reverse:
        roots.reverse()
    result = diff.diff_rules(*roots)
    assert result['schema_migration'] is None
    assert len(result['tracking_changes']) == 2
    for item in result['tracking_changes']:
        if closed:
            assert item['intervals'] is None
            assert item['from'] is item['to'] is None
            assert item['note'] == NOTE
        else:
            assert item['intervals'] == [{'from': '2020-01-01', 'to': None}]
            assert 'note' not in item
    assert result['rerun_all_dates'] == result['rerun_intervals'] == []
    assert diff.main([str(p) for p in roots] + ['--json']) == 0
    assert json.loads(capsys.readouterr().out)['tracking_changes'] == result['tracking_changes']
    assert diff.main([str(p) for p in roots]) == 0
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith('  tracking: ')]
    assert len(lines) == 2
    assert all((NOTE in line) == closed for line in lines)


def test_legacy_project_bounds_closed_tracking_entry(tmp_path, monkeypatch):
    roots = pair(tmp_path)
    for root in roots:
        edit(root, 'release.yaml', lambda d: d['records'][0].update(effective_to='2020-01-20'))
    edit(roots[0], 'tracking.yaml', lambda d: d.update(tracking=[]))
    files = {tag: git_files(root, '[project]\nname="marina-rules"\nversion="2020.01.10"\n')
             for tag, root in zip(('old-tag', 'new-tag'), roots)}
    monkeypatch.setattr(diff, '_files_from_git', lambda ref, repo: files[ref])
    result = diff.diff_rules('old-tag', 'new-tag')
    assert len(result['tracking_changes']) == 2
    assert all(i['intervals'] == [{'from': '2020-01-06', 'to': '2020-01-20'}]
               and 'note' not in i for i in result['tracking_changes'])


def test_missing_release_on_tracked_side_does_not_make_bounds_unknown(tmp_path):
    roots = pair(tmp_path)
    for root in roots:
        edit(root, 'release.yaml', lambda d: d['records'][0].update(effective_to='2020-01-20'))
    edit(roots[0], 'tracking.yaml', lambda d: d.update(tracking=[]))
    (roots[0] / 'VERSION').write_text('2020.01.10\n')
    result = diff.diff_rules(*roots)
    assert all(i['intervals'] == [{'from': '2020-01-06', 'to': '2020-01-20'}]
               for i in result['tracking_changes'])


@pytest.mark.parametrize('reverse', [False, True])
def test_tracking_registry_kind_migration(tmp_path, reverse):
    roots = pair(tmp_path)
    for root in roots:
        (root / 'tracking.yaml').unlink()
    for root in roots:
        (root / 'cn').mkdir()
        (root / 'scopes.yaml').rename(root / 'cn/scopes.yaml')
    for prefix, market in (('cn', 'XSHG+XSHE'), ('hk', 'XHKG'), ('us', 'XNYS+XNAS')):
        path = roots[1] / prefix / 'tracking.yaml'
        path.parent.mkdir(exist_ok=True)
        path.write_text(yaml.safe_dump(dict(schema=1, tracking=[dict(market=market, tracked_through='2020-01-05', updated='2020-01-05', basis='fixture')])))
    edit(roots[1], 'release.yaml', lambda d: d['records'][0].update(value={'continuous': ['09:00', '15:00']}))
    if reverse:
        roots.reverse()
    result = diff.diff_rules(*roots)
    migration = result['schema_migration']
    assert migration['files_removed' if reverse else 'files_added'] == [
        'cn/tracking.yaml', 'hk/tracking.yaml', 'us/tracking.yaml']
    assert result['tracking_changes'] == result['rerun_all_dates'] == []
    assert result['summary']['tracking_changes'] == 0
    assert {c['kind'] for c in result['changes']} == {'correction'}
    assert result['rerun_intervals'] == [dict(key=['XSHG+XSHE', 'stock', 'session_schedule'],
                                             **{'from': '2020-01-01', 'to': None})]


def test_missing_one_tracking_file_is_rejected(tmp_path):
    roots = pair(tmp_path)
    for root in roots:
        (root / 'hk').mkdir()
        (root / 'hk/tracking.yaml').write_text('schema: 1\ntracking: []\n')
    (roots[0] / 'tracking.yaml').unlink()
    with pytest.raises(ValueError, match='tracking.yaml.*unreadable registry'):
        diff.diff_rules(*roots)


@pytest.mark.parametrize('change', ['added', 'removed', 'modified'])
def test_scope_records_override_file_header(tmp_path, change):
    roots = pair(tmp_path)
    spec = dict(description='futures product', requires=[])
    for root in roots:
        edit(root, 'scopes.yaml', lambda d: d['scopes'].update(gfex_li=deepcopy(spec)))
        def add_record(doc):
            row = deepcopy(doc['records'][0])
            row.update(id='fixture.future', market='GFEX', scope='gfex_li', effective_from='2020-01-07')
            doc['records'].append(row)
        edit(root, 'release.yaml', add_record)
    if change in ('added', 'removed'):
        index = 0 if change == 'added' else 1
        edit(roots[index], 'scopes.yaml', lambda d: d['scopes'].pop('gfex_li'))
        edit(roots[index], 'release.yaml', lambda d: d['records'].pop())
    else:
        edit(roots[1], 'scopes.yaml', lambda d: d['scopes']['gfex_li'].update(requires=['contract']))
    result = diff.diff_rules(*roots)
    changes = [c for c in result['changes'] if c['kind'] == 'scope_constraints']
    assert [(c['change_type'], c['key']) for c in changes] == [(change, ('GFEX', 'gfex_li', None))]
    if change == 'modified':
        assert [(i['market'], i['scope'], i['rule']) for i in result['rerun_all_dates']] == [('GFEX', 'gfex_li', None)]
        assert result['rerun_intervals'] == []
    else:
        assert result['rerun_all_dates'] == []
        assert result['rerun_intervals'] == [dict(key=['GFEX', 'gfex_li', 'session_schedule'],
                                                 **{'from': '2020-01-07', 'to': None})]
        assert {c['kind'] for c in result['changes']} == {'scope_constraints', 'coverage_added' if change == 'added' else 'removed'}
        assert all('every date' not in c['reason'] for c in changes)


@pytest.mark.parametrize('explicit', [False, True])
def test_scope_market_priority_and_union(tmp_path, explicit):
    roots = pair(tmp_path)
    for root, market in zip(roots, ('GFEX', 'XSGE')):
        edit(root, 'release.yaml', lambda d: d['records'][0].update(market=market))
        if explicit:
            edit(root, 'scopes.yaml', lambda d: d.update(schema=1.3, context_keys={}, scopes={'stock': dict(
                description='explicit market', requires=[], markets=['XHKG'], security_class='stock',
                lookup={'default':'self'}, price_lookup={})}))
    edit(roots[1], 'scopes.yaml', lambda d: d['scopes']['stock'].update(requires=['contract']))
    result = diff.diff_rules(*roots)
    expected = ['XHKG'] if explicit else ['GFEX', 'XSGE']
    assert [i['market'] for i in result['rerun_all_dates']] == expected
    assert [c['key'][0] for c in result['changes'] if c['kind'] == 'scope_constraints'] == expected


def test_scope_union_prevents_header_leak_when_records_removed(tmp_path):
    roots = pair(tmp_path)
    for root in roots:
        edit(root, 'release.yaml', lambda d: d['records'][0].update(market='GFEX'))
    edit(roots[1], 'release.yaml', lambda d: d['records'][0].update(scope='another_scope'))
    edit(roots[1], 'scopes.yaml', lambda d: d['scopes']['stock'].update(requires=['contract']))
    result = diff.diff_rules(*roots)
    assert [i['market'] for i in result['rerun_all_dates']] == ['GFEX']


def test_scope_without_records_uses_header(tmp_path):
    roots = pair(tmp_path)
    edit(roots[1], 'scopes.yaml', lambda d: d['scopes']['main_board'].update(requires=[]))
    result = diff.diff_rules(*roots)
    assert [(i['market'], i['scope']) for i in result['rerun_all_dates']] == [
        ('XSHE', 'main_board'), ('XSHG', 'main_board')]
