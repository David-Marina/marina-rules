"""Preserve raw cells and refuse unreadable ones safely at the gate."""
import csv
import datetime as dt
import decimal
import io
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from marina_rules_core import adapt
from marina_rules_core.check import check_rows
from marina_rules_core.mcp_server import MAX_NAME_LEN, MAX_ROW_KEYS, check_fills
from marina_rules_core.read import (InputUnreadable, Unread, read_bool, read_code, read_context,
                                    read_csv_table, read_decimal, read_enum, read_int,
                                    read_market_text, read_plain_date, read_records, read_side,
                                    read_trade_date)

ROOT = Path(__file__).resolve().parents[1]
GOOD = dict(date='2024-03-01', code='600000', side='buy', price='10.95', prev_close='10.00',
            scope='', market='XSHG', st='false', listing_day_index='100')


def cli(data, tmp_path, generic=False):
    path = tmp_path / 'fills.csv'
    path.write_bytes(data)
    args = [sys.executable, '-B', '-m', 'marina_rules_core.check', str(path)]
    if generic:
        args += ['--format', 'generic']
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=60,
                          env=dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1'))


# Two files with full-width digits, underscores, an exponent and a sign, kept inline for standalone test runs.
@pytest.mark.parametrize('cells', ['１１.50,1_0.00', '1.15e1,+10'])
@pytest.mark.parametrize('generic', [False, True], ids=['direct', 'generic'])
def test_nonstandard_number_csvs_never_stamp(cells, generic, tmp_path):
    data = ('date,code,side,price,prev_close,scope,market\n'
            '2021-03-01,300001,buy,' + cells + ',chinext,XSHE\n').encode()
    result = cli(data, tmp_path, generic)
    assert result.returncode == 1, result.stderr
    report = json.loads(result.stdout)
    assert report['stamp'] is None and report['counts'] == {'ROW_INVALID': 1}


RAW_CELLS = [(column, value) for column in ('price', 'prev_close', 'day_high', 'day_low')
             for value in ('１１.50', '1_0.00', '1.15e1', '+10', '-10', '010', '.5', '5.', 'yes')]
RAW_CELLS += [(column, value) for column in ('share_reform_completed',)
              for value in ('0', '1', 'yes', '１', '1.00')]
RAW_CELLS += [('event_day_index', v) for v in ('１', '1_0', '1e1', '+10', '010')]
RAW_CELLS += [('listing_event', v) for v in ('0', 'yes', '１')]


@pytest.mark.parametrize('column,value', RAW_CELLS)
@pytest.mark.parametrize('generic', [False, True], ids=['direct', 'generic'])
def test_m1_pass_through_cell_matrix(column, value, generic):
    raw = dict(GOOD, **{column: value})
    direct = check_rows([raw])
    assert direct['stamp'] is None
    assert any(u['column'] == column for u in direct['findings'][0]['unread'])
    if generic:
        rows, _ = adapt.adapt_rows([raw], fmt='generic')
        alias = {'0': 'false', '1': 'true', 'yes': 'true'}
        expected = alias[value] if column == 'share_reform_completed' and value in alias else value
        assert rows.to_records()[0][column] == expected
    elif not generic:
        rows = [raw]
    else:
        raise AssertionError(generic)
    result = check_rows(rows)
    assert result['stamp'] is None
    if generic and column == 'share_reform_completed' and value in alias:
        assert not any(u.column == column for u in rows[0].unread)
    else:
        assert any(u['column'] == column for u in result['findings'][0]['unread'])


class BrokenDisplay:
    def __repr__(self):
        raise RuntimeError('repr failed')

    def __str__(self):
        raise RuntimeError('str failed')


class BrokenZone(dt.tzinfo):
    def utcoffset(self, value):
        raise RuntimeError('offset failed')


class MissingOffset(dt.tzinfo):
    def utcoffset(self, value):
        return None


class BrokenText(str):
    def isascii(self):
        raise RuntimeError('text failed')


HOSTILE = [10**5000, -(10**5000), BrokenDisplay(),
           dt.datetime(2024, 6, 3, tzinfo=BrokenZone()),
           dt.datetime(2024, 6, 3, tzinfo=MissingOffset()),
           b'10', {'nested': [BrokenDisplay(), 10**5000]}, decimal.Decimal('sNaN'), BrokenText('10')]
HOSTILE_IDS = ['huge-int', 'huge-negative-int', 'broken-display', 'broken-zone', 'missing-offset',
               'bytes', 'nested', 'snan', 'broken-text']
CELL_READERS = [read_trade_date, read_plain_date, read_code, read_bool, read_side, read_market_text,
                lambda x: read_decimal(x, 0, 10**7), lambda x: read_int(x, 0, 8),
                lambda x: read_enum(x, {'approval'}), lambda x: read_context('listing_day_index', x),
                lambda x: read_context('share_reform_completed', x), lambda x: read_context('issue_regime', x)]


@pytest.mark.parametrize('value', HOSTILE, ids=HOSTILE_IDS)
def test_m2_o1_hostile_values_never_raise_from_any_reader(value):
    for reader in CELL_READERS:
        result = reader(value)
        if isinstance(value, str):
            assert result == reader(str.__str__(value))
        else:
            assert isinstance(result, Unread), reader
            assert isinstance(result.raw, str) and len(result.raw) <= 64
    for column in ('date', 'list_date', 'code', 'side', 'market', 'price', 'prev_close', 'fee', 'turnover',
                   'day_high', 'day_low', 'decimals', 'scope', 'st', 'listing_day_index', 'issue_regime'):
        result = check_rows([dict(GOOD, **{column: value})])
        if isinstance(value, str):
            assert result == check_rows([dict(GOOD, **{column: str.__str__(value)})])
        else:
            assert result['counts'] == {'ROW_INVALID': 1}, column
            assert result['stamp'] is None


@pytest.mark.parametrize('column', ['note', 'row_error', 'price', 'listing_day_index'])
@pytest.mark.parametrize('value', [10**5000, BrokenDisplay(), {'x': [BrokenDisplay()]}, decimal.Decimal('sNaN')],
                         ids=['huge-int', 'broken-display', 'nested', 'snan'])
def test_m2_free_text_and_numeric_diagnostics_never_raise(column, value):
    report = check_rows([dict(GOOD, **{column: value})])
    assert report['counts'] == {'ROW_INVALID': 1} and report['stamp'] is None
    json.dumps(report)


def test_m2_huge_integer_has_bounded_raw_and_range_reason():
    for result in (read_decimal(10**5000, 0, 10**7), read_int(10**5000, 0, 8)):
        assert result.reason == 'out_of_range'
        assert result.raw == '<int with more than 64 digits>'
    assert len(Unread('price', 10**64 - 1, 'out_of_range').raw) == 64


def test_m2_admitted_numeric_subclasses_have_no_caller_methods():
    class UncomparableInt(int):
        def __ne__(self, other):
            raise RuntimeError('user comparison')

    class UncomparableDecimal(decimal.Decimal):
        def __ne__(self, other):
            raise RuntimeError('user comparison')

    assert type(read_int(UncomparableInt(100), 1, 99999)) is int
    assert type(read_decimal(UncomparableDecimal('10.95'), 0, 10**7)) is decimal.Decimal
    row = dict(GOOD, listing_day_index=UncomparableInt(100),
               price=UncomparableDecimal('10.95'))
    assert check_rows([row]) == check_rows([dict(GOOD, listing_day_index=100, price='10.95')])


@pytest.mark.parametrize('zone', [BrokenZone(), MissingOffset()])
def test_o1_invalid_tzinfo_is_bad_date(zone):
    value = dt.datetime(2024, 6, 3, tzinfo=zone)
    assert read_trade_date(value).reason == read_plain_date(value).reason == 'bad_date'


@pytest.mark.parametrize('value', [100000, 600000, 999999])
def test_s1_six_digit_integer_codes(value):
    assert read_code(value) == str(value)
    assert check_rows([dict(GOOD, code=value)]) == check_rows([dict(GOOD, code=str(value))])
    assert check_fills([dict(GOOD, code=value)]) == check_rows([dict(GOOD, code=value)])


@pytest.mark.parametrize('value', [1, 99999, 1000000, -600000, True, 600000.0])
def test_s1_integer_codes_do_not_invent_leading_zeros(value):
    expected = 'bad_type' if type(value) in (bool, float) else 'bad_code'
    assert read_code(value).reason == expected


@pytest.mark.parametrize('market,scope,code', [('XHKG', 'hk_stock', '0700'), ('', 'hk_etf', '2800'),
                                             ('XNAS', 'us_stock', 'AAPL'), ('', 'us_etf', 'SPY'),
                                             ('XNYS', 'stock', 'IBM'), ('XNYS+XNAS', 'stock', 'AAPL')])
def test_s2_unsupported_market_does_not_parse_code(market, scope, code):
    # Put code first to ensure parsing does not depend on mapping insertion order.
    row = dict(code=code, **{k: v for k, v in GOOD.items() if k != 'code'})
    row.update(market=market, scope=scope)
    result = check_rows([row])
    assert result['counts'] == {'MARKET_UNSUPPORTED': 1}
    assert result['unread_cells'] == {} and result['stamp'] is None
    assert result['findings'][0]['code'] == code


@pytest.mark.parametrize('row,message', [
    ({**GOOD, **{'k%d' % i: '' for i in range(5000)}}, 'more than'),
    ({**GOOD, 'k' * 10000: ''}, 'longer than'),
    ({**GOOD, 1: ''}, 'non-empty string'),
    ([], 'not an object'),
], ids=['5000-keys', '10000-char-key', 'numeric-key', 'not-object'])
def test_s3_mcp_envelope_limits(row, message):
    with pytest.raises(ValueError, match=message):
        check_fills([row])


def test_s3_mcp_envelope_boundary_and_cells():
    row = dict(GOOD)
    row.update({'k%d' % i: '' for i in range(MAX_ROW_KEYS - len(row))})
    assert check_fills([row])['stamp']
    assert check_fills([{**GOOD, 'k' * MAX_NAME_LEN: ''}])['stamp']
    assert check_fills([dict(GOOD, price='1e1')])['unread_cells']['bad_number']['rows'] == 1
    # an empty or blank column name is not an envelope error: its cell follows the row rule of check_rows
    assert check_fills([{**GOOD, '': ''}])['stamp'] and check_fills([{**GOOD, ' \t': ''}])['stamp']
    assert check_fills([{**GOOD, ' \t': 'X'}])['stamp'] is None


def table_with_empty_headers(cells=',,'):
    return (','.join(GOOD) + ',,\n' + ','.join(GOOD.values()) + cells + '\n').encode()


def test_s4_empty_headers_are_dropped_and_cli_stamps(tmp_path):
    data = table_with_empty_headers()
    result = check_rows(read_csv_table(data))
    assert result == check_rows([GOOD]) and result['stamp']
    assert '' not in read_csv_table(data)[0]
    process = cli(data, tmp_path)
    assert process.returncode == 0 and json.loads(process.stdout) == result


@pytest.mark.parametrize('tail', [',hidden,', ',,hidden', ',hidden,other', ', ,'])
def test_s4_every_unnamed_cell_is_checked(tail):
    data = table_with_empty_headers(tail)
    table = read_csv_table(data)
    assert table == read_records(csv.DictReader(io.StringIO(data.decode())))
    result = check_rows(table)
    assert result['counts'] == {'ROW_INVALID': 1} and result['stamp'] is None
    assert all(u['column'] == '<unnamed>' and u['reason'] == 'unnamed_column'
               for u in result['findings'][0]['unread'])


def test_s4_duplicate_named_headers_still_name_the_error(tmp_path):
    data = b'date,DATE,price, Price ,,\n'
    with pytest.raises(InputUnreadable, match=r'\(date, price\)'):
        read_csv_table(data)
    result = cli(data, tmp_path)
    assert result.returncode == 2 and '(date, price)' in result.stderr and not result.stdout


@pytest.mark.parametrize('options', [{'restkey': 'extra'}, {'restkey': ''}, {'restval': ''},
                                    {'restval': '0'}, {'restkey': 'extra', 'restval': ''}])
def test_s5_custom_dictreader_envelope_refused(options):
    reader = csv.DictReader(io.StringIO(table_with_empty_headers().decode()), **options)
    with pytest.raises(ValueError, match='pass a DictReader with the default restkey/restval, or the path / bytes'):
        check_rows(reader)


def test_o2_caller_decimal_context_cannot_change_report():
    rows = [dict(GOOD, fee='5.1', turnover='10950')]
    expected = check_rows(rows, per_row=True)
    assert expected['stamp']
    with decimal.localcontext() as context:
        context.prec = 3
        assert check_rows(rows, per_row=True) == expected
        assert context.prec == 3
        context.rounding = decimal.ROUND_DOWN
        context.Emin, context.Emax = -2, 2
        context.traps[decimal.Inexact] = True
        context.traps[decimal.Rounded] = True
        context.traps[decimal.InvalidOperation] = False
        before = context.copy()
        assert check_rows(rows, per_row=True) == expected
        assert context.flags == before.flags and context.traps == before.traps
        assert context.rounding == before.rounding and context.Emax == before.Emax


@pytest.mark.parametrize('suffix,reason', [('+08:00\n', 'trailing_text'), ('+0800junk', 'trailing_text'),
                                        ('+08\0', 'trailing_text'), ('-04:00junk', 'foreign_offset'),
                                        ('+09:00\n', 'foreign_offset'), ('Z\n', 'foreign_offset')])
def test_o3_offset_refusal_order(suffix, reason):
    assert read_trade_date('2024-06-03T09:30:00' + suffix).reason == reason
    assert read_trade_date('2024-06-03T25:30:00' + suffix).reason == 'bad_time'


@pytest.mark.parametrize('value', ['2024-02-30junk', '20240230junk', '2024-13-01T09:30', '2024-0203'])
def test_o3_invalid_calendar_precedes_trailing_text(value):
    assert read_plain_date(value).reason == 'bad_date'


def test_o6_chinese_readme_heading_spacing():
    text = (ROOT / 'README.zh-CN.md').read_text()
    assert '## 写死今天的规则，旧成交会算错\n\n[`examples/' in text
