"""Maintainer-only integration: deliberately deselected where Git execution is forbidden."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import pytest

@pytest.fixture
def clone(tmp_path):
    if shutil.which('git') is None:
        pytest.skip('Git unavailable: local repository integration requires git init/commit/tag')
    repo=tmp_path/'clone';repo.mkdir()
    def git(*args):
        return subprocess.run(['git','-C',str(repo),*args],check=True,capture_output=True,
                              env=dict(os.environ,GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull))
    git('init'); git('config','user.name','Fixture'); git('config','user.email','fixture@example.invalid')
    shutil.copytree(Path(__file__).parent/'fixtures/diff_legacy',repo/'data')
    git('add','data');git('commit','-m','old');git('tag','old')
    p=repo/'data/v1.yaml';p.write_text(p.read_text().replace('value: 0.1','value: 0.2'))
    git('add','data');git('commit','-m','new');git('tag','new')
    installed=tmp_path/'installed';installed.mkdir()
    src=Path(__file__).resolve().parents[1]/'src'
    for name in ('marina_rules','marina_rules_core'): shutil.copytree(src/name,installed/name)
    # The package needs its own complete data for import; it must never use that directory as Git root.
    import marina_rules_core as mr
    shutil.copytree(mr.DATA_DIR,installed/'marina_rules/data')
    return repo,installed

@pytest.mark.parametrize('where,explicit,success',[('clone',False,True),('outside',True,True),('outside',False,False)])
def test_installed_module_resolves_repository(clone,tmp_path,where,explicit,success):
    repo,installed=clone
    # A maintainer may use --basetemp inside an outer checkout; outside must mean outside every work tree.
    cwd=repo if where=='clone' else tmp_path
    args=[sys.executable,'-B','-m','marina_rules.diff','old','new','--json']
    if explicit:args+=['--repo',str(repo)]
    result=subprocess.run(args,cwd=cwd,env=dict(os.environ,PYTHONPATH=str(installed),GIT_CEILING_DIRECTORIES=str(repo.parent)),capture_output=True,text=True)
    if success:
        import json
        assert result.returncode==0,result.stderr
        assert json.loads(result.stdout)['rerun_intervals']
    else:
        assert result.returncode!=0
        assert str(cwd) in result.stderr and '--repo' in result.stderr and 'not an existing directory' in result.stderr
        assert 'Traceback' not in result.stderr

def test_missing_ref_names_repository(clone):
    repo,installed=clone
    result=subprocess.run([sys.executable,'-B','-m','marina_rules.diff','missing','new'],cwd=repo,
                          env=dict(os.environ,PYTHONPATH=str(installed),GIT_CEILING_DIRECTORIES=str(repo.parent)),capture_output=True,text=True)
    assert result.returncode!=0 and str(repo) in result.stderr
    assert 'not an existing directory' in result.stderr and '--repo' in result.stderr and 'Traceback' not in result.stderr


@pytest.fixture
def real_tag_comparison():
    """Never probe Git for a source copy, and skip a pair if either tag is absent."""
    root = Path(__file__).resolve().parents[1]
    if not (root / '.git').exists():
        pytest.skip('source copy has no .git; real release tags unavailable')
    if shutil.which('git') is None:
        pytest.skip('Git unavailable: real release comparisons require local tags')

    def compare(old, new):
        import json
        for tag in (old, new):
            found = subprocess.run(['git', '-C', str(root), 'rev-parse', '--verify',
                                    '--quiet', 'refs/tags/' + tag + '^{commit}'], capture_output=True)
            if found.returncode:
                pytest.skip('real release tag unavailable: ' + tag)
        result = subprocess.run([sys.executable, '-B', '-m', 'marina_rules.diff', old, new, '--json',
                                 '--repo', str(root)], cwd=root,
                                env=dict(os.environ, PYTHONPATH=str(root / 'src')),
                                capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)
    return root, compare


def test_real_first_tracking_registry_is_migration(real_tag_comparison):
    _, compare = real_tag_comparison
    result = compare('2026.11.13', '2026.11.16')
    assert {'cn/tracking.yaml', 'hk/tracking.yaml', 'us/tracking.yaml'} <= set(result['schema_migration']['files_added'])
    assert result['tracking_changes'] == []
    assert result['rerun_all_dates'] == []


def test_real_pre_split_release_bounds_tracking(real_tag_comparison):
    _, compare = real_tag_comparison
    result = compare('2026.11.16', '2026.11.23')
    assert all(item['intervals'] is not None for item in result['tracking_changes'])
    assert not any(item['market'] == 'BJSE' and item['scope'] == 'bse_stock'
                   and item['cause'] == 'release_date' for item in result['tracking_changes'])


def test_real_scope_reruns_have_record_market_evidence(real_tag_comparison):
    from marina_rules_core.diff import load_version
    root, compare = real_tag_comparison
    old, new = '2026.11.23', '2026.12.07'
    result = compare(old, new)
    records = [r for tag in (old, new) for r in load_version(tag, repo=root)['records'].values()]
    targets = result['rerun_all_dates']
    assert len(targets) <= 16
    assert not {i['scope'] for i in targets} & {
        'gfex_li', 'shfe_cm', 'resumed_listing_day1_main', 'relisted_day1_main', 's_unreformed_main'}
    for item in targets:
        assert any(r['scope'] == item['scope'] and item['market'] in r['market'].split('+') for r in records), item


def test_real_release_date_changes_untracked_ccfx(real_tag_comparison):
    _, compare = real_tag_comparison
    result = compare('2026.11.23', '2026.12.07')
    items = [i for i in result['tracking_changes'] if i['market'] == 'CCFX' and i['cause'] == 'release_date']
    assert items
    assert all(i['intervals'] == [{'from':'2026-11-24', 'to':'2026-12-08'}] for i in items)
