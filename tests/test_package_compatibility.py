"""Package compatibility decisions, including release-independent compatibility fixtures."""
import datetime as dt
import importlib.util
import json
import numbers
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zoneinfo import ZoneInfo

import pytest
import marina_rules as data_package
import marina_rules_core as mr
from marina_rules_core import read, adapt, check, contract, diff
from marina_rules_core.cli import main as cli
from marina_rules_core.mcp_server import run_tool, ToolFailure

ROOT = Path(__file__).resolve().parents[1]
GOOD = dict(date='2024-06-14', code='600000', side='buy', price='10', prev_close='10',
            scope='main_board', market='XSHG')


@pytest.mark.parametrize('command', [
    ['-c', 'import marina_rules_core'], ['-c', 'import marina_rules'],
    ['-m', 'marina_rules.cli', 'version'],
])
def test_M1_old_data_new_core(tmp_path, command):
    site = tmp_path / 'site'
    site.mkdir()
    shutil.copytree(ROOT / 'tests/fixtures/old_data_package/marina_rules', site / 'marina_rules')
    shutil.copytree(ROOT / 'src/marina_rules_core', site / 'marina_rules_core')
    # Old forwarding modules remain supported when paired with the current schema-1.3 data.
    shutil.copytree(ROOT / 'data', site / 'marina_rules/data')
    result = subprocess.run([sys.executable, '-B'] + command, cwd=site,
                            env=dict(os.environ, PYTHONPATH=str(site)), capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert not result.stderr
    if '-m' in command:
        assert result.stdout.strip() == mr.citation()


@pytest.mark.parametrize('file', [True, False])
@pytest.mark.parametrize('text', ['0.0.0', '1.1.0', '1.10.999', '01.1.0', '1.01.0', '1.1.00',
    '', None, 1, '1.1', '１.1.0', ' 1.1.0', '1.1.0\r\n', '1.1.0\n', '1.1.0\n\n', '1.1.0rc1'])
def test_M1_S9_independent_parsers_agree(text, file):
    outcomes = []
    for parser in (mr._parse_code_version, data_package._parse_code_version):
        try:
            outcomes.append(('ok', parser(text, file=file)))
        except ImportError as exc:
            outcomes.append(('refused', str(exc)))
    assert outcomes[0] == outcomes[1]
    assert mr._MIN_CODE_PATTERN == data_package._MIN_CODE_PATTERN
    assert data_package._parse_code_version is not mr._parse_code_version


@pytest.mark.parametrize('text', ['1.1.0\r\n', ' 1.1.0\n', '1.1.0\n\n', '01.1.0\n', '1.1.0', '１.1.0\n'])
def test_S9_release_and_runtime_reject_identical_file_grammar(tmp_path, text):
    spec = importlib.util.spec_from_file_location('metadata_r3', ROOT / 'scripts/check_release_metadata.py')
    metadata = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(metadata)
    for name in ('CHANGELOG.md', 'pyproject.toml', 'README.md', 'SKILL.md',
                 'packages/marina-rules/pyproject.toml', 'data/VERSION'):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    (tmp_path / 'data/MIN_CODE_VERSION').write_bytes(text.encode())
    assert any('MIN_CODE_VERSION' in e for e in metadata.check(str(tmp_path), mr.DATA_VERSION,
                                                              mr.__version__, mr.dataset_digest()))
    for module in (mr, data_package):
        with pytest.raises(ImportError):
            module._check_code_version(tmp_path / 'data', mr.__version__)


@pytest.mark.parametrize('code', ['0700 HK', '腾讯', 'X' * 17, 'A\x00B\nC\t', 'A' * 5000, 700, 10**100])
def test_M2_unsupported_codes_are_only_safely_displayed(code):
    out = check.check_rows([dict(GOOD, market='XHKG', scope='hk_stock', code=code)])
    assert out['counts'] == {'MARKET_UNSUPPORTED': 1}
    assert not out['unread_cells'] and out['stamp'] is None
    shown = out['findings'][0]['code']
    assert len(shown) <= 64 and not any(c in shown for c in '\x00\n\t')


@pytest.mark.parametrize('code', [1.5, True, [], object()])
def test_M2_unsupported_code_other_types_are_bad_type(code):
    out = check.check_rows([dict(GOOD, market='XNAS', scope='us_stock', code=code)])
    assert out['counts'] == {'ROW_INVALID': 1}
    assert out['findings'][0]['unread'][0]['reason'] == 'bad_type'


@pytest.mark.parametrize('code', ['', None, ' \t'])
def test_M2_empty_code_keeps_base_missing_behavior(code):
    out = check.check_rows([dict(GOOD, market='XHKG', scope='hk_stock', code=code)])
    assert out['counts'] == {'ROW_INVALID': 1}
    assert not out['unread_cells']
    assert 'code is missing' in out['findings'][0]['detail']


# Every valued option: parser-owned and shared adapter options, both module and dispatch entry points.
REPEATED = []
for option, value in [('--context', 'board=main_board'), ('--min', 'verified'), ('--as-of', '2024-06-14')]:
    for main, args in [(contract.main, ['tick_size', '2024-06-14', 'stock']),
                       (cli, ['query', 'tick_size', '2024-06-14', 'stock'])]:
        REPEATED.append((main, args, option, value))
for option, value in [('--capabilities', 'cn')]:
    REPEATED += [(contract.main, [], option, value), (cli, ['query'], option, value)]
for option, value in [('--band-tolerance-pct', '1'), ('--top-codes', '5')]:
    REPEATED += [(check.main, ['missing.csv'], option, value), (cli, ['check', 'missing.csv'], option, value)]
for option, value in [('--rule', 'tick_size'), ('--scope', 'stock')]:
    REPEATED.append((diff.main, [str(ROOT / 'data'), str(ROOT / 'data')], option, value))
for option, value in [('-o', 'unused.csv'), ('--output', 'unused.csv'), ('--report', 'unused.json')]:
    REPEATED += [(adapt.main, ['missing.csv'], option, value), (cli, ['adapt', 'missing.csv'], option, value)]
for option in adapt.OPTIONS:
    if option in ('--map', '--ignore'):
        continue  # Repeatable mappings and explicit exclusions have separate tests.
    value = {'--side-values': 'buy=B,sell=S', '--date-format': 'iso'}.get(option, 'generic')
    for main, args in [(adapt.main, ['missing.csv']), (check.main, ['missing.csv']),
                       (cli, ['adapt', 'missing.csv']), (cli, ['check', 'missing.csv'])]:
        REPEATED.append((main, args, option, value))


@pytest.mark.parametrize('main,args,option,value', REPEATED)
@pytest.mark.parametrize('equals', [False, True])
def test_M3_every_nonrepeatable_valued_option(main, args, option, value, equals, capsys):
    second = [option + '=' + value] if equals and option.startswith('--') else [option, value]
    assert main(args + [option, value] + second) == 2
    out = capsys.readouterr()
    assert out.out == '' and 'more than once' in out.err


def test_M3_map_preserves_base_combination_and_last_field_wins():
    # N4 supersedes last-wins; distinct fields remain repeatable.
    with pytest.raises(ValueError, match="duplicate"):
        adapt.split_options(['--map', 'code=first', '--map', 'price=cost', '--map=code=last'])
    options, rest = adapt.split_options(['--map', 'code=first', '--map', 'price=cost'])
    assert options == {'map': {'code': 'first', 'price': 'cost'}} and rest == []


@pytest.mark.parametrize('prefix', ['cn', 'CN', 'hk', 'HK', 'Us'])
def test_M4_registry_parity(prefix, capsys):
    canonical = prefix.lower()
    assert mr.scopes(prefix) == mr.scopes(canonical)
    assert contract.capabilities(prefix) == contract.capabilities(canonical)
    assert run_tool('list_scopes', dict(market_prefix=prefix))['market_prefix'] == canonical
    for command in (['capabilities', prefix], ['query', '--capabilities', prefix], ['scopes', prefix]):
        assert cli(command) == 0
        out = json.loads(capsys.readouterr().out)
        assert out


@pytest.mark.parametrize('prefix', ['xx', '', None, 'ＨＫ', 'hk/us'])
def test_M4_unknown_registry_refused(prefix, capsys):
    for fn in (mr.scopes, contract.capabilities):
        with pytest.raises(ValueError):
            fn(prefix)
    with pytest.raises(ToolFailure):
        run_tool('list_scopes', dict(market_prefix=prefix))
    if isinstance(prefix, str):
        for args in (['capabilities', prefix], ['scopes', prefix], ['query', '--capabilities', prefix]):
            assert cli(args) == 2
            out = capsys.readouterr()
            assert not out.out and out.err


class Text(str):
    def _fail(self, *args):
        raise AssertionError('caller string method')
    __str__ = __repr__ = strip = lower = upper = isascii = _fail


@numbers.Integral.register
class Integral:
    def __index__(self):
        return 10


@numbers.Real.register
class Real:
    def __float__(self):
        return 10.0


@numbers.Integral.register
class BrokenIntegral:
    def __index__(self):
        raise RuntimeError('conversion failed')


@numbers.Real.register
class BrokenReal:
    def __float__(self):
        raise TypeError('conversion failed')


@pytest.mark.parametrize('value', [Text('10'), Integral(), Real(), BrokenIntegral(), BrokenReal()])
def test_M5_numeric_protocols_at_arguments_and_cells(value):
    bad = isinstance(value, (BrokenIntegral, BrokenReal))
    for fn in (lambda x: mr.statutory_fee_floor(x, 'sell', '2024-06-14', 'XSHG'),
               lambda x: mr.limit_price(x, 'main_board', '2024-06-14', 'XSHG'),
               lambda x: mr.round_half_up(x)):
        if bad:
            with pytest.raises(ValueError, match='bad_number'):
                fn(value)
        else:
            assert fn(value) == fn(10)
    for name in read.ARGUMENT_RANGES:
        result = read.read_argument_number(value, name)
        assert (isinstance(result, read.Unread) and result.reason == 'bad_number') if bad else result == 10
    for column in read.RANGES:
        result = check.check_rows([dict(GOOD, **{column: value})])
        if bad:
            assert result['counts'] == {'ROW_INVALID': 1}
            assert 'bad_number' in result['unread_cells']
        else:
            assert not result['unread_cells']
    integer = read.read_int(value, 1, 99999)
    if isinstance(value, (Text, Integral)):
        assert integer == 10
    elif isinstance(value, BrokenIntegral):
        assert integer.reason == 'bad_number'
    else:
        assert integer.reason == 'bad_type'


def test_M5_text_subclasses_and_column_names_keep_stamp():
    for fn, args in [(mr.limit_price, [10, 'main_board', '2024-06-14', 'XSHG']),
                     (mr.statutory_fee_components, [10000, 'sell', '2024-06-14', 'XSHG']),
                     (contract.resolve, ['tick_size', '2024-06-14', 'stock', 'XSHG'])]:
        assert fn(*[Text(v) if isinstance(v, str) else v for v in args]) == fn(*args)
    plain = check.check_rows([GOOD])
    subclass = check.check_rows([{Text(k): Text(v) for k, v in GOOD.items()}])
    assert plain == subclass and plain['stamp']
    assert read.read_code(Text('600000')) == '600000'
    assert mr.parse_contract(Text('IF2406'), Text('2024-06-14')) == mr.parse_contract('IF2406', '2024-06-14')


def test_M5_ignored_columns_never_execute_user_code():
    class Ignored:
        def fail(self, *args):
            raise AssertionError('must not inspect')
        __repr__ = __str__ = __eq__ = __bool__ = fail
    for value in (Ignored(), {'nested': Ignored()}, [Ignored()]):
        out = check.check_rows([dict(GOOD, note=value)])
        assert out['counts'] == {'ROW_INVALID': 1} and out['stamp'] is None
        assert out['findings'][0]['unread'][0]['reason'] == 'bad_type'
    # An opaque scalar has a safe raw text spelling; it is never a numeric rule input.
    assert check.check_rows([dict(GOOD, note=float('nan'))]) == check.check_rows([dict(GOOD, note='nan')])


@pytest.mark.parametrize('zone,reason', [(dt.timezone.utc, 'foreign_offset'),
    (ZoneInfo('America/New_York'), 'foreign_offset'), (ZoneInfo('Asia/Tokyo'), 'foreign_offset'),
    (dt.timezone(dt.timedelta(hours=8)), None), (ZoneInfo('Asia/Shanghai'), None), (None, None)])
def test_S6_query_datetime_offsets_and_cell_conversion(zone, reason):
    value = dt.datetime(2024, 6, 14, 20, tzinfo=zone)
    result = read.read_argument_date(value)
    if reason:
        assert result.reason == reason
    else:
        assert result == '2024-06-14'
    expected = value.astimezone(dt.timezone(dt.timedelta(hours=8))).date().isoformat() if zone else '2024-06-14'
    assert read.read_trade_date(value) == expected


def test_S6_custom_timezone_refused_without_call():
    class Zone(dt.tzinfo):
        def utcoffset(self, value):
            raise AssertionError('caller timezone')
    assert read.read_argument_date(dt.datetime(2024, 1, 1, tzinfo=Zone())).reason == 'bad_type'


def test_S7_O14_arithmetic_and_fee_grid_identical_to_base():
    fixture = json.loads((ROOT / 'tests/fixtures/compatibility_base_grid.json').read_text())
    for x, decimals, expected in fixture['rounding']:
        assert mr.round_half_up(x, decimals) == expected
    for args in fixture['fee_args']:
        turnover, side, date, market = args
        if market is None and date < '2015-08-01':
            with pytest.raises(mr.MarketRequired): mr.statutory_fee_components(*args)
            continue  # Open Shanghai/Shenzhen exchanges have par-value versus turnover bases.
        if market is None and '2021-11-15' <= date < '2022-04-29':
            with pytest.raises(mr.MarketRequired): mr.statutory_fee_components(*args)
            continue  # Row 4: distinct exchange transfer rates.
        components = mr.statutory_fee_components(*args)
        expected = []
        for component in components:
            record = next(r for r in mr.records() if r.id == component['record_id'])
            amount = turnover * record.value if component['basis'] == 'turnover' else None
            expected.append(dict(component, rate=record.value, amount=amount))
            assert type(component['amount']) is type(amount)
        assert json.dumps(components) == json.dumps(expected)
        amounts = [c['amount'] for c in expected if c['amount'] is not None]
        floor = amounts[0]
        for amount in amounts[1:]:
            floor += amount
        assert json.dumps(mr.statutory_fee_floor(*args)) == json.dumps(floor)



@pytest.mark.parametrize('market', [None, ''])
def test_S8_required_markets_refused_at_all_required_functions(market):
    import inspect
    for name in mr.__all__:
        fn = getattr(mr, name)
        if not inspect.isfunction(fn):
            continue
        params = inspect.signature(fn).parameters
        if ('market' not in params or params['market'].default is not inspect.Parameter.empty
                or 'None' in str(params['market'].annotation)):
            continue
        valid = dict(scope='stock', rules=['tick_size'], rule='tick_size', date='2024-06-14',
                     start='2024-06-14', end='2024-06-15')
        kwargs = {key: valid[key] for key, p in params.items() if p.default is inspect.Parameter.empty and key != 'market'}
        with pytest.raises(ValueError, match='market'):
            fn(market=market, **kwargs)


@pytest.mark.parametrize('supplied', [{}, {'market': None}, {'market': ''}])
def test_S8_required_market_tool(supplied):
    with pytest.raises(ToolFailure):
        run_tool('coverage', dict(scope='stock', rules=['tick_size'], start='2024-06-14', end='2024-06-15', **supplied))


@pytest.mark.parametrize('error', [TypeError, ValueError, RuntimeError, AssertionError])
def test_S10_internal_reader_errors_propagate(error, monkeypatch):
    def bug(*args, **kwargs):
        raise error('internal bug')
    monkeypatch.setattr(read, '_object_date', bug)
    with pytest.raises(error, match='internal bug'):
        read.read_trade_date(dt.date(2024, 1, 1))


def test_S10_cli_does_not_catch_internal_checker_value_error(monkeypatch):
    def bug(*args, **kwargs):
        raise ValueError('internal bug')
    monkeypatch.setattr(check, 'check_table', bug)
    with pytest.raises(ValueError, match='internal bug'):
        check.main([str(ROOT / 'tests/fixtures/documented/fills.csv')])


@pytest.mark.parametrize('text', [' bogus=1', 'bogus =1', 'bo gus=1', 'bo\tgus=1'])
def test_S13_O17_context_keys_and_day_indexes(text, capsys):
    assert cli(['query', 'tick_size', '2024-06-14', 'stock', '--context', text]) == 2
    out = capsys.readouterr()
    assert not out.out and out.err


def test_S13_unknown_context_key_keeps_base_behavior(capsys):
    with pytest.raises(ValueError, match='closest known names'):
        contract.resolve('tick_size', '2024-06-14', 'stock', 'XSHG', {'bogus': 1})
    with pytest.raises(ToolFailure, match='closest known names'):
        run_tool('resolve', dict(rule='tick_size', trade_date='2024-06-14', scope='stock', market='XSHG', context={'bogus': 1}))
    assert cli(['query', 'tick_size', '2024-06-14', 'stock', 'XSHG', '--context', 'bogus=1']) == 2
    out = capsys.readouterr()
    assert not out.out and 'closest known names' in out.err


def test_O16_empty_keyerror_is_structured_decision(monkeypatch, capsys):
    from marina_rules_core import cli as cli_module
    def missing(*args):
        raise KeyError()
    monkeypatch.setattr(cli_module, 'fees_payload', missing)
    assert cli(['fees', '10', 'buy', '2024-06-14']) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'OUT_OF_COVERAGE'


@pytest.mark.parametrize('error', [TypeError, ValueError, RuntimeError, AssertionError])
def test_S10_numeric_reader_does_not_hide_internal_errors(error, monkeypatch):
    def bug(*args):
        raise error('internal text bug')
    monkeypatch.setattr(read, '_text', bug)
    with pytest.raises(error, match='internal text bug'):
        read.read_decimal('10', 0, 100)


def test_O14_mcp_preserves_float_envelope():
    out = run_tool('statutory_fees', dict(turnover=10000, side='buy', date='2024-06-14', market='XSHG'))
    assert type(out['turnover']) is float
    assert all(type(c['amount']) is float for c in out['components'])


def test_M4_other_prefix_apis_keep_base_unknown_registry_behavior():
    calls = [lambda: mr.known_gaps('nowhere'), lambda: mr.tracking_registry('nowhere'),
             lambda: mr.gaps_for('XSHG', 'stock', 'tick_size', '2024-06-14', '2024-06-15', market_prefix='nowhere'),
             lambda: mr.coverage('XSHG', 'stock', ['tick_size'], '2024-06-14', '2024-06-15', market_prefix='nowhere'),
             lambda: contract.resolve('tick_size', '2024-06-14', 'stock', 'XSHG', market_prefix='nowhere')]
    for call in calls:
        with pytest.raises(ValueError, match='registr'):
            call()


def test_M2_display_truncation_never_merges_distinct_foreign_codes():
    one = dict(GOOD, market='XHKG', scope='hk_stock', code='A' * 5000 + '1')
    two = dict(one, code='A' * 5000 + '2', prev_close='11')
    out = check.check_rows([one, two])
    assert out['counts'] == {'MARKET_UNSUPPORTED': 2}
    assert all(len(f['code']) <= 64 for f in out['findings'])


def test_S8_python_coverage_retains_explicit_nullable_contract():
    assert mr.coverage(None, 'stock', ['transfer_fee_each_side'], '2021-11-15', '2022-04-29')['status'] == 'complete'
    assert mr.coverage(None, 'cffex_if', ['tick_size'], '2024-01-01', '2024-02-01')['status'] != 'complete'



def test_M2_bounded_integer_display_preserves_distinct_code_identity():
    one = dict(GOOD, market='XHKG', scope='hk_stock', code=10**5000)
    two = dict(one, code=10**5000 + 1, prev_close='11')
    out = check.check_rows([one, two])
    assert out['counts'] == {'MARKET_UNSUPPORTED': 2}
    assert all(len(f['code']) <= 64 for f in out['findings'])


@pytest.mark.parametrize('key', ['listing_day_index', 'event_day_index', 'delisting_day_index'])
def test_cli_zero_day_index_preserves_context_free_tick(key, capsys):
    # Instrument-family tick rules do not consume status-day context.
    assert cli(['query', 'tick_size', '2024-06-14', 'stock', '--context', key + '=0']) == 0
    captured = capsys.readouterr()
    assert not captured.err
    out = json.loads(captured.out)
    assert out['status'] == 'DETERMINED' and out['result']['value'] == 0.01
    assert out['required_context'] == out['missing_context'] == out['context_conflicts'] == []
