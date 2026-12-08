"""The complete direct-input grammar, independent of rule selection."""
import csv
import datetime as dt
import io
from dataclasses import FrozenInstanceError
from decimal import Decimal

import pytest

from marina_rules_core.read import (InputUnreadable, Unread, read_bool, read_code, read_context,
                                    read_csv_table, read_decimal, read_enum, read_int, read_market_text,
                                    read_plain_date, read_records, read_side, read_trade_date)

EAST = dt.datetime(2024, 6, 3, 20, 30, tzinfo=dt.timezone(dt.timedelta(hours=-4)))
DEC = lambda x: read_decimal(x, 0, 10**7, True, 'price')
INT = lambda x: read_int(x, 0, 8, 'decimals')
ENUM = lambda x: read_enum(x, {'approval', 'registration'}, 'issue_regime')

ACCEPT = [
    (read_trade_date, '2024-06-03', '2024-06-03'),
    (read_trade_date, ' \t2024-06-03T09:30:00+08:00\t ', '2024-06-03'),
    (read_trade_date, '2024-06-03 23:59:59.123456+0800', '2024-06-03'),
    (read_trade_date, '2024-06-03T00:00+08', '2024-06-03'),
    (read_trade_date, dt.date(2024, 6, 3), '2024-06-03'),
    (read_trade_date, dt.datetime(2024, 6, 3, 23, 59), '2024-06-03'),
    (read_trade_date, EAST, '2024-06-04'),
    (read_plain_date, '20240603', '2024-06-03'),
    (read_plain_date, ' 2024-06-03\t', '2024-06-03'),
    (read_plain_date, dt.date(2024, 6, 3), '2024-06-03'),
    (read_plain_date, dt.datetime(2024, 6, 3), '2024-06-03'),
    (read_plain_date, EAST, '2024-06-04'),
    (DEC, '10.00000000', Decimal('10.00000000')),
    (DEC, 10, Decimal(10)), (DEC, 1e-5, Decimal('0.00001')),
    (DEC, Decimal('1e-20'), Decimal('1e-20')),
    (DEC, '10000000', Decimal(10**7)),
    (read_bool, ' True\t', True), (read_bool, 'FALSE', False),
    (read_bool, True, True), (read_bool, False, False),
    (INT, '0', 0), (INT, 8, 8), (INT, ' 2\t', 2),
    (read_side, 'Sell', 'sell'), (read_side, ' BUY\t', 'buy'),
    (read_code, '600001', '600001'), (read_code, ' xshg.600001 ', 'xshg.600001'),
    (read_code, 600001, '600001'),
    (read_code, 'XSHG:600001', 'XSHG:600001'), (read_code, '600001.XSHG', '600001.XSHG'),
    (read_market_text, ' xshg+xSHe ', 'XSHG+XSHE'),
    (read_market_text, 'unknown', 'UNKNOWN'),
    (ENUM, ' APPROVAL\t', 'approval'),
]

REFUSE = [
    (read_code, ' sh.600001 ', 'exchange_alias_requires_adapter'),
    (read_code, '600001.SH', 'exchange_alias_requires_adapter'),
    (read_trade_date, '2001-01-01junk', 'trailing_text'),
    (read_trade_date, '2024-06-03T25:99:99+08:00', 'bad_time'),
    (read_trade_date, '2024-06-03T09:30:00Z', 'foreign_offset'),
    (read_trade_date, '2024-06-03T09:30-04:00', 'foreign_offset'),
    (read_trade_date, '2024-06-03T09:30+09', 'foreign_offset'),
    (read_trade_date, '2024-06-03 9:30', 'bad_time'),
    (read_trade_date, '2024-06-03T09:30:60', 'bad_time'),
    (read_trade_date, '2024-06-03T09:30:00.1234567', 'bad_time'),
    (read_trade_date, '2024-02-30', 'bad_date'),
    (read_trade_date, '２０２４-06-03', 'non_ascii'),
    (read_trade_date, '2024-06-03\n', 'trailing_text'),
    (read_plain_date, '2001-01-01junk', 'trailing_text'),
    (read_plain_date, '2024-06-03T09:30', 'trailing_text'),
    (read_plain_date, '20240230', 'bad_date'),
    (read_plain_date, '２０２４０６０３', 'non_ascii'),
    (read_plain_date, '20010101junk', 'trailing_text'),
    (read_plain_date, 'not-a-date', 'bad_date'),
    (DEC, '１0', 'non_ascii'), (DEC, True, 'bad_type'),
    (DEC, 1e30, 'out_of_range'), (DEC, Decimal('1e30'), 'out_of_range'),
    (DEC, -1, 'out_of_range'), (DEC, '0', 'out_of_range'),
    (DEC, '10000000.01', 'out_of_range'),
    (DEC, float('nan'), 'bad_number'), (DEC, Decimal('sNaN'), 'bad_number'),
    (DEC, float('inf'), 'bad_number'), (DEC, '1.000000001', 'bad_number'),
    (INT, '２', 'non_ascii'), (INT, True, 'bad_type'),
    (INT, '09', 'bad_integer'), (INT, '+2', 'bad_integer'),
    (INT, 2.0, 'bad_type'), (INT, '1e1', 'bad_integer'),
    (INT, '100000', 'bad_integer'), (INT, -1, 'out_of_range'), (INT, 9, 'out_of_range'),
    (read_bool, '1', 'bad_bool'), (read_bool, '0', 'bad_bool'),
    (read_bool, 'yes', 'bad_bool'), (read_bool, 'y', 'bad_bool'),
    (read_bool, 't', 'bad_bool'), (read_bool, '1.0', 'bad_bool'),
    (read_bool, 1, 'bad_type'), (read_bool, 'ｔｒｕｅ', 'non_ascii'),
    (read_side, 'short', 'bad_side'), (read_side, 'b', 'bad_side'),
    (read_side, '买入', 'non_ascii'),
    (read_code, '６００００１', 'non_ascii'), (read_code, 'X1', 'bad_code'),
    (read_code, 'OTHER600001', 'bad_code'), (read_code, 1, 'bad_code'),
    (read_market_text, 'XSHG+', 'bad_market'),
    (read_market_text, '+XSHG', 'bad_market'),
    (read_market_text, 'XSHG++XSHE', 'bad_market'),
    (read_market_text, 'XSHG+XSHG', 'bad_market'),
    (read_market_text, 'XSHG+xshg', 'bad_market'),
    (read_market_text, 'ＸSHG', 'non_ascii'),
    (ENUM, 'other', 'bad_enum'), (ENUM, '审批', 'non_ascii'),
] + [(DEC, x, 'bad_number') for x in ['1e30', '1e1', '+10', '-5', '10.', '.5', '1,000', '1_000', '010', 'nan', 'inf']]


@pytest.mark.parametrize('reader,raw,want', ACCEPT)
def test_accepted(reader, raw, want):
    assert reader(raw) == want


@pytest.mark.parametrize('reader,raw,reason', REFUSE)
def test_refused(reader, raw, reason):
    value = reader(raw)
    assert isinstance(value, Unread) and value.reason == reason
    if reason == 'bad_type':
        assert value.raw == type(raw).__module__ + '.' + type(raw).__qualname__
    else:
        assert value.raw == repr(raw)[:64]


@pytest.mark.parametrize('reader', [read_trade_date, read_plain_date, DEC, INT, read_bool, read_side,
                                   read_code, read_market_text, ENUM])
@pytest.mark.parametrize('raw', [None, '', ' \t '])
def test_not_given(reader, raw):
    assert reader(raw) is None


def test_frozen_unread():
    u = Unread('price', 'x' * 100, 'bad_number')
    assert len(u.raw) == 64
    with pytest.raises(FrozenInstanceError):
        u.reason = 'different'


@pytest.mark.parametrize('key,raw,want', [('listing_day_index', '20', 20), ('event_day_index', '1', 1),
    ('delisting_day_index', '2', 2), ('st', 'False', False), ('share_reform_completed', True, True),
    ('board', 'STAR', 'star'), ('listing_event', 'RELISTING', 'relisting'),
    ('fund_constituents', 'MIXED', 'mixed')])
def test_context_accepted(key, raw, want):
    assert read_context(key, raw) == want


@pytest.mark.parametrize('key,raw,reason', [('listing_day_index', '２', 'non_ascii'),
    ('listing_day_index', '0', 'out_of_range'), ('event_day_index', '1e1', 'bad_integer'),
    ('delisting_day_index', '-1', 'bad_integer'), ('st', 'yes', 'bad_bool'),
    ('board', 'elsewhere', 'bad_enum'), ('listing_event', 'IPO', 'bad_enum')])
def test_context_refused(key, raw, reason):
    assert read_context(key, raw).reason == reason


@pytest.mark.parametrize('key,hi,open_', [('price', 10**7, True), ('prev_close', 10**7, True),
    ('day_high', 10**7, True), ('day_low', 10**7, True), ('turnover', 10**13, True), ('fee', 10**11, False)])
def test_column_ranges(key, hi, open_):
    assert read_records([{key: hi}])[0][key] == Decimal(hi)
    assert read_records([{key: hi + 1}])[0].unread[0].reason == 'out_of_range'
    zero = read_decimal('0', 0, hi, open_, key)
    assert (isinstance(zero, Unread) and zero.reason == 'out_of_range') if open_ else zero == 0
    assert read_records([{key: '１'}])[0].unread[0].reason == 'non_ascii'


def test_csv_bom_width_size_and_restored_global_limit():
    old = csv.field_size_limit(12)
    try:
        rows = read_csv_table(b'\xef\xbb\xbfcode,price\n600001,10,\n600001\n600001,' + b'x' * 140000 + b'\n600001,10\n')
        assert [r.unread[0].reason for r in rows[:3]] == ['overflow_cell', 'short_row', 'cell_too_long']
        assert rows[1].unread[0].column == 'price'
        assert rows[3]['price'] == 10 and not rows[3].unread
        assert csv.field_size_limit() == 12
    finally:
        csv.field_size_limit(old)


@pytest.mark.parametrize('data', [b'Code, code \n', b'price\n\xff', b'code,price\n600001,"10\n600002,10\n'])
def test_file_errors(data):
    old = csv.field_size_limit()
    with pytest.raises(InputUnreadable):
        read_csv_table(data)
    assert csv.field_size_limit() == old


def test_records_and_dictreader_are_consumed_once():
    class Once:
        def __init__(self):
            self.calls = 0
        def __iter__(self):
            self.calls += 1
            assert self.calls == 1
            yield {'price': '10', None: ['EXTRA']}
    rows = read_records(Once())
    assert rows[0].unread[0].reason == 'overflow_cell'
    rows = read_records(csv.DictReader(io.StringIO('code,price\n600001\n600002,10,EXTRA\n')))
    assert [r.unread[0].reason for r in rows] == ['short_row', 'overflow_cell']


def test_admitted_rows_cannot_be_mutated_behind_the_gate():
    row = read_records([{'price': '10.00'}])[0]
    with pytest.raises(TypeError):
        row['price'] = '1e30'
    with pytest.raises(TypeError):
        row.spelling['price'] = '20.00'
    with pytest.raises(FrozenInstanceError):
        row.unread = ()
    assert read_records([row])[0] is row


def test_documented_ordinary_fund_enum_and_header_normalization():
    assert read_context('fund_type', 'OTHER') == 'other'
    with pytest.raises(InputUnreadable):
        read_csv_table('price,price\u3000\n10,10\n'.encode())
