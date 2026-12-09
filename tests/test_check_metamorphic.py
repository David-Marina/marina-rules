"""Adversarial input cannot acquire or retain a stamp through partial reading."""
import csv
import datetime as dt
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from decimal import Decimal, InvalidOperation

import pytest

from marina_rules_core import adapt
from marina_rules_core.check import check_rows, main
from marina_rules_core.mcp_server import check_fills
from marina_rules_core.read import InputUnreadable, read_csv_table, read_records
from test_check_stamp_boundary import BASE
from test_declared_facts import MAIN

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / 'tests' / 'fixtures' / 'repro'
GOOD = dict(BASE, st='false', list_date='2001-01-01')
LOGS = [[GOOD], [dict(MAIN, st='false', list_date='2001-01-01')],
        [GOOD, dict(GOOD, date='2024-06-17', code='600002', price='10.10')],
        [dict(GOOD, scope='main_board', market='XSHG', board='main_board', st_status='false', listing_day_index='500')]]


def csv_bytes(rows):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def cli(data, tmp_path):
    path = tmp_path / 'fills.csv'
    path.write_bytes(data)
    env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
    p = subprocess.run([sys.executable, '-B', '-m', 'marina_rules_core.check', str(path)],
                       cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert 'Traceback' not in p.stderr
    return p


MUTATIONS = [('date', '2024-06-14junk'), ('date', '2024-06-14\0'),
             ('date', '2024-06-14\n2024-06-15,600001,buy,20,10'),
             ('list_date', '2001-01-01junk'), ('list_date', '2001-01-01\0'),
             ('list_date', '2001-01-01\n2024-06-15,600001,buy,20,10'),
             ('date', '２０２４-06-14'), ('code', '６００００１'), ('price', '１0'),
             ('price', '1e1'), ('price', '-10'), ('price', '+10'), ('price', '1,000'),
             ('price', '1' * 140000)]


@pytest.mark.parametrize('rows', LOGS)
@pytest.mark.parametrize('key,value', MUTATIONS)
def test_mutations_never_silently_change_a_verified_log(rows, key, value):
    before = check_rows(rows)
    assert before['stamp_kind'] == ('verified' if 'listing_day_index' in rows[0] else 'as_inferred')
    changed = [dict(r) for r in rows]
    changed[0][key] = value
    if '\x00' in value:
        with pytest.raises(ValueError, match='CSV contains NUL byte'):
            read_csv_table(csv_bytes(changed))
        assert check_rows(changed)['stamp'] is None
        return
    after = check_rows(read_csv_table(csv_bytes(changed)))
    assert after == before or after['stamp'] is None
    assert after['unread_cells'] and after['stamp_kind'] is None and not after['rules_verified']


@pytest.mark.parametrize('rows', LOGS)
def test_canonical_whitespace_case_and_order(rows):
    before = check_rows(rows)
    for changed in ([{k: v + ' \t' for k, v in r.items()} for r in rows],
                    [dict(r, side=' \t' + r['side'].upper() + ' ') for r in rows],
                    [dict(r, market=' ' + r['market'].lower() + '\t') for r in rows]):
        assert check_rows(changed) == before
    after = check_rows(list(reversed(rows)))
    assert after['findings'] == before['findings']
    if len(rows) > 1:
        assert after['stamp'] != before['stamp']  # CANON_VERSION 2/3 is explicitly order-sensitive.


def test_swapping_rows_preserves_the_findings_set():
    rows = [dict(GOOD, price='12'), dict(GOOD, date='2024-06-17', price='8')]
    fields = lambda report: {(f['code'], f['date'], f['check'], f['detail']) for f in report['findings']}
    assert fields(check_rows(rows)) == fields(check_rows(rows[::-1]))


@pytest.mark.parametrize('mutation', ['extra', 'drop', 'quote', 'header', 'zero'])
def test_file_mutations(mutation, tmp_path):
    data = csv_bytes([GOOD, dict(GOOD, date='2024-06-17')])
    lines = data.splitlines(keepends=True)
    if mutation == 'extra':
        lines[1] = lines[1].rstrip(b'\n') + b',EXTRA\n'
    elif mutation == 'drop':
        lines[1] = lines[1].rsplit(b',', 1)[0] + b'\n'
    elif mutation == 'quote':
        lines[1] = lines[1].replace(b'2001-01-01', b'"2001-01-01')
    elif mutation == 'header':
        lines = lines[:1]
    elif mutation == 'zero':
        lines = []
    else:
        raise AssertionError(mutation)
    p = cli(b''.join(lines), tmp_path)
    if mutation == 'quote':
        assert p.returncode == 2 and not p.stdout
    elif mutation in ('extra', 'drop', 'header', 'zero'):
        out = json.loads(p.stdout)
        assert p.returncode == 1 and out['stamp'] is None
    else:
        raise AssertionError(mutation)


PARITY = [None, ('date', '2024-02-30'), ('date', '2024-06-14T25:99:99+08:00'),
          ('date', '2024-06-14T09:30Z'), ('date', '2024-06-14junk'),
          ('list_date', '2001-01-01junk'), ('price', '１0'), ('price', '1e30'),
          ('price', '10000001'), ('st', 'yes'), ('decimals', '+2'), ('decimals', '9'),
          ('side', 'short'), ('code', 'X1'), ('market', 'XSHG+'), ('board', 'elsewhere'),
          ('price', 'x' * 140000), ('empty', '')]


@pytest.mark.parametrize('change', PARITY)
def test_python_cli_mcp_field_for_field_parity(change, tmp_path):
    rows = [dict(GOOD)]
    if change is not None:
        key, value = change
        if key == 'empty':
            rows = []
        elif key != 'empty':
            rows[0][key] = value
        else:
            raise AssertionError(key)
    data = csv_bytes(rows) if rows else b'date,code,side,price,prev_close\n'
    direct = check_rows(iter(rows))
    assert direct == check_fills(rows)
    p = cli(data, tmp_path)
    assert json.loads(p.stdout) == direct
    assert p.returncode == (0 if direct['clean'] else 1)


@pytest.mark.parametrize('empty', [b'', b'date,code,side,price,prev_close\n'])
def test_external_2_zero_fills(empty, tmp_path):
    out = check_rows([])
    assert out == check_rows(read_csv_table(empty)) == check_fills([])
    assert out['rows'] == 0 and not out['clean'] and out['counts'] == {'NO_FILLS': 1}
    assert out['stamp'] is None and out['stamp_kind'] is None and not out['rules_verified']
    assert json.loads(cli(empty, tmp_path).stdout) == out


def test_external_4_invalid_and_valid_time():
    timed = check_rows([dict(GOOD, date='2024-06-14T09:30:00+08:00')])
    assert timed['findings'] == check_rows([GOOD])['findings']
    assert timed['stamp'] != check_rows([GOOD])['stamp']
    out = check_rows([dict(GOOD, date='2024-06-14T25:99:99+08:00')])
    assert out['unread_cells'] == {'bad_time': {'rows': 1, 'first_rows': [1]}}


def test_external_5_overflow_and_dictreader():
    data = csv_bytes([GOOD]).rstrip(b'\n') + b',EXTRA\n'
    reader = csv.DictReader(io.StringIO(data.decode()))
    out = check_rows(reader)
    assert out == check_rows(read_csv_table(data))
    assert out['unread_cells'] == {'overflow_cell': {'rows': 1, 'first_rows': [1]}}
    assert out['findings'][0]['unread'][0]['column'] == '<overflow>'


@pytest.mark.parametrize('price,reason', [('1e30', 'bad_number'), (1e30, 'out_of_range'),
                                       (Decimal('1e30'), 'out_of_range')])
def test_external_6_extreme_number_keeps_other_rows(price, reason):
    out = check_rows([dict(GOOD, price=price), GOOD], per_row=True)
    assert out['counts'] == {'ROW_INVALID': 1} and out['unread_cells'][reason]['rows'] == 1
    assert out['row_status'][1]['status'] == 'ok' and out['tick_check']['rows_checked'] == 1


@pytest.mark.parametrize('name', ['f6b_listdate_tail.csv', 'f6_unterminated_quote.csv'])
def test_audit_A_H2(name, tmp_path):
    data = (REF / name).read_bytes()
    p = cli(data, tmp_path)
    if name == 'f6_unterminated_quote.csv':
        assert p.returncode == 2 and not p.stdout
        # A pre-existing non-strict DictReader may swallow following rows; the cell is still refused.
        out = check_rows(csv.DictReader(io.StringIO(data.decode())))
        assert out['stamp'] is None and 'trailing_text' in out['unread_cells']
    elif name == 'f6b_listdate_tail.csv':
        assert p.returncode == 1 and json.loads(p.stdout)['stamp'] is None
    else:
        raise AssertionError(name)


@pytest.mark.parametrize('name', ['f7_fullwidth_fund.csv', 'f7_fullwidth_sameday.csv'])
def test_audit_A_H3(name):
    out = check_rows(read_csv_table(REF / name))
    assert out['stamp'] is None and out['unread_cells']['non_ascii']['rows'] == 1
    assert out['findings'][0]['unread'][0]['column'] == 'code'


def test_audit_A_H4_adapter_aware_date():
    moment = dt.datetime(2007, 5, 29, 21, 31, tzinfo=dt.timezone(dt.timedelta(hours=-4)))
    rows, _ = adapt.adapt_rows([dict(GOOD, date=moment)])
    assert rows[0]['date'] == '2007-05-30T09:31:00.000000+08:00'
    assert adapt.to_iso(moment) == '2007-05-30'


def test_audit_A_H5_all_fill_and_joined_columns():
    fills = [dict(GOOD) for _ in range(51)]
    fills[-1].update(day_high='9', day_low='8')
    rows, _ = adapt.adapt_rows(iter(fills))
    assert rows.to_records()[-1]['day_high'] == '9'
    out = check_rows(rows)
    assert 'PRICE_OUTSIDE_DAY_RANGE' in out['counts'] and out['stamp'] is None
    bars = [dict(code='600001', date='2024-06-13', prev_close='10'),
            dict(code='600001', date='2024-06-14', prev_close='10', day_high='9', day_low='8')]
    rows, _ = adapt.adapt_rows([GOOD], bars=iter(bars))
    assert rows.to_records()[0]['day_high'] == '9'
    assert 'PRICE_OUTSIDE_DAY_RANGE' in check_rows(rows)['counts']


def test_audit_A_M2_large_cell_is_a_row_failure(tmp_path):
    data = csv_bytes([dict(GOOD, price='x' * 140000), GOOD])
    out = json.loads(cli(data, tmp_path).stdout)
    assert out['rows'] == 2 and out['counts'] == {'ROW_INVALID': 1}
    assert out['unread_cells'] == {'cell_too_long': {'rows': 1, 'first_rows': [1]}}


def test_unread_counts_rows_once_and_limits_samples():
    rows = [dict(GOOD, price='nan', prev_close='inf', side='short') for _ in range(7)]
    out = check_rows(rows)
    assert out['counts'] == {'ROW_INVALID': 7}
    assert out['unread_cells']['bad_number'] == {'rows': 7, 'first_rows': [1, 2, 3, 4, 5]}
    assert len(out['findings'][0]['unread']) == 3


@pytest.mark.parametrize('target', ['_off_tick', 'limit_price', 'statutory_fee_floor'])
def test_decimal_failures_are_contained_per_row(monkeypatch, target):
    import marina_rules_core.check as check
    original = getattr(check, target)
    calls = []
    def fail_once(*args, **kwargs):
        if not calls:
            calls.append(True)
            raise InvalidOperation('injected arithmetic failure')
        return original(*args, **kwargs)
    monkeypatch.setattr(check, target, fail_once)
    out = check_rows([GOOD, GOOD], per_row=True)
    assert out['counts'] == {'ROW_INVALID': 1} and out['stamp'] is None
    assert out['row_status'][1]['status'] == 'ok'


@pytest.mark.parametrize('data', [b'code, Code\n', b'code\n\xff', b'code\n"unfinished'])
def test_file_errors_have_exit_2_without_traceback(data, tmp_path):
    p = cli(data, tmp_path)
    assert p.returncode == 2 and not p.stdout and p.stderr.startswith('marina-check:')


def test_adapter_plain_output_and_raw_refusals():
    rows, _ = adapt.adapt_rows([dict(GOOD, price='1e1', prev_close='+10', side='SELL',
                                    share_reform_completed='0')])
    assert rows.to_records()[0]['price'] == '1e1' and rows.to_records()[0]['prev_close'] == '+10'
    assert rows.to_records()[0]['side'] == 'sell' and rows.to_records()[0]['share_reform_completed'] == 'false'
    assert {u.reason for u in read_records(rows)[0].unread} == {'bad_number'}
    rows, _ = adapt.adapt_rows([dict(GOOD, price='nonsense', side='nope')])
    assert rows.to_records()[0]['price'] == 'nonsense' and rows.to_records()[0]['side'] == 'nope'
    assert len(check_rows(rows)['findings'][0]['unread']) == 2


@pytest.mark.parametrize('suffix,reason', [(b',EXTRA\n', 'overflow_cell'), (b'', 'short_row')])
def test_table_width_reports_match_python_and_cli(suffix, reason, tmp_path):
    data = csv_bytes([GOOD])
    if reason == 'overflow_cell':
        data = data.rstrip(b'\n') + suffix
    elif reason == 'short_row':
        header, row = data.split(b'\n', 1)
        data = header + b'\n' + row.rsplit(b',', 1)[0] + b'\n'
    else:
        raise AssertionError(reason)
    table = read_csv_table(data)
    out = check_rows(table)
    assert out == check_rows(csv.DictReader(io.StringIO(data.decode()))) == json.loads(cli(data, tmp_path).stdout)
    assert reason in out['unread_cells']
