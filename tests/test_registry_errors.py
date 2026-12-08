"""P2's intended refusal changes; all test inputs are local fixtures or scratch copies."""
from pathlib import Path
import shutil
import pytest
import marina_rules_core as mr
from marina_rules_core import registry, contract, check, read, mcp_server


@pytest.mark.parametrize('name', ['f1_fund_derived.csv', 'f1_bshare_derived.csv'])
def test_inferred_security_class_conflict(name):
    rows = read.read_csv_table(Path(__file__).parent / 'fixtures/repro' / name)
    result = check.check_rows(rows)
    assert result['stamp'] is None
    assert [f['check'] for f in result['findings']] == (['ROW_INVALID'] if name == 'f1_bshare_derived.csv' else ['SCOPE_CONTEXT_CONFLICT'])


def test_unknown_allocation_does_not_upgrade_or_refuse_inference():
    row = dict(date='2024-06-03', code='999999', side='buy', price='10', prev_close='10',
               board='main_board', market='XSHG', st=False, list_date='2000-01-01')
    result = check.check_rows([row])
    assert not result['findings']
    assert result['stamp'] is not None  # Existing inferred-scope behaviour, deliberately unchanged in P2.
    info = registry.code('999999')
    assert (info.exchange, info.security_class, info.board) == (None, None, None)
    assert info.basis == 'convention'


@pytest.mark.parametrize('call', [
    lambda: mr.scopes('nowhere'), lambda: mr.known_gaps('nowhere'), lambda: mr.tracking_registry('nowhere'),
    lambda: mr.gaps_for('XSHG', 'stock', 'tick_size', '2000-01-01', '2001-01-01', 'nowhere'),
    lambda: mr.coverage('XSHG', 'stock', ['tick_size'], '2000-01-01', '2001-01-01', market_prefix='nowhere'),
    lambda: contract.resolve('tick_size', '2024-06-03', market_prefix='nowhere'),
    lambda: contract.capabilities('nowhere'),
])
def test_unknown_registries_name_the_known_registries(call):
    with pytest.raises(ValueError) as caught:
        call()
    assert all(p in str(caught.value) for p in ('cn', 'hk', 'us'))


@pytest.mark.parametrize('relative', ['markets.yaml','cn/code_allocation.yaml','cn/rules.yaml','cn/scopes.yaml','hk/scopes.yaml','us/scopes.yaml'])
def test_missing_or_unreadable_registry_is_an_error(tmp_path, relative):
    data = tmp_path / 'data'
    shutil.copytree(mr.DATA_DIR, data)
    path = data / relative
    path.unlink()
    with pytest.raises(ValueError, match='known registries'):
        registry._from_yaml(str(data))
    path.mkdir()  # Reliably unreadable as a file, including when tests run with elevated permissions.
    with pytest.raises(ValueError, match='known registries'):
        registry._from_yaml(str(data))


@pytest.mark.parametrize('relative', ['markets.yaml','cn/code_allocation.yaml','cn/rules.yaml','cn/scopes.yaml'])
def test_new_registry_documents_refuse_unknown_top_keys(tmp_path, relative):
    data = tmp_path / 'data'
    shutil.copytree(mr.DATA_DIR, data)
    path = data / relative
    path.write_text(path.read_text() + '\nbogus: true\n')
    with pytest.raises(ValueError, match='unknown top-level'):
        mr._records_from_yaml(str(data))


def test_unknown_context_python_cli_and_mcp(capsys):
    with pytest.raises(ValueError, match='closest known names'):
        contract.resolve('tick_size', '2024-06-03', context={'bogus':1})
    assert contract.main(['tick_size','2024-06-03','stock','--context','bogus=1']) == 2
    assert 'closest known names' in capsys.readouterr().err
    with pytest.raises(mcp_server.ToolFailure, match='closest known names'):
        mcp_server.run_tool('resolve', {'rule':'tick_size','trade_date':'2024-06-03','context':{'bogus':1}})
