"""P1b audit regressions and Python / command-line / MCP parity."""
import datetime as dt
import itertools
import json
from pathlib import Path

import pytest

import marina_rules as mr
from marina_rules.cli import main as cli
from marina_rules.contract import resolve
from marina_rules.mcp_server import run_tool, ToolFailure
from marina_rules.read import Unread, read_argument, read_argument_date, require, _cell_reader


def strict_json(text):
    def reject(value):
        raise AssertionError("non-JSON constant " + value)
    return json.loads(text, parse_constant=reject)


@pytest.mark.parametrize('side', [''.join(chars) for word in ('buy', 'sell')
                                 for chars in itertools.product(*[(c, c.upper()) for c in word])])
def test_B_H3_every_ascii_case(side):
    expected = mr.statutory_fee_floor(100000, side.lower(), '2024-06-14', 'XSHG')
    assert mr.statutory_fee_floor(100000, side, '2024-06-14', 'XSHG') == expected


def test_B_H3_short_is_never_buy():
    with pytest.raises(ValueError, match='side: bad_side.*raw='):
        mr.statutory_fee_floor(100000, 'short', '2024-06-14')


@pytest.mark.parametrize('option', ['--require-tracked=true', '--bogus'])
def test_B_H4_ignored_options_are_errors(option, capsys):
    assert cli(['query', 'stamp_duty_sell', '2026-12-08', 'stock', 'XSHG', option]) == 2
    out = capsys.readouterr()
    assert out.out == '' and out.err and 'Traceback' not in out.err


def test_B_H4_as_of_equals_is_honored(capsys):
    args = ['query', 'stamp_duty_sell', '2023-08-28', 'stock', 'XSHG']
    assert cli(args + ['--as-of=2023-08-26']) == 0
    equals = strict_json(capsys.readouterr().out)
    assert equals['status'] == 'NOT_YET_PUBLISHED'
    assert cli(args + ['--as-of', '2023-08-26']) == 0
    assert strict_json(capsys.readouterr().out) == equals


@pytest.mark.parametrize('args', [
    ['query', 'tick_size', '2024-06-14', 'stock', '--context', 'board'],
    ['query', 'tick_size', '2024-06-14', 'stock', '--context'],
    ['query', 'tick_size', '2024-06-14', 'stock', '--min'],
    ['query', 'tick_size', '2024-06-14', 'stock', '--as-of'],
    ['fees', 'words', 'buy', '2024-06-14'],
    ['fees', '10', 'buy', '2024-06-14', 'XSHG', 'extra'],
    ['rules', 'stock', '--intervals=true'], ['schema', '--bogus'],
    ['scopes', 'xx'], ['scopes', 'cn', 'extra'], ['version', '--bogus'],
    ['check', '--list-scopes', '--bogus'], ['adapt', '--list-formats', '--bogus'],
    ['adapt', 'missing.csv', '-o'], ['adapt', 'missing.csv', '--report'],
    ['check', 'missing.csv', '--strict=false'], ['check', 'missing.csv', '--top-codes'],
    ['mcp', '--bogus'], ['help', '--bogus'],
])
def test_B_M1_malformed_command_is_usage_error(args, capsys):
    assert cli(args) == 2
    out = capsys.readouterr()
    assert out.out == '' and out.err and 'Traceback' not in out.err


FEES = [
    (100000, 'sell', '2024-06-14', 'XSHG', True),
    ('100000', 'Sell', '2024-06-14', 'XSHG', True),
    ('10.5', 'BUY', '2024-06-14', 'XSHE', True),
    (100, 'SELL', '2023-08-28', None, True),
    (0, 'sell', '2024-06-14', 'XSHG', True),
    (10**14, 'sell', '2024-06-14', 'XSHG', True),
    (0.00001, 'buy', '2024-06-14', 'XSHG', True),
    *[(n, 'sell', '2024-06-14', 'XSHG', False) for n in
      [-1, float('nan'), float('inf'), float('-inf'), 10**15 + 1, True,
       'NaN', '1e3', '+10', '1_000', '010', '.5', '１０', '']],
    (10, 'short', '2024-06-14', 'XSHG', False),
    (10, '', '2024-06-14', 'XSHG', False),
    (10, 'sell', '20240614', 'XSHG', False),
    (10, 'sell', '2024-06-14T09:30', 'XSHG', True),
    (10, 'sell', '2024-02-30', 'XSHG', False),
    (10, 'sell', '2024-06-14', 'XSHG+', False),
    (10, 'sell', '2024-06-14', 'XSHG+XSHG', False),
    (10, 'sell', '2024-06-14', 'ＸＳＨＧ', False),
]


@pytest.mark.parametrize('amount,side,date,market,ok', FEES)
def test_B_M7_entry_parity_fees(amount, side, date, market, ok, capsys):
    # Numeric float transport uses plain decimal text, as the CLI number grammar requires.
    text = format(amount, 'f') if isinstance(amount, float) else str(amount)
    args = ['fees', text, side, date] + ([] if market is None else [market])
    kw = dict(turnover=amount, side=side, date=date, market=market)
    if ok:
        components = mr.statutory_fee_components(**kw)
        tool = run_tool('statutory_fees', kw)
        assert cli(args) == 0
        output = strict_json(capsys.readouterr().out)
        assert output == tool
        assert output['components'] == components
        assert output['statutory_fee_floor'] == mr.statutory_fee_floor(**kw)
    else:
        with pytest.raises(ValueError):
            mr.statutory_fee_components(**kw)
        with pytest.raises(ToolFailure):
            run_tool('statutory_fees', kw)
        assert cli(args) == 2
        captured = capsys.readouterr()
        assert captured.out == '' and captured.err


@pytest.mark.parametrize('as_of,tracked,ok', [
    (None, False, True), ('2024-06-14', True, True),
    ('2024-06-14junk', False, False), ('20240614', False, False),
    ('2024-06-14', 'false', False), ('2024-06-14', 0, False),
])
def test_entry_parity_query(as_of, tracked, ok, capsys):
    kw = dict(rule='stamp_duty_sell', trade_date='2024-06-14', scope='stock', market='XSHG',
              as_of=as_of, require_tracked=tracked)
    args = ['query', kw['rule'], kw['trade_date'], 'stock', 'XSHG']
    if as_of is not None:
        args += ['--as-of=' + as_of]
    if tracked is True:
        args += ['--require-tracked']
    elif tracked is not False:
        args += ['--require-tracked=' + str(tracked)]
    if ok:
        expected = resolve(**kw)
        assert run_tool('resolve', kw) == dict(expected, citation=mr.citation())
        assert cli(args) == 0
        assert strict_json(capsys.readouterr().out) == expected
    else:
        with pytest.raises(ValueError):
            resolve(**kw)
        with pytest.raises(ToolFailure):
            run_tool('resolve', kw)
        assert cli(args) == 2
        output = capsys.readouterr()
        assert not output.out and output.err


@pytest.mark.parametrize('value', ['2024-06-14 anything', '20240614', None])
def test_argument_dates_never_truncate(value):
    assert isinstance(read_argument_date(value), Unread)
    with pytest.raises(ValueError, match='date: .*raw='):
        mr.rule_at('tick_size', value)


@pytest.mark.parametrize('call', [
    lambda: mr.rule_at('tick_size', '2024-06-14', strict='false'),
    lambda: mr.record_at('tick_size', '2024-06-14', require_tracked=1),
    lambda: mr.limit_price(-1, 'main_board', '2024-06-14'),
    lambda: mr.limit_price(0, 'ipo_main_5d', '2024-06-14'),
    lambda: mr.limit_price(10, 'main_board', '2024-06-14', decimals=True),
    lambda: mr.citation(short='false'),
    lambda: mr.tracked_through('XSHG+'),
    lambda: mr.tick_family('stock', 'XSHG+'),
    lambda: mr.lookup_scope('tick_size', 'stock', 'XSHG+'),
])
def test_public_helpers_read_before_branching(call):
    with pytest.raises(ValueError):
        call()


def test_unread_diagnostic_is_bounded():
    with pytest.raises(ValueError) as error:
        require(read_argument('x' * 10000, 'side'))
    assert 'side: bad_side' in str(error.value)
    assert len(str(error.value).split('raw=')[1]) <= 64


def test_P1a_F_internal_assertion_propagates():
    @_cell_reader('bad_text', 1, 'cell')
    def broken(x, column='cell'):
        raise AssertionError('internal bug')
    with pytest.raises(AssertionError, match='internal bug'):
        broken('x')


def test_P1a_E_fraction_too_long_is_bad_time():
    from marina_rules.read import read_trade_date
    assert read_trade_date('2024-06-14T12:00:00.1234567').reason == 'bad_time'


def test_P1a_B_readable_code_keeps_unsupported_result():
    from marina_rules.check import check_rows
    row = dict(date='2024-06-14', code='600000', side='buy', market='XHKG', scope='hk_stock', price=10, prev_close=10)
    assert check_rows([row])['counts'] == {'MARKET_UNSUPPORTED': 1}


def public_argument_cases():
    import inspect
    bad = {'date': '2024-06-14junk', 'trade_date': '2024-06-14junk', 'as_of': '20240614',
           'start': '20240614', 'end': '20240614', 'market': 'XSHG+',
           'side': 'short', 'strict': 'false', 'require_tracked': 1, 'short': 'false',
           'turnover': float('nan'), 'prev_close': -1, 'x': float('inf'), 'decimals': 13}
    for name in mr.__all__:
        fn = getattr(mr, name)
        if callable(fn) and not inspect.isclass(fn):
            for arg in inspect.signature(fn).parameters:
                if arg in bad:
                    yield name, arg, bad[arg]


@pytest.mark.parametrize('name,arg,value', list(public_argument_cases()))
def test_every_exported_argument_is_read_before_use(name, arg, value):
    import inspect
    fn = getattr(mr, name)
    supplied = {'rule': 'tick_size', 'scope': 'stock', 'market': 'XSHG', 'date': '2024-06-14',
                'trade_date': '2024-06-14', 'start': '2024-06-14', 'end': '2024-06-15',
                'rules': ['tick_size'], 'code': 'au2606', 'contract': 'au2606',
                'selector': {'any': [{'delivery_month': [6]}]},
                'turnover': 100, 'side': 'buy', 'prev_close': 10, 'x': 10}
    kwargs = {p.name: supplied[p.name] for p in inspect.signature(fn).parameters.values()
              if p.default is inspect.Parameter.empty}
    kwargs[arg] = value
    with pytest.raises(ValueError, match=arg):
        fn(**kwargs)


@pytest.mark.parametrize('name', ['strict', 'tick', 'per_row', 'assume_seasoned', 'assume_not_st'])
@pytest.mark.parametrize('value', ['true', 'false', 0, 1, None])
def test_checker_python_flags_are_bool_only(name, value):
    from marina_rules.check import check_rows
    with pytest.raises(ValueError, match=name + ': bad_type'):
        check_rows([], **{name: value})


def test_diff_usage_is_strict_and_unknown_name_filters_refuse(tmp_path, capsys):
    from marina_rules.diff import main
    data = str(Path(__file__).resolve().parents[1] / 'data')
    for args in ([data, data, '--bogus'], [data, data, '--rule'], [data, data, '--json=true']):
        assert main(args) == 2
        out = capsys.readouterr()
        assert not out.out and out.err and 'Traceback' not in out.err
    # An unknown filter is an error, never a misleading empty comparison.
    assert main([data, data, '--rule', 'no_such_rule', '--json']) == 2
    out = capsys.readouterr()
    assert not out.out and 'unknown rule filter' in out.err and 'Traceback' not in out.err


@pytest.mark.parametrize('args', [
    ['query', '--help', '--bogus'], ['query', '--help', '--min'],
    ['query', '--help', '--require-tracked=true'], ['rules', '--help', '--bogus'],
    ['check', '--help', '--bogus'], ['adapt', '--help', '--output'],
])
def test_help_does_not_hide_bad_options(args, capsys):
    assert cli(args) == 2
    captured = capsys.readouterr()
    assert not captured.out and captured.err


def test_decimal_underflow_is_refused():
    from decimal import Decimal
    with pytest.raises(ValueError, match='out_of_range'):
        mr.statutory_fee_floor(Decimal('1e-10000'), 'buy', '2024-06-14')


@pytest.mark.parametrize('arguments', [[], False, 0, ''])
def test_mcp_argument_envelope_is_not_guessed(arguments):
    with pytest.raises(ToolFailure, match='arguments must be an object'):
        run_tool('citation', arguments)


def test_P1a_D_large_mcp_log_names_the_file_checker():
    with pytest.raises(ToolFailure, match='marina-check'):
        run_tool('check_fills', {'rows': [{}] * 501})
