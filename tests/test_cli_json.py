"""Explicit CLI JSON contract, without patching print, subprocesses or other tests."""
import json
from pathlib import Path

import pytest

from marina_rules_core import cli, contract, diff

ROOT = Path(__file__).resolve().parents[1]
FILL = str(ROOT / 'tests/fixtures/documented/fills.csv')
QUERY = ['query', 'stamp_duty_sell', '2024-06-14', 'stock', 'XSHG']
CASES = [
    (cli.main, QUERY, 0),
    (cli.main, QUERY + ['--as-of=2023-08-26'], 0),
    (cli.main, ['query', 'missing_rule', '2024-06-14', 'stock'], 0),
    (cli.main, ['query', 'price_limit_pct', '2024-06-14', 'main_board'], 0),
    (cli.main, QUERY + ['--min'], 2),
    (cli.main, QUERY + ['--bogus'], 2),
    (cli.main, QUERY + ['--context', 'board'], 2),
    (cli.main, QUERY + ['--require-tracked=true'], 2),
    (cli.main, ['fees', '10000', 'SELL', '2024-06-14', 'XSHG'], 0),
    (cli.main, ['fees', '10000', 'buy', '1900-01-01', 'XSHG'], 0),
    *[(cli.main, ['fees', amount, 'sell', '2024-06-14', 'XSHG'], 2)
      for amount in ['nan', 'NaN', 'inf', '-inf', 'Infinity', '-1', 'words', '1e3', '１０']],
    (cli.main, ['fees', '0', 'sell', '2024-06-14', 'XSHG'], 0),
    (cli.main, ['fees', '10', 'short', '2024-06-14'], 2),
    (cli.main, ['rules', 'stock'], 0),
    (cli.main, ['rules', 'stock', '--intervals'], 0),
    (cli.main, ['rules', 'no_such_scope'], 2),
    (cli.main, ['rules', 'stock', '--intervals=true'], 2),
    (cli.main, ['scopes', 'cn'], 0),
    (cli.main, ['scopes', 'hk'], 0),
    (cli.main, ['scopes', 'xx'], 2),
    (cli.main, ['capabilities', 'cn'], 0),
    (cli.main, ['capabilities', 'nowhere'], 2),
    (cli.main, ['capabilities', '--bogus'], 2),
    (cli.main, ['schema'], 0),
    (cli.main, ['schema', '--bogus'], 2),
    (cli.main, ['check', FILL], 0),
    (cli.main, ['check', FILL, '--rows'], 0),
    (cli.main, ['check', FILL, '--strict=false'], 2),
    (cli.main, ['check', FILL, '--band-tolerance-pct', 'nan'], 2),
    (contract.main, ['--schema'], 0),
    (contract.main, ['--schema', '--bogus'], 2),
    (contract.main, ['--capabilities', 'us'], 0),
    (contract.main, ['--capabilities', 'xx'], 2),
    (contract.main, ['--capabilities', 'xx', '--bogus'], 2),
    (diff.main, [str(ROOT / 'data'), str(ROOT / 'data'), '--json'], 0),
    (diff.main, [str(ROOT / 'data'), str(ROOT / 'data'), '--json=true'], 2),
]


def strict_json(text):
    def reject(token):
        raise AssertionError('non-JSON constant: ' + token)
    return json.loads(text, parse_constant=reject)


@pytest.mark.parametrize('main,args,status', CASES)
def test_cli_json(main, args, status, capsys):
    assert main(args) == status
    output = capsys.readouterr()
    if status == 2:
        assert output.out == '' and output.err and 'Traceback' not in output.err
    else:
        assert isinstance(strict_json(output.out), (dict, list))
        assert not output.err


def test_cli_checker_findings_are_strict_json(tmp_path, capsys):
    path = tmp_path / 'invalid.csv'
    path.write_text('date,code,side,price,prev_close,scope,market\n'
                    '2024-06-14,600000,buy,nan,10,main_board,XSHG\n')
    assert cli.main(['check', str(path)]) == 1
    output = capsys.readouterr()
    assert strict_json(output.out)['counts'] == {'ROW_INVALID': 1}
    assert not output.err


def test_adapter_report_is_strict_json(capsys):
    # Adapt's stdout is CSV; its report is the remaining JSON-producing CLI path.
    assert cli.main(['adapt', FILL, '--format', 'generic']) == 0
    output = capsys.readouterr()
    assert output.out.startswith('date,code,side,')
    assert isinstance(strict_json(output.err), dict)
