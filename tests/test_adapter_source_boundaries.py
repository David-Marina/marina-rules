"""Adapter parameter boundaries, declared spellings and conservative join facts."""
import csv
import io
import json
from pathlib import Path

import pytest
from marina_rules_core import adapt, check, read, registry

FIXTURES = Path(__file__).parent / 'fixtures/source_preservation'
GOOD = dict(date='2024-06-14', code='600000', side='buy', price='10', prev_close='10',
            market='XSHG', board='main_board', st_status='false', listing_day_index='100')


def csv_bytes(rows):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, list(rows[0]), lineterminator='\n')
    writer.writeheader(); writer.writerows(rows)
    return stream.getvalue().encode()


def refused(table):
    assert check.check_rows(table)['stamp'] is None
    assert check.check_rows(read.read_csv_table(csv_bytes(table.to_records())))['stamp'] is None


def structural_source(reason):
    raw = csv_bytes([dict(GOOD, note='')]).decode()
    header, row = raw.splitlines()
    if reason == 'overflow_cell':
        row += ',EXTRA'
    elif reason == 'short_row':
        row = row[:-1]
    else:
        header += ','; row += ',EXTRA'
    return (header+'\n'+row+'\n').encode()


@pytest.mark.parametrize('reason', ['overflow_cell', 'short_row', 'unnamed_column'])
@pytest.mark.parametrize('mode', ['map', 'ignore', 'both'])
@pytest.mark.parametrize('name', ['row_error', 'ROW_ERROR', 'row-error', 'Row Error'])
def test_structure_options_rejected_before_read(reason, mode, name, tmp_path, capsys, monkeypatch):
    path = tmp_path/'source.csv'; path.write_bytes(structural_source(reason))
    mapping = {name: 'note'} if mode in ('map', 'both') else {}
    ignore = [name] if mode in ('ignore', 'both') else []
    argv = ['--map', name+'=note'] if mapping else []
    if ignore: argv += ['--ignore', name]
    # The real malformed file and an absent file must fail for the same parameter reason.
    for candidate in (path, tmp_path/'missing.csv'):
        assert adapt.main([str(candidate), *argv]) == 2
        assert 'row_error is written by the program' in capsys.readouterr().err
    def no_read(*args, **kwargs):
        raise AssertionError('input was opened before option validation')
    with monkeypatch.context() as patch:
        patch.setattr('builtins.open', no_read)
        with pytest.raises(ValueError, match='row_error is written by the program'):
            adapt.adapt_files(str(path), {'map': mapping, 'ignore': ignore})
        with pytest.raises(ValueError, match='row_error is written by the program'):
            adapt.read_table(str(path), mapping=mapping, ignore=ignore)
    with pytest.raises(ValueError, match='row_error is written by the program'):
        adapt.adapt_rows([GOOD], mapping=mapping, ignore=ignore)


@pytest.mark.parametrize('reason', ['overflow_cell', 'short_row', 'unnamed_column'])
def test_structure_diagnostics_travel_in_the_row(reason, tmp_path):
    path = tmp_path/'source.csv'; path.write_bytes(structural_source(reason))
    source = adapt.read_table(path)
    assert source[0]['row_error'] == reason
    assert reason in source[0].structure_errors
    table, report = adapt.adapt_rows(source)
    assert reason in table.to_records()[0]['row_error']
    assert report['rows_refused'][reason]['rows'] == 1
    refused(table)


@pytest.mark.parametrize('text', ['bad', 'main_board', 'prev_close_differs_from_bars', 'Bad text', 'bad; worse'])
def test_a_source_row_error_is_counted_under_one_fixed_reason(text, tmp_path):
    table, report = adapt.adapt_rows([dict(GOOD, row_error=text)])
    assert table.to_records()[0]['row_error'] == text
    assert report['rows_refused'] == {'source_row_error': {'rows': 1, 'first_rows': [1]},
                                      'row_error': {'rows': 1, 'first_rows': [1], 'row_numbers': [1]}}
    refused(table)
    # Beside a reason the structural reader wrote into the same column, each is counted once under its own key.
    path = tmp_path/'source.csv'
    path.write_bytes(csv_bytes([dict(GOOD, row_error=text)]).replace(b'\n', b',EXTRA\n').replace(b',EXTRA\n', b'\n', 1))
    table, report = adapt.adapt_rows(adapt.read_table(path))
    assert table.to_records()[0]['row_error'] == text + '; overflow_cell'
    assert {k: v['rows'] for k, v in report['rows_refused'].items()} == {
        'source_row_error': 1, 'overflow_cell': 1, 'row_error': 1}


@pytest.mark.parametrize('name', ['overflow_with_note.csv', 'source_error_with_note.csv'])
def test_preserved_error_fixtures(name):
    table, _ = adapt.adapt_files(str(FIXTURES/name))
    refused(table)


def test_source_and_structural_diagnostics_both_survive(tmp_path):
    path=tmp_path/'source.csv'
    path.write_bytes(csv_bytes([dict(GOOD, ROW_ERROR='source says bad')]).rstrip(b'\n')+b',EXTRA\n')
    source=adapt.read_table(path)
    assert source[0]['ROW_ERROR']=='source says bad; overflow_cell'
    assert 'row_error' not in source[0]
    table, report=adapt.adapt_rows(source)
    error=table.to_records()[0]['row_error']
    assert 'source says bad' in error and 'overflow_cell' in error
    assert report['columns_used']['row_error']=='ROW_ERROR'
    refused(table)


@pytest.mark.parametrize('entry', ['rows', 'files', 'reader'])
@pytest.mark.parametrize('key', ['unknown_field', 'adjustflag', 'row_error', 123])
def test_python_mapping_errors_match_cli(entry, key, tmp_path):
    with pytest.raises(ValueError) as expected:
        adapt.split_options(['--map', str(key)+'=extra'])
    with pytest.raises(ValueError) as actual:
        if entry=='rows': adapt.adapt_rows([dict(GOOD, extra='x')], mapping={key:'extra'})
        elif entry=='files': adapt.adapt_files(str(tmp_path/'missing'), {'map':{key:'extra'}})
        else: adapt.read_table(str(tmp_path/'missing'), mapping={key:'extra'})
    if isinstance(key, str): assert str(actual.value)==str(expected.value)
    else: assert 'unknown field' in str(actual.value)


@pytest.mark.parametrize('fmt', ['generic', 'vnpy'])
@pytest.mark.parametrize('value', ['XSHE.XSHG', 'FOO.XSHG', 'Exchange.XSHG'])
@pytest.mark.parametrize('placement', ['primary', 'twin', 'affixed_code'])
def test_dotted_exchange_is_not_a_suffix(fmt, value, placement):
    source=dict(GOOD, market=value)
    if placement=='twin': source.update(exchange='SSE')
    if placement=='affixed_code': source['code']='600000.SH'
    table, _=adapt.adapt_rows([source], fmt)
    if placement!='twin': assert table.to_records()[0]['market']==value
    refused(table)


@pytest.mark.parametrize('value', ['Exchange.SSE', 'exchange.sse', 'EXCHANGE.SSE'])
def test_declared_vnpy_enum_prefix(value):
    table, report=adapt.adapt_rows([dict(GOOD, market=value)], 'vnpy')
    assert table.to_records()[0]['market']=='XSHG'
    assert report['conversions']['exchange_enum_prefix']==1
    assert check.check_rows(table.to_records())['stamp'] is not None
    refused(adapt.adapt_rows([dict(GOOD, market=value)])[0])


@pytest.mark.parametrize('code', ['A.600000.SH', '600000.SH.EXTRA', 'X.SH.600000'])
def test_code_affixes_require_a_complete_match(code):
    assert adapt.split_code(code) is None
    refused(adapt.adapt_rows([dict(GOOD, code=code)])[0])


@pytest.mark.parametrize('name', ['fee_information_separator.csv', 'code_information_separator.csv',
                                 'price_information_separator.csv', 'market_information_separator.csv'])
def test_information_separator_fixtures(name):
    table, report=adapt.adapt_files(str(FIXTURES/name))
    assert 'whitespace_trim' not in report['conversions']
    refused(table)


def test_form_feed_is_declared_white_space():
    raw=(FIXTURES/'turnover_form_feed.csv').read_bytes()
    assert b'\x0c' in raw and b'\x1c' not in raw
    table, report=adapt.adapt_files(str(FIXTURES/'turnover_form_feed.csv'))
    assert table.to_records()[0]['turnover']=='1000'
    assert report['conversions']['whitespace_trim']==1
    assert check.check_rows(table.to_records())['stamp'] is not None


@pytest.mark.parametrize('space', ['\u3000', '\u00a0', ' \t\u3000\u00a0\n', '\x1c', '\x1d', '\x1e', '\x1f'])
@pytest.mark.parametrize('role,field', [('bars','prev_close'), ('bars','day_high'), ('bars','day_low'),
                                     ('bars','st'), ('listing','list_date'), ('st','st')])
def test_join_value_whitespace_is_not_absence(role, field, space):
    source=dict(GOOD)
    if field=='st': source.pop('st_status')
    else: source.pop(field, None)
    join=dict(code='600000', **({'list_date':space} if role=='listing' else {'date':GOOD['date'],field:space}))
    if role=='st':
        with pytest.raises(ValueError, match='ST value'): adapt.adapt_rows([source], st=[join])
        return
    table, report=adapt.adapt_rows([source], **{role:[join]})
    if role=='listing':
        assert table.to_records()[0]['list_date']==''
        assert report['listing']['codes_unsettled']=={'600000':'list_date_not_read'}
    else:
        assert space in table.to_records()[0][field]
        refused(table)


def test_join_information_separator_is_preserved():
    source=dict(GOOD); source.pop('prev_close')
    table, _=adapt.adapt_rows([source], bars=adapt.read_table(FIXTURES/'bars_information_separator.csv'), bars_format='tushare')
    assert table.to_records()[0]['prev_close']=='10.00\x1f'
    refused(table)


@pytest.mark.parametrize('reverse', [False, True])
def test_unread_listing_date_unsettles_code(reverse):
    listing=adapt.read_table(FIXTURES/'listing_unread_then_valid.csv')
    if reverse: listing.reverse()
    table, report=adapt.adapt_rows([GOOD], listing=listing, listing_format='tushare')
    assert table.to_records()[0]['list_date']==''
    assert report['listing']['codes_unsettled']=={'600000':'list_date_not_read'}
    assert report['listing']['rows_skipped']['list_date_not_read']['rows']==1
    assert report['listing']['fills_with_a_list_date']==0


@pytest.mark.parametrize('reverse', [False, True])
def test_duplicate_bar_does_not_choose_readable_values(reverse):
    bars=[dict(code='600000',date=GOOD['date'],prev_close=v) for v in ('unread', '10')]
    if reverse: bars.reverse()
    with pytest.raises(ValueError, match='two rows'): adapt.adapt_rows([GOOD], bars=bars)


def test_gb18030_bom_is_transport_only(tmp_path):
    path=tmp_path/'source.csv'
    path.write_bytes(('\ufeff'+csv_bytes([GOOD]).decode()).encode('gb18030'))
    table, report=adapt.adapt_files(str(path), {'encoding':'gb18030'})
    assert report['columns_used']['date']=='date'
    assert check.check_rows(table.to_records())['stamp'] is not None


def test_datetime_hint_offers_a_working_exit():
    source=dict(GOOD, datetime=GOOD['date']+'T09:31')
    table, _=adapt.adapt_rows([source])
    assert '--ignore datetime' in table.to_records()[0]['row_error']
    table, report=adapt.adapt_rows([source], ignore=['datetime'])
    assert report['columns_ignored']==['datetime']
    assert check.check_rows(table.to_records())['stamp'] is not None


# The delimiter is blamed only for a header that was evidently not split: one column holding a separator, or no
# column name the format reads. A split header that lacks a column keeps the missing-column hint.
@pytest.mark.parametrize('raw,delimiter,hint', [
    (b'date,code,side,price\n2024-06-14,600000,buy,10\n', 'tab', 'delimiter'),
    (b'a\tb,c\n1\t2,3\n', 'comma', 'delimiter'),
    (b'date\tcode,side,price\n2024-06-14\t600000,buy,10\n', 'comma', '--map date=COLUMN'),
    (b'date,code,price,"a,b"\n2024-06-14,600000,10,x\n', 'comma', '--map side=COLUMN')])
def test_delimiter_hint_only_for_an_unsplit_header(raw, delimiter, hint, tmp_path):
    path=tmp_path/'source.csv'; path.write_bytes(raw)
    with pytest.raises(ValueError) as error: adapt.adapt_files(str(path), {'delimiter':delimiter})
    assert hint in str(error.value)
    assert ('--map' in str(error.value)) == (hint != 'delimiter')


@pytest.mark.parametrize('control', ['\x1c', '\x1d', '\x1e', '\x1f'])
def test_control_only_header_cannot_lose_unnamed_refusal(control, tmp_path):
    path=tmp_path/'source.csv'
    path.write_bytes(csv_bytes([dict(GOOD, **{control:'extra'})]))
    assert check.check_rows(read.read_csv_table(path))['stamp'] is None
    table, report=adapt.adapt_files(str(path))
    assert report['rows_refused']['unnamed_column']['rows']==1
    refused(table)


@pytest.mark.parametrize('control', ['\x1c', '\x1d', '\x1e', '\x1f'])
def test_text_context_rejects_information_separators(control):
    source=dict(GOOD, contract='au'+control+'2606')
    result=check.check_rows([source])
    assert result['stamp'] is None and result['counts']=={'ROW_INVALID':1}
    refused(adapt.adapt_rows([source])[0])


# --- structural reasons live in the row itself -------------------------------------------------------------------
COPIES = {
    'dict': lambda rows: [dict(r) for r in rows],
    'splat': lambda rows: [{**r} for r in rows],
    'json': lambda rows: json.loads(json.dumps(rows)),
    'rebuilt': lambda rows: [{k: r[k] for k in list(r)} for r in rows],
}


@pytest.mark.parametrize('reason', ['overflow_cell', 'short_row', 'unnamed_column'])
@pytest.mark.parametrize('copy', list(COPIES))
def test_copied_reader_rows_keep_structural_refusal(reason, copy, tmp_path):
    path = tmp_path/'source.csv'; path.write_bytes(structural_source(reason))
    # The direct check refuses this file; no Python route through read_table may stamp it.
    assert check.check_rows(read.read_csv_table(path))['stamp'] is None
    assert check.check_rows(adapt.read_table(path))['stamp'] is None
    rows = COPIES[copy](adapt.read_table(path))
    assert rows[0]['row_error'] == reason
    assert check.check_rows(rows)['stamp'] is None
    table, report = adapt.adapt_rows(rows)
    assert table.to_records()[0]['row_error'].split('; ').count(reason) == 1
    assert report['rows_refused'][reason]['rows'] == 1
    refused(table)


@pytest.mark.parametrize('reason', ['overflow_cell', 'short_row', 'unnamed_column'])
@pytest.mark.parametrize('copy', ['none'] + list(COPIES))
def test_copied_joined_rows_still_refuse_the_table(reason, copy, tmp_path):
    good = dict(code='600000', date=GOOD['date'], prev_close='10', note='')
    raw = csv_bytes([good, good]).decode().splitlines()
    if reason == 'overflow_cell':
        raw[2] += ',EXTRA'
    elif reason == 'short_row':
        raw[2] = raw[2][:-1]
    else:
        raw[0] += ','; raw[1] += ','; raw[2] += ',EXTRA'
    path = tmp_path/'bars.csv'; path.write_text('\n'.join(raw) + '\n')
    bars = adapt.read_table(path)
    if copy != 'none':
        bars = COPIES[copy](bars)
    source = dict(GOOD); source.pop('prev_close')
    with pytest.raises(read.InputUnreadable, match='row 2'):
        adapt.adapt_rows([source], bars=bars)


def test_reader_writes_a_reason_once(tmp_path):
    path = FIXTURES/'row_error_names_overflow_and_overflows.csv'
    rows = adapt.read_table(path)
    assert [r['row_error'] for r in rows] == ['', 'overflow_cell']
    table, _ = adapt.adapt_rows(rows)
    assert [r['row_error'] for r in table.to_records()] == ['', 'overflow_cell']
    refused(table)


def test_clean_rows_of_a_damaged_file_carry_an_empty_reason(tmp_path):
    path = tmp_path/'source.csv'
    path.write_bytes(csv_bytes([GOOD, GOOD]).rstrip(b'\n') + b',EXTRA\n')
    rows = adapt.read_table(path)
    assert [r['row_error'] for r in rows] == ['', 'overflow_cell']
    clean = tmp_path/'clean.csv'; clean.write_bytes(csv_bytes([GOOD]))
    assert 'row_error' not in adapt.read_table(clean)[0]


# --- the column side of --map cannot be row_error ---------------------------------------------------------------
# Same column signature as row_error (ASCII case, white space, '-', '_', one trailing s): refused before reading.
ROW_ERROR_SIGNATURE = ['row_error', 'ROW_ERROR', 'row-error', 'Row Error', 'row_errors', ' row_error ', 'Row_Error',
                       'row_error\x1c', 'rowerror', 'ROW-ERRORS', 'row\u3000error', 'row error', 'RowError']
# Different signatures: full-width letters, and U+FEFF, which the signature keeps.
OTHER_SIGNATURE = ['\uff52\uff4f\uff57\uff3f\uff45\uff52\uff52\uff4f\uff52', '\ufeffrow_error']


@pytest.mark.parametrize('column', ROW_ERROR_SIGNATURE)
def test_map_column_cannot_be_row_error(column, tmp_path, capsys, monkeypatch):
    path = tmp_path/'source.csv'
    path.write_bytes(csv_bytes([dict(GOOD, **{column: 'main_board'})]))
    assert adapt.main([str(path), '--map', 'board=' + column]) == 2
    assert 'row_error is written by the program' in capsys.readouterr().err
    def no_read(*args, **kwargs):
        raise AssertionError('input was opened before option validation')
    with monkeypatch.context() as patch:
        patch.setattr('builtins.open', no_read)
        for call in (lambda: adapt.adapt_files(str(path), {'map': {'board': column}}),
                     lambda: adapt.read_table(str(path), mapping={'board': column})):
            with pytest.raises(ValueError, match='row_error is written by the program'):
                call()
    with pytest.raises(ValueError, match='row_error is written by the program'):
        adapt.adapt_rows([dict(GOOD, **{column: 'main_board'})], mapping={'board': column})


@pytest.mark.parametrize('column', OTHER_SIGNATURE)
def test_map_column_of_another_signature_is_an_ordinary_column(column, tmp_path):
    with pytest.raises(ValueError, match='no column'):
        adapt.adapt_rows([GOOD], mapping={'board': column})


@pytest.mark.parametrize('value', [None, 5, '', b'board'])
@pytest.mark.parametrize('entry', ['rows', 'files', 'reader'])
def test_map_column_must_be_a_name(value, entry, tmp_path):
    with pytest.raises(ValueError, match='non-empty column name'):
        if entry == 'rows': adapt.adapt_rows([GOOD], mapping={'board': value})
        elif entry == 'files': adapt.adapt_files(str(tmp_path/'missing'), {'map': {'board': value}})
        else: adapt.read_table(str(tmp_path/'missing'), mapping={'board': value})


def test_ignore_string_is_one_column_and_none_is_none(tmp_path):
    _, report = adapt.adapt_rows([dict(GOOD, note='x')], ignore='note')
    assert report['columns_ignored'] == ['note']
    _, report = adapt.adapt_rows([GOOD], ignore=None)
    assert report['columns_ignored'] == []
    path = tmp_path/'source.csv'; path.write_bytes(csv_bytes([dict(GOOD, note='x')]))
    assert adapt.adapt_files(str(path), {'ignore': 'note'})[1]['columns_ignored'] == ['note']
    for call in (lambda: adapt.adapt_rows([GOOD], ignore='row_error'),
                 lambda: adapt.adapt_files(str(path), {'ignore': 'Row-Error'}),
                 lambda: adapt.read_table(str(path), ignore='ROW_ERROR')):
        with pytest.raises(ValueError, match='--ignore: row_error is written by the program'):
            call()


# --- joined tables: rows skipped, tables refused, codes left unsettled -------------------------------------------
JOINS = {
    'bars': dict(fmt='tushare', valid='600000.SH,20240614,10.2,9.9,10.00', header='ts_code,trade_date,high,low,pre_close',
                 blank=',,,,', foreign='00700.HK,20240614,1,1,1', unread_day='600000.SH,2024061X,10.2,9.9,10.00'),
    'listing': dict(fmt='tushare', valid='600000.SH,19991110', header='ts_code,list_date', blank=',',
                    foreign='00700.HK,20040616', unread_day='600000.SH,1999111X'),
    'st': dict(fmt='tushare', valid='600000.SH,20240614', header='ts_code,trade_date', blank=',',
               foreign='00700.HK,20240614', unread_day='600000.SH,2024061X'),
}


def joined(role, lines, tmp_path, reverse=False):
    lines = list(reversed(lines)) if reverse else list(lines)
    path = tmp_path/(role + '.csv')
    path.write_text(JOINS[role]['header'] + '\n' + '\n'.join(lines) + '\n')
    return {role: adapt.read_table(path), role + '_format': JOINS[role]['fmt']}


def without_facts():
    source = dict(GOOD)
    for key in ('prev_close', 'st_status', 'listing_day_index'):
        source.pop(key)
    return source


@pytest.mark.parametrize('role', ['bars', 'listing'])
@pytest.mark.parametrize('reverse', [False, True])
def test_blank_and_foreign_rows_are_skipped(role, reverse, tmp_path):
    spec = JOINS[role]
    table, report = adapt.adapt_rows([without_facts()],
                                     **joined(role, [spec['blank'], spec['foreign'], spec['valid']], tmp_path, reverse))
    skipped = report[role]['rows_skipped']
    assert {k: v['rows'] for k, v in skipped.items()} == {'empty_row': 1, 'code_not_read': 1}
    assert report[role]['codes_unsettled'] == {}
    written = table.to_records()[0]
    assert (written['prev_close'] == '10.00') if role == 'bars' else (written['list_date'] == '1999-11-10')


def test_st_table_skips_blank_rows_only(tmp_path):
    spec = JOINS['st']
    for reverse in (False, True):
        table, report = adapt.adapt_rows([without_facts()], **joined('st', [spec['blank'], spec['valid']], tmp_path, reverse))
        assert report['st']['rows_skipped'] == {'empty_row': {'rows': 1, 'first_rows': [2 if reverse else 1]}}
        assert table.to_records()[0]['st'] == 'true'
        for bad in (spec['foreign'], spec['unread_day'], '60000X.SH,20240614'):
            with pytest.raises(ValueError, match='cannot be read'):
                adapt.adapt_rows([without_facts()], **joined('st', [bad, spec['valid']], tmp_path, reverse))


UNREADABLE_CODES = ['bad', '60000X.SH', '600000.SH\x1c', '\x1f600000.SH', '\ufeff600000.SH', '600000.XX', '600000.SHH',
                    '\uff16\uff10\uff10\uff10\uff10\uff10.SH', '600000.\u017fh',
                    # six or more digits and nothing else, or a mainland exchange spelling followed by them, with an
                    # affix that is not a mainland stock exchange: possibly a damaged mainland code
                    'SH600000.X', '6000000.HK', 'X.SH600000', '005930.KS', '886001.WI', '000300.CSI', '1600000.HK',
                    'HK.600000', 'HK.6000000', 'sh600000.x', 'SH6000000.X', 'SS600000.HK', 'BSE600000.X',
                    # spellings that try to pass one of those as a code of another market
                    '600000 .HK', '600000.H K', '600000\u200b.HK', '\uff16\uff10\uff10\uff10\uff10\uff10.HK',
                    '600000.\uff28\uff2b', '600000.SH.HK', '600-000.HK', '6000-00.HK', '600000-1.HK',
                    'SH-600000.X', 'HK.600-000', '600000-.HK', '-600000.HK', '600000--C.HK', '10004567.SH',
                    'IO2406_C_3600.CCFX',
                    # one run of six or more digits, otherwise letters: a mainland exchange spelling after the
                    # digits, such a spelling and one more letter, or a single letter
                    '600000SH.X', 'X.600000SH', '600000XSHG.HK', 'SH600000A.X', 'A600000SH.X', 'SHA600000.X',
                    'XSH600000.X', '600000SHA.X', 'HK.SH600000A', 'SH600000-A.X', '600000A.X', 'A600000.X',
                    '600000-A.HK', 'A-600000.X', 'X.600000-A', 'HK.A600000', 'HK.600000A', 'sh600000a.x',
                    'X6000000.HK', 'S600000.X']


@pytest.mark.parametrize('role', ['bars', 'listing'])
@pytest.mark.parametrize('code', UNREADABLE_CODES)
@pytest.mark.parametrize('reverse', [False, True])
def test_unreadable_join_code_refuses_the_table(role, code, reverse, tmp_path):
    spec = JOINS[role]
    bad = '"' + code + '"' + spec['valid'][len('600000.SH'):]
    with pytest.raises(ValueError) as error:
        adapt.adapt_rows([without_facts()], **joined(role, [bad, spec['valid']], tmp_path, reverse))
    assert 'cannot be read as a security' in str(error.value)
    assert f'row {2 if reverse else 1}' in str(error.value) and repr(code) in str(error.value)


@pytest.mark.parametrize('name,role', [('bars_control_code_then_valid.csv', 'bars'),
                                       ('bars_valid_then_control_code.csv', 'bars'),
                                       ('listing_control_code_then_valid.csv', 'listing')])
def test_control_character_code_fixtures_refuse_the_table(name, role):
    with pytest.raises(ValueError, match="cannot be read as a security .'600000.SH.x1c'."):
        adapt.adapt_rows([without_facts()], **{role: adapt.read_table(FIXTURES/name), role + '_format': 'tushare'})


@pytest.mark.parametrize('reverse', [False, True])
def test_unsettled_bar_supplies_nothing_but_is_compared(reverse, tmp_path):
    spec = JOINS['bars']
    rows = [spec['unread_day'], spec['valid']]
    table, report = adapt.adapt_rows([without_facts()], **joined('bars', rows, tmp_path, reverse))
    assert table.to_records()[0]['prev_close'] == ''
    assert report['bars']['codes_unsettled'] == {'600000': 'date_not_read'}
    assert (report['bars']['fills_with_a_bar'], report['bars']['fills_without_a_bar']) == (0, 1)
    assert report['bars']['rows_skipped'] == {'date_not_read': {'rows': 1, 'first_rows': [2 if reverse else 1]}}
    table, report = adapt.adapt_rows([dict(GOOD, prev_close='9.00')], **joined('bars', rows, tmp_path, reverse))
    assert report['rows_refused']['prev_close_differs_from_bars']['rows'] == 1
    refused(table)
    table, _ = adapt.adapt_rows([dict(GOOD, prev_close='10')], **joined('bars', rows, tmp_path, reverse))
    assert not table.to_records()[0]['row_error']
    assert check.check_rows(table.to_records())['stamp'] is not None


LISTING_UNREAD = ['listing_unread_then_valid.csv', 'listing_valid_then_unread.csv',
                  'listing_unread_twice_then_valid.csv', 'listing_valid_unread_valid.csv']


@pytest.mark.parametrize('name', ['listing_valid_twice.csv'] + LISTING_UNREAD)
@pytest.mark.parametrize('reverse', [False, True])
def test_fill_list_date_is_compared_with_every_readable_date(name, reverse):
    fills = adapt.read_table(FIXTURES/'fills_own_list_date_differs.csv')
    listing = adapt.read_table(FIXTURES/name)
    if reverse: listing.reverse()
    table, report = adapt.adapt_rows(fills, listing=listing, listing_format='tushare')
    assert report['rows_refused']['list_date_differs_from_listing_table']['rows'] == 1
    assert table.to_records()[0]['list_date'] == '2001-01-01'
    refused(table)


@pytest.mark.parametrize('name', LISTING_UNREAD)
@pytest.mark.parametrize('reverse', [False, True])
def test_unsettled_listing_code_gets_no_date(name, reverse):
    listing = adapt.read_table(FIXTURES/name)
    if reverse: listing.reverse()
    table, report = adapt.adapt_rows([dict(GOOD, code='600000.SH')], listing=listing, listing_format='tushare')
    assert table.to_records()[0]['list_date'] == ''
    assert report['listing']['codes_unsettled'] == {'600000': 'list_date_not_read'}
    table, report = adapt.adapt_rows([dict(GOOD, code='600000.SH', list_date='1999-11-10')], listing=listing,
                                     listing_format='tushare')
    assert not table.to_records()[0]['row_error']


@pytest.mark.parametrize('reverse', [False, True])
def test_foreign_listing_row_leaves_other_codes_settled(reverse):
    listing = adapt.read_table(FIXTURES/'listing_foreign_code_then_valid.csv')
    if reverse: listing.reverse()
    table, report = adapt.adapt_rows([dict(GOOD, code='600000.SH')], listing=listing, listing_format='tushare')
    assert table.to_records()[0]['list_date'] == '1999-11-10'
    assert report['listing']['rows_skipped'] == {'code_not_read': {'rows': 1, 'first_rows': [2 if reverse else 1]}}


@pytest.mark.parametrize('role', ['bars', 'listing', 'st'])
@pytest.mark.parametrize('name', ['row_error', 'Row-Error'])
def test_joined_row_error_column_message(role, name):
    row = dict(code='600000', **({'list_date': '2000-01-01'} if role == 'listing' else {'date': GOOD['date']}))
    row[name] = ''
    with pytest.raises(read.InputUnreadable) as error:
        adapt.adapt_rows([GOOD], **{role: [row]})
    text = str(error.value)
    assert 'joined tables do not take a row_error column' in text
    assert 'exact row_error spelling' not in text and '--map' not in text
    assert ('resembles' in text) == (name != 'row_error')


# --- cell values are matched after the declared trim and ASCII case folding only ---------------------------------
BOOLEAN_COLUMNS = sorted(k for k in registry.context_names() if registry.context_key(k).type == 'bool')
FEFF_CELLS = dict(side='sell', date=GOOD['date'], code='600000', market='XSHG', **{k: 'false' for k in BOOLEAN_COLUMNS})


@pytest.mark.parametrize('column', sorted(FEFF_CELLS))
@pytest.mark.parametrize('place', ['lead', 'trail'])
def test_byte_order_mark_in_a_cell_is_never_removed(column, place):
    value = '\ufeff' + FEFF_CELLS[column] if place == 'lead' else FEFF_CELLS[column] + '\ufeff'
    source = dict(GOOD, **{column: value})
    assert check.check_rows([source])['stamp'] is None
    table, report = adapt.adapt_rows([source])
    assert any('\ufeff' in value for value in table.to_records()[0].values())
    assert 'side_alias' not in report['conversions'] and 'boolean_alias' not in report['conversions']
    refused(table)


@pytest.mark.parametrize('value', ['\ufeffSSE', 'SSE\ufeff'])
def test_byte_order_mark_in_an_exchange_cell_is_never_removed(value):
    source = dict(GOOD, exchange=value)
    source.pop('market')
    table, report = adapt.adapt_rows([source])
    assert table.to_records()[0]['market'] == value
    assert 'exchange_alias' not in report['conversions']
    refused(table)


def test_side_byte_order_mark_fixture():
    table, report = adapt.adapt_files(str(FIXTURES/'side_leading_byte_order_mark.csv'))
    assert table.to_records()[0]['side'] == '\ufeffbuy'
    assert 'side_alias' not in report['conversions']
    refused(table)


@pytest.mark.parametrize('fmt,source', [
    ('vnpy', dict(datetime='2024-06-14 10:00:00', symbol='600000', exchange='SSE', direction='\ufeffDirection.LONG',
                  price='10.00', volume='100')),
    ('gm', dict(created_at='2024-06-14 10:00:00', symbol='SHSE.600000', side='\ufeff1', price='10.00', volume='100',
                amount='1000'))])
def test_engine_side_byte_order_mark(fmt, source):
    table, report = adapt.adapt_rows([dict(source, prev_close='10.00', board='main_board', listing_day_index='100',
                                           st_status='false')], fmt)
    assert table.to_records()[0]['side'].startswith('\ufeff')
    assert 'side_alias' not in report['conversions']
    refused(table)


@pytest.mark.parametrize('column,value', [
    ('market', '\u017fh'), ('market', '\u00df'), ('market', 'X\u017fHG'), ('code', '600000.\u017fh'),
    ('code', '\u017fh600000'), ('side', '\u017fell'), ('st_status', 'fal\u017fe')])
def test_non_ascii_letters_are_not_case_folded_into_a_spelling(column, value):
    source = dict(GOOD, **{column: value})
    table, report = adapt.adapt_rows([source])
    assert table.to_records()[0][column] == value
    assert not {'exchange_alias', 'code_split', 'side_alias', 'boolean_alias'} & set(report['conversions'])
    refused(table)


# A quantity that is not an ASCII number forms no turnover (price 10 x quantity 100 = 1000 otherwise); a fee
# component that is not one forms no total: the first unread component is passed through for the checker to refuse.
@pytest.mark.parametrize('cells,turnover,fee', [
    (dict(quantity='\uff11\uff10\uff10'), '', ''), (dict(quantity='1_00'), '', ''),
    (dict(quantity='100', commission='\uff15', tax='1'), '1000', '\uff15'),
    (dict(quantity='100', commission='5', tax='1_0'), '1000', '1_0')])
def test_numbers_are_read_in_ascii_only(cells, turnover, fee):
    table, report = adapt.adapt_rows([dict(GOOD, **cells)])
    written = table.to_records()[0]
    assert (written['turnover'], written['fee']) == (turnover, fee)
    assert 'fee_sum' not in report['conversions']
    assert ('turnover_product' in report['conversions']) == bool(turnover)
    refused(table)


@pytest.mark.parametrize('sign', ['\uff11\uff10\uff10', '-1_00'])
def test_side_from_sign_reads_ascii_numbers_only(sign):
    table, report = adapt.adapt_rows([dict(GOOD, side='', qty=sign)], side_from_sign='qty')
    assert 'side_from_sign' not in report['conversions']
    refused(table)


# --- Python rows: the same row structure as a file ----------------------------------------------------------------
STRUCTURE = {
    'unnamed_column': 'date,code,side,price,prev_close,board,listing_day_index,st_status,\n'
                      '2024-06-14,600000,buy,10.00,10.00,main_board,100,false,X\n',
    'overflow_cell': 'date,code,side,price,prev_close,board,listing_day_index,st_status\n'
                     '2024-06-14,600000,buy,10.00,10.00,main_board,100,false,X\n',
    'short_row': 'date,code,side,price,prev_close,board,listing_day_index,st_status,fee\n'
                 '2024-06-14,600000,buy,10.00,10.00,main_board,100,false\n',
}


def dict_reader(text):
    return csv.DictReader(io.StringIO(text, newline=''))


@pytest.mark.parametrize('reason', ['unnamed_column', 'overflow_cell', 'short_row'])
def test_dictreader_rows_get_the_file_row_structure(reason):
    text = STRUCTURE[reason]
    assert check.check_rows(read.read_csv_table(text.encode()))['stamp'] is None
    # A DictReader handed over as it is keeps every row's width: both entries refuse the row as the file path does.
    assert check.check_rows(dict_reader(text))['stamp'] is None
    table, report = adapt.adapt_rows(dict_reader(text))
    assert reason in table.to_records()[0]['row_error'] and report['rows_refused'][reason]['rows'] == 1
    assert '' not in report['columns_not_used']
    refused(table)


@pytest.mark.parametrize('reason', ['unnamed_column', 'overflow_cell'])
def test_mapping_rows_without_a_column_name_are_refused_by_every_row_entry(reason):
    rows = list(dict_reader(STRUCTURE[reason]))
    assert any(key is None or key == '' for key in rows[0])
    findings = check.check_rows(rows)['findings']
    assert check.check_rows(rows)['stamp'] is None and reason in json.dumps(findings)
    table, report = adapt.adapt_rows(rows)
    assert table.to_records()[0]['row_error'] == reason
    assert report['rows_refused'][reason]['rows'] == 1 and '' not in report['columns_not_used']
    refused(table)


@pytest.mark.parametrize('name', ['', ' ', '\u3000', '\x1c'])
def test_mapping_cell_under_an_empty_name_is_unnamed_column(name):
    rows = [dict(GOOD, **{name: 'X'})]
    assert check.check_rows(rows)['stamp'] is None
    table, report = adapt.adapt_rows(rows)
    assert report['rows_refused']['unnamed_column']['rows'] == 1
    refused(table)
    # An empty cell under an empty name is no column at all, in both entries.
    rows = [dict(GOOD, **{name: ''})]
    assert check.check_rows(rows)['stamp'] is not None
    table, report = adapt.adapt_rows(rows)
    assert check.check_rows(table)['findings'] == [] and report['columns_not_used'] == []


def test_mapping_none_value_is_an_empty_cell_in_every_row_entry():
    # A list of mappings has no row width: None is an empty cell (JSON null, a DataFrame's missing value), so a
    # short row of list(csv.DictReader(...)) cannot be told apart from a row that leaves the cell empty.
    rows = list(dict_reader(STRUCTURE['short_row']))
    assert rows[0]['fee'] is None
    stamp = check.check_rows(rows)['stamp']
    table, _ = adapt.adapt_rows(rows)
    assert stamp is not None and check.check_rows(table.to_records())['stamp'] is not None


@pytest.mark.parametrize('role', ['bars', 'listing', 'st'])
@pytest.mark.parametrize('reason', ['unnamed_column', 'overflow_cell'])
@pytest.mark.parametrize('entry', ['list', 'reader'])
def test_joined_python_rows_without_a_column_name_refuse_the_table(role, reason, entry):
    spec = JOINS[role]
    header = spec['header'] + (',' if reason == 'unnamed_column' else '')
    text = header + '\n' + spec['valid'] + ',X\n'
    rows = list(dict_reader(text)) if entry == 'list' else dict_reader(text)
    with pytest.raises(ValueError, match=f'row 1: {reason}'):
        adapt.adapt_rows([without_facts()], **{role: rows, role + '_format': spec['fmt']})


@pytest.mark.parametrize('value', [5, 5.0, True, b'note', {'note': 1}, {'note'}])
@pytest.mark.parametrize('entry', ['rows', 'files', 'reader'])
def test_ignore_must_be_a_column_name_or_a_list_of_them(value, entry, tmp_path):
    with pytest.raises(ValueError, match='--ignore: expected a column name or a list of column names'):
        if entry == 'rows': adapt.adapt_rows([dict(GOOD, note='x')], ignore=value)
        elif entry == 'files': adapt.adapt_files(str(tmp_path/'missing'), {'ignore': value})
        else: adapt.read_table(str(tmp_path/'missing'), ignore=value)
    _, report = adapt.adapt_rows([dict(GOOD, note='x')], ignore=('note',))
    assert report['columns_ignored'] == ['note']


@pytest.mark.parametrize('code', ['00700.HK', 'HK.00700', 'AAPL.O', 'BRK.B', 'IF2406.CFFEX', 'IF2406.CCFX',
                                  'H30269.CSI', 'hk.00700',
                                  # letters and digits mixed, six digits in a row among them
                                  'CI005001.WI', 'AAPL240621C00190000.US', 'US.AAPL240621C00190000',
                                  'CU2410C100000.SHF', 'QQ6000000.X',
                                  # option codes whose parts are joined by hyphens
                                  'IO2406-C-3600.CCFX', 'IO2406-C-3600.CFE', 'm2409-C-3500.DCE',
                                  '600000-C-3600.HK',
                                  # fewer than six digits in a row
                                  'SH60000.X', '60000A.HK'])
def test_rows_of_securities_the_stock_tables_do_not_cover_are_skipped(code, tmp_path):
    for role in ('bars', 'listing'):
        spec = JOINS[role]
        other = '"' + code + '"' + spec['valid'][len('600000.SH'):]
        table, report = adapt.adapt_rows([without_facts()], **joined(role, [other, spec['valid']], tmp_path))
        assert report[role]['rows_skipped'] == {'code_not_read': {'rows': 1, 'first_rows': [1]}}


@pytest.mark.parametrize('role', ['bars', 'listing'])
def test_skipped_join_rows_count_no_conversion(role, tmp_path):
    spec = JOINS[role]
    # join_value is left out: an unsettled code is given no value.
    def respelled(rows):
        _, report = adapt.adapt_rows([without_facts()], **joined(role, rows, tmp_path))
        return {k: v for k, v in report['conversions'].items() if k != 'join_value'}
    alone = respelled([spec['valid']])
    assert alone['date_respell'] == alone['code_split'] == 1
    assert respelled([spec['blank'], spec['foreign'], spec['valid']]) == alone
    assert respelled([spec['unread_day'], spec['valid']]) == alone

    # Blanks around a skipped row's cells are not counted either; those of a row that is read are.
    spaced_foreign = ' 00700.HK ,' + spec['foreign'].split(',', 1)[1].replace(',', ' ,', 1)
    spaced_unread = ' 600000.SH ,' + spec['unread_day'].split(',', 1)[1]
    assert respelled([spaced_foreign, spec['valid']]) == alone
    assert respelled([spaced_unread, spec['valid']]) == alone
    spaced_valid = ' 600000.SH ,' + spec['valid'].split(',', 1)[1]
    assert respelled([spaced_valid]) == dict(alone, whitespace_trim=1)


def test_skipped_join_rows_count_no_trim_in_bars_and_listing_together(tmp_path):
    rows = dict(joined('bars', [' 00700.HK , 20240614 ,1,1,1', JOINS['bars']['valid']], tmp_path),
                **joined('listing', [' 600000.SH , bad ', JOINS['listing']['valid']], tmp_path))
    _, report = adapt.adapt_rows([without_facts()], **rows)
    assert report['bars']['rows_skipped'] == {'code_not_read': {'rows': 1, 'first_rows': [1]}}
    assert report['listing']['rows_skipped'] == {'list_date_not_read': {'rows': 1, 'first_rows': [1]}}
    assert 'whitespace_trim' not in report['conversions']


# --- how fills are counted against the bars ---------------------------------------------------------------------
@pytest.mark.parametrize('cells,with_bar', [(',,', 0), ('10.2,,', 1), (',,10.00', 1)])
def test_a_bar_with_every_value_empty_is_not_a_bar_of_the_fill(cells, with_bar, tmp_path):
    rows = ['600000.SH,20240614,' + cells]
    fills = [without_facts(), dict(without_facts(), code='000001', market='XSHE'),
             dict(without_facts(), code='000002', market='XSHE')]
    table, report = adapt.adapt_rows(fills, **joined('bars', rows, tmp_path))
    bars = report['bars']
    assert (bars['fills_with_a_bar'], bars['fills_without_a_bar']) == (with_bar, 3 - with_bar)
    assert bars['fields_joined'] == ([] if not with_bar else ['day_high'] if cells.startswith('10.2') else ['prev_close'])


@pytest.mark.parametrize('cells', ['" "," "," "', '"　",,', '," ",'])
def test_a_bar_with_every_value_blank_is_not_a_bar_of_the_fill_and_is_never_stamped(cells, tmp_path):
    table, report = adapt.adapt_rows([without_facts()], **joined('bars', ['600000.SH,20240614,' + cells], tmp_path))
    assert (report['bars']['fills_with_a_bar'], report['bars']['fills_without_a_bar']) == (0, 1)
    # The blank value is still joined as written; the check refuses it, as it refuses the same value written in the
    # fills.
    assert check.check_rows(table.to_records())['stamp'] is None
    blank = next(c.strip('"') for c in cells.split(',') if c)
    assert check.check_rows([dict(GOOD, prev_close=blank)])['stamp'] is None


def test_a_fill_with_its_own_values_still_has_its_bar(tmp_path):
    table, report = adapt.adapt_rows([GOOD], **joined('bars', [JOINS['bars']['valid']], tmp_path))
    assert (report['bars']['fills_with_a_bar'], report['bars']['fills_without_a_bar']) == (1, 0)


@pytest.mark.parametrize('role', ['bars', 'listing'])
def test_a_row_of_blank_cells_is_counted_as_a_code_not_read(role, tmp_path):
    spec = JOINS[role]
    blanks = ','.join(['" "'] * len(spec['header'].split(',')))
    _, report = adapt.adapt_rows([without_facts()], **joined(role, [blanks, spec['blank'], spec['valid']], tmp_path))
    assert report[role]['rows_skipped'] == {'code_not_read': {'rows': 1, 'first_rows': [1]},
                                            'empty_row': {'rows': 1, 'first_rows': [2]}}


# --- a cell without a column name: what counts as empty -------------------------------------------------------
@pytest.mark.parametrize('value', [[], [''], (), {}, 0, False, ' ', '\u3000', b''])
@pytest.mark.parametrize('name', ['', ' '])
def test_an_unnamed_cell_is_empty_only_when_none_or_an_empty_string(name, value):
    rows = [dict(GOOD, **{name: value})]
    report = check.check_rows(rows)
    assert report['stamp'] is None and 'unnamed_column' in json.dumps(report['findings'])
    table, report = adapt.adapt_rows(rows)
    assert report['rows_refused']['unnamed_column']['rows'] == 1
    refused(table)
    spec = JOINS['bars']
    bar = dict(zip(spec['header'].split(','), spec['valid'].split(',')), **{name: value})
    with pytest.raises(ValueError, match='row 1: unnamed_column'):
        adapt.adapt_rows([without_facts()], bars=[bar], bars_format='tushare')


@pytest.mark.parametrize('value,stamped', [(None, True), ('', True), ([], True), ([''], False), (['X'], False)])
def test_a_cell_under_the_key_none_is_empty_when_none_an_empty_string_or_an_empty_list(value, stamped):
    rows = [{**GOOD, None: value}]
    assert (check.check_rows(rows)['stamp'] is not None) == stamped
    table, report = adapt.adapt_rows(rows)
    assert (check.check_rows(table.to_records())['stamp'] is not None) == stamped
    assert ('overflow_cell' in report['rows_refused']) != stamped
