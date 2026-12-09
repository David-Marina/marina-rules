"""Adapter parameter boundaries, declared spellings and conservative join facts."""
import csv
import io
from pathlib import Path

import pytest
from marina_rules_core import adapt, check, read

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
def test_structure_diagnostics_use_independent_channel(reason, tmp_path):
    path = tmp_path/'source.csv'; path.write_bytes(structural_source(reason))
    source = adapt.read_table(path)
    assert 'row_error' not in source[0]
    assert reason in source[0].structure_errors
    table, report = adapt.adapt_rows(source)
    assert reason in table.to_records()[0]['row_error']
    assert report['rows_refused'][reason]['rows'] == 1
    refused(table)


@pytest.mark.parametrize('name', ['overflow_with_note.csv', 'source_error_with_note.csv'])
def test_preserved_error_fixtures(name):
    table, _ = adapt.adapt_files(str(FIXTURES/name))
    refused(table)


def test_source_and_structural_diagnostics_both_survive(tmp_path):
    path=tmp_path/'source.csv'
    path.write_bytes(csv_bytes([dict(GOOD, ROW_ERROR='source says bad')]).rstrip(b'\n')+b',EXTRA\n')
    source=adapt.read_table(path)
    assert source[0]['ROW_ERROR']=='source says bad'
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


@pytest.mark.parametrize('raw,delimiter', [(b'date,code,side,price\n2024-06-14,600000,buy,10\n','tab'),
                                         (b'date\tcode,side,price\n2024-06-14\t600000,buy,10\n','comma')])
def test_delimiter_hint_does_not_offer_map(raw, delimiter, tmp_path):
    path=tmp_path/'source.csv'; path.write_bytes(raw)
    with pytest.raises(ValueError) as error: adapt.adapt_files(str(path), {'delimiter':delimiter})
    assert 'delimiter' in str(error.value) and '--map' not in str(error.value)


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
