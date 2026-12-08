"""Maintainer round-two rulings: complete dates, safe types and preserved registry semantics."""
import datetime as dt
from decimal import Decimal

import pytest
import marina_rules_core as mr
from marina_rules_core import read
from marina_rules_core.check import check_rows
from marina_rules_core.cli import main as cli, scopes_payload
from marina_rules_core.contract import resolve, capabilities
from marina_rules_core.mcp_server import run_tool, ToolFailure

GOOD = dict(date='2024-06-14', code='600000', side='buy', price=10, prev_close=10,
            scope='main_board', market='XSHG')
BAD_DATES = ['2020-01-02junk', '2020-01-02T25:00:00', '2020-01-02T09:30:00Z',
             '2020-01-02 09:30:00+09:00', '2020-01-02\x00']


@pytest.mark.parametrize('date', BAD_DATES)
def test_R1_all_entry_points_read_entire_date(date, capsys):
    kw = dict(rule='stamp_duty_sell', trade_date=date, scope='stock', market='XSHG')
    with pytest.raises(ValueError):
        resolve(**kw)
    with pytest.raises(ToolFailure):
        run_tool('resolve', kw)
    assert cli(['query', 'stamp_duty_sell', date, 'stock', 'XSHG']) == 2
    output = capsys.readouterr()
    assert not output.out and output.err
    for name in ('date', 'trade_date', 'as_of', 'start', 'end'):
        assert read.read_argument(date, name) == read.read_trade_date(date, name)


@pytest.mark.parametrize('text', ['2020-01-02', ' 2020-01-02\t', '2020-01-02T09:30',
    '2020-01-02 09:30:00', '2020-01-02T09:30:00.123456+08:00',
    '2020-01-02T09:30+0800', '2020-01-02T09:30+08'])
def test_R1_valid_timestamp_parity(text, capsys):
    import json
    expected = resolve('stamp_duty_sell', '2020-01-02', 'stock', 'XSHG')
    actual = resolve('stamp_duty_sell', text, 'stock', 'XSHG')
    assert actual == expected
    assert run_tool('resolve', dict(rule='stamp_duty_sell', trade_date=text, scope='stock', market='XSHG')) == dict(expected, citation=mr.citation())
    assert cli(['query', 'stamp_duty_sell', text, 'stock', 'XSHG']) == 0
    assert json.loads(capsys.readouterr().out) == expected
    for name in ('date', 'trade_date', 'as_of', 'start', 'end'):
        assert read.read_argument(text, name) == '2020-01-02'


def test_R1_date_subclasses_use_base_fields():
    class Day(dt.date):
        def __str__(self):
            raise AssertionError('caller str')
        def isoformat(self):
            raise AssertionError('caller isoformat')
    class Stamp(dt.datetime):
        def __str__(self):
            raise AssertionError('caller str')
        def date(self):
            raise AssertionError('caller date')
        def astimezone(self, zone):
            raise AssertionError('caller conversion')
    values = [Day(2020, 1, 2), Stamp(2020, 1, 2, 9, 30),
              Stamp(2020, 1, 2, 9, 30, tzinfo=dt.timezone(dt.timedelta(hours=8)))]
    for value in values:
        assert read.read_argument_date(value) == '2020-01-02'
        assert mr.rule_at('price_limit_pct', value, 'chinext', 'XSHE') == 0.1


@pytest.mark.parametrize('code', ['00700', 'AAPL', 700, -1, 'A-B.C', 'X' * 16])
def test_R2_generic_code_shape_keeps_unsupported(code):
    out = check_rows([dict(GOOD, market='XHKG', scope='hk_stock', code=code)])
    assert out['counts'] == {'MARKET_UNSUPPORTED': 1} and not out['unread_cells']
    assert out['stamp'] is None


@pytest.mark.parametrize('code,reason', [('', 'bad_code'), (None, 'bad_code'), ('A B', 'bad_code'),
    (' AAPL', 'bad_code'), ('AAPL\t', 'bad_code'), ('A\x00', 'bad_code'), ('A\x7f', 'bad_code'),
    ('A\n', 'bad_code'), ('Ａ', 'non_ascii'), ('A' * 17, 'bad_code'), (10**64, 'bad_code'),
    (True, 'bad_type'), (1.5, 'bad_type'), ([], 'bad_type'), ({}, 'bad_type')])
def test_R2_generic_code_shape_violations(code, reason):
    out = check_rows([dict(GOOD, market='XHKG', scope='hk_stock', code=code)])
    assert out['stamp'] is None
    if code is None or code == '':
        assert out['counts'] == {'ROW_INVALID': 1}
        assert 'code is missing' in out['findings'][0]['detail']
    elif isinstance(code, (str, int)) and not isinstance(code, bool):
        assert out['counts'] == {'MARKET_UNSUPPORTED': 1}
    else:
        assert out['counts'] == {'ROW_INVALID': 1}
        assert out['findings'][0]['unread'][0]['reason'] == 'bad_type'


def test_R3_unknown_type_never_runs_caller_code():
    calls = []
    class Unknown:
        def __str__(self):
            calls.append('str')
            raise AssertionError('caller')
        __repr__ = __str__
        def __format__(self, spec):
            return self.__str__()
        def __eq__(self, other):
            return self.__str__()
    value = Unknown()
    for fn in (read.read_trade_date, read.read_plain_date, read.read_code, read.read_side,
               read.read_bool, read.read_market_text, read.read_argument_date, read.read_argument_bool,
               lambda x: read.read_decimal(x, 0, 100), lambda x: read.read_int(x, 0, 100),
               lambda x: read.read_enum(x, ('one',)), lambda x: read.read_context('st', x)):
        out = fn(value)
        assert out.reason == 'bad_type'
        assert out.raw == (Unknown.__module__ + '.' + Unknown.__qualname__)[:64]
    for value in (value, {'nested': [value]}):
        out = check_rows([dict(GOOD, note=value)])
        assert out['counts'] == {'ROW_INVALID': 1} and out['stamp'] is None
        assert out['findings'][0]['unread'][0]['reason'] == 'bad_type'
    assert calls == []


def test_R3_numeric_subclass_display_and_comparisons_are_not_called():
    def hostile(*args):
        raise AssertionError('caller code')
    class Integer(int):
        __str__ = __repr__ = __int__ = __gt__ = __lt__ = __eq__ = hostile
    class Number(float):
        __str__ = __repr__ = __float__ = __gt__ = __lt__ = __eq__ = hostile
    class Fixed(Decimal):
        __str__ = __repr__ = __gt__ = __lt__ = __eq__ = hostile
    for value, base in ((Integer(10), 10), (Number(10), 10.0), (Fixed(10), Decimal(10))):
        assert read.read_decimal(value, 0, 100) == Decimal(10)
        assert check_rows([dict(GOOD, price=value)]) == check_rows([dict(GOOD, price=base)])


@pytest.mark.parametrize('error', [AssertionError, RuntimeError])
def test_R3_injected_reader_bug_propagates(error, monkeypatch):
    def broken(*args, **kwargs):
        raise error('internal bug')
    monkeypatch.setattr(read, 'read_trade_date', broken)
    with pytest.raises(error, match='internal bug'):
        check_rows([GOOD])


@pytest.mark.parametrize('prefix', ['samples', 'nowhere'])
def test_R6_registry_results_remain_empty(prefix):
    with pytest.raises(ValueError, match='unknown_registry'):
        mr.scopes(prefix)
    for fn in (mr.known_gaps, mr.tracking_registry):
        with pytest.raises(ValueError, match='registr'): fn(prefix)
    for fn in (scopes_payload, capabilities):
        with pytest.raises(ValueError, match='unknown_registry'):
            fn(prefix)
