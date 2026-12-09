"""Reader exports cannot launder refusals or drop fingerprinted timestamps."""
import ast
import csv
import datetime as dt
import io
import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from marina_rules_core import adapt, check, mcp_server, read
from test_stamp_fingerprint import GOOD
from test_stamp_preservation import csv_bytes

def duplicate_index_refusal():
    reader = csv.DictReader(io.StringIO('datetime,datetime\n2024-06-14,2024-06-15\n'))
    _, rows = read.csv_structure(reader, duplicate_columns={'datetime': 2})
    refusal, = rows[0][1]
    assert refusal.reason == 'duplicate_datetime_disagrees'
    return refusal


# Argument-only refusals use the existing Unread cell transport into a table.
# No case constructs a ReadRow or Table by hand.
CELL_CASES = {
    'duplicate_datetime_disagrees': ('price', duplicate_index_refusal()),
    'bad_type': ('price', []), 'bad_number': ('price', 'NaN'),
    'non_ascii': ('side', '买'), 'bad_date': ('date', '2024-02-30'),
    'foreign_offset': ('date', '2024-06-03T09:30Z'),
    'trailing_text': ('date', '2024-06-03junk'), 'bad_time': ('date', '2024-06-03T25:00'),
    'out_of_range': ('price', '0'), 'bad_integer': ('listing_day_index', '1.5'),
    'bad_enum': ('board', 'unknown'), 'bad_bool': ('st_status', '1.00'),
    'bad_side': ('side', 'short'), 'bad_code': ('code', '???'),
    'exchange_alias_requires_adapter': ('price', read.read_code('000001.SZ')),
    'bad_market': ('market', 'XSHG++XSHE'), 'bad_text': ('memo', '\ud800'),
    'cell_too_long': ('price', '1' * 4097),
    'missing': ('price', read.read_argument_number(None, 'price')),
    'bad_key': ('price', read.read_context_mapping({'bad key': 1})),
    'unknown_registry': ('price', read.read_argument('absent', 'market_prefix')),
}
STRUCTURAL = ('overflow', 'short_row', 'unnamed_column')
REASONS = set(CELL_CASES) | {'overflow_cell', 'short_row', 'unnamed_column'}
EXPORTS = ('mapping', 'records')
TRANSPORTS = ('objects', 'csv')


def transported(records, transport):
    if transport == 'objects':
        return records
    if transport == 'csv':
        stream = io.StringIO(newline='')
        header = list(dict.fromkeys(k for row in records for k in row))
        writer = csv.DictWriter(stream, fieldnames=header, lineterminator='\n')
        writer.writeheader()
        writer.writerows(records)
        return read.read_csv_table(stream.getvalue().encode())
    raise AssertionError(transport)


def named_refusal_cases():
    # Probe every standard column, including every registry context kind, plus
    # uninterpreted text. Unread argument values are a supported cell transport.
    # Keep one real reader-produced example per (column, reason), not one per token.
    cases = {}
    values = [value for _, value in CELL_CASES.values()] + [
        Decimal('NaN'), 10**65,
        dt.datetime(1, 1, 1, tzinfo=dt.timezone(dt.timedelta(hours=23))),
    ]
    # Every produced refusal can itself be carried by the known-cell grammar.
    # Exercise all such reason/column pairs, including structural diagnoses that
    # arrive as cells, while date and opaque columns retain their own type gate.
    values += [u for name in (*CELL_CASES, *STRUCTURAL)
               for u in case_table(name, 'direct')[0].unread]
    for column in (*read.standard_columns(), 'memo'):
        for value in values:
            if isinstance(value, read.Unread):
                value = replace(value, column=column)
            table = read.read_records([dict(GOOD, **{column: value})])
            for refusal in table[0].unread:
                if refusal.column == column:
                    cases.setdefault((column, refusal.reason), value)
    return [(column, reason, value) for (column, reason), value in cases.items()]


def structural_bytes(name, existing=None):
    row = dict(GOOD)
    if existing is not None:
        row['row_error'] = existing
    header, values = list(row), list(row.values())
    if name == 'overflow':
        values.append('EXTRA')
    elif name == 'short_row':
        header.append('fee')
    elif name == 'unnamed_column':
        header.append(''); values.append('orphan')
    else:
        raise AssertionError(name)
    buf = io.StringIO(newline='')
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(header); writer.writerow(values)
    return buf.getvalue().encode()


def case_table(name, provenance):
    if name in STRUCTURAL:
        return read.read_records(csv.DictReader(io.StringIO(structural_bytes(name).decode())),
                                 provenance=provenance)
    key, value = CELL_CASES[name]
    return read.read_records([dict(GOOD, **{key: value})], provenance=provenance)


NAMED_CASES = named_refusal_cases()


def exported(table, form):
    if form == 'mapping':
        return [dict(row) for row in table]
    if form == 'records':
        return table.to_records()
    raise AssertionError(form)


def test_reader_reason_inventory_is_exhaustive():
    """New literal/dynamic Unread reasons require cases. Inspect producers only."""
    tree = ast.parse(Path(read.__file__).read_text())
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == 'read_enum':
            found.add(node.args.defaults[-1].value)
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        position = {'Unread': 2, '_text': 2, 'read_enum': 3}.get(node.func.id)
        if position is None:
            continue
        keyword = [kw.value for kw in node.keywords if kw.arg == 'reason']
        if len(node.args) > position:
            reason = node.args[position]
        elif keyword:
            reason = keyword[0]
        else:
            continue
        if isinstance(reason, ast.Constant):
            found.add(reason.value)
        else:
            assert isinstance(reason, ast.Name) and reason.id == 'reason'
    assert found == REASONS
    assert {column for column, _, _ in NAMED_CASES} == set(read.standard_columns()) | {'memo'}
    assert {reason for _, reason, _ in NAMED_CASES} == REASONS


@pytest.mark.parametrize('name', list(CELL_CASES) + list(STRUCTURAL))
@pytest.mark.parametrize('provenance', ['direct', 'adapted'])
@pytest.mark.parametrize('form', EXPORTS)
@pytest.mark.parametrize('transport', TRANSPORTS)
def test_refusal_export_never_strengthens(name, provenance, form, transport):
    table = case_table(name, provenance)
    reason = 'overflow_cell' if name == 'overflow' else name
    assert reason in {u.reason for r in table for u in r.unread}
    before = check.check_rows(table)
    plain = exported(table, form)
    after = check.check_rows(transported(plain, transport))
    rank = {None: 0, 'as_declared': 1, 'as_inferred': 2, 'verified': 3}
    assert rank[after['stamp_kind']] <= rank[before['stamp_kind']]
    assert after['rows_with_findings'] >= before['rows_with_findings']
    assert before['stamp'] is None and after['stamp'] is None
    assert after['counts'] == {'ROW_INVALID': 1}
    assert plain[0]['row_error']
    if name in STRUCTURAL:
        assert plain[0]['row_error'] == reason
        row = table[0]
        assert 'row_error' in row.keys()
        assert row['row_error'] == dict(row.items())['row_error'] == reason
        assert len(row) == len(dict(row))


@pytest.mark.parametrize('column,reason,value', NAMED_CASES,
                         ids=[column + '-' + reason for column, reason, _ in NAMED_CASES])
@pytest.mark.parametrize('provenance', ['direct', 'adapted'])
@pytest.mark.parametrize('form', EXPORTS)
@pytest.mark.parametrize('transport', TRANSPORTS)
def test_named_refusal_column_transport(column, reason, value, provenance, form, transport):
    table = read.read_records([dict(GOOD, **{column: value})], provenance=provenance)
    assert reason in {u.reason for u in table[0].unread}
    before = check.check_rows(table)
    records = exported(table, form)
    assert reason in records[0]['row_error']
    after = check.check_rows(transported(records, transport))
    assert before['stamp'] is None and after['stamp'] is None
    assert after['counts'] == {'ROW_INVALID': 1}
    assert after['rows_with_findings'] >= before['rows_with_findings']


@pytest.mark.parametrize('column,value', [
    pytest.param('memo', [1, 2], id='memo_list'),
    pytest.param('memo', 'a\ud800', id='memo_surrogate'),
    pytest.param('memo', object(), id='memo_obj'),
    pytest.param('memo', {1}, id='memo_set'),
    pytest.param('contract', [1], id='contract_list'),
    pytest.param('contract', 'a\ud800', id='contract_surrogate'),
])
@pytest.mark.parametrize('provenance', ['direct', 'adapted'])
@pytest.mark.parametrize('form', EXPORTS)
@pytest.mark.parametrize('transport', TRANSPORTS)
def test_unreadable_context_objects_never_stamp(column, value, provenance, form, transport):
    table = read.read_records([dict(GOOD, **{column: value})], provenance=provenance)
    report = check.check_rows(transported(exported(table, form), transport))
    assert report['stamp'] is None and report['counts'] == {'ROW_INVALID': 1}


@pytest.mark.parametrize('name', STRUCTURAL)
@pytest.mark.parametrize('provenance', ['direct', 'adapted'])
@pytest.mark.parametrize('form', EXPORTS)
def test_existing_row_error_is_combined(name, provenance, form):
    table = read.read_records(csv.DictReader(io.StringIO(structural_bytes(name, 'source refused').decode())),
                              provenance=provenance)
    reason = 'overflow_cell' if name == 'overflow' else name
    plain = exported(table, form)
    assert plain[0]['row_error'] == 'source refused; ' + reason
    assert check.check_rows(plain)['stamp'] is None


def test_row_error_reason_order_and_deduplication():
    # Non-lexical named refusals, followed by a repeated structural reason.
    row = {'side': 'short', 'price': 'NaN',
           **{k: v for k, v in GOOD.items() if k not in ('side', 'price')},
           'row_error': 'source refused'}
    records = csv_bytes([row]).decode().splitlines()
    table = read.read_csv_table((records[0] + ',,\n' + records[1] + ',a,b,extra\n').encode())
    assert [u.reason for u in table[0].unread] == [
        'bad_side', 'bad_number', 'overflow_cell', 'unnamed_column', 'unnamed_column']
    for form in EXPORTS:
        assert exported(table, form)[0]['row_error'] == 'source refused; bad_number; bad_side; overflow_cell; unnamed_column'


@pytest.mark.parametrize('form', EXPORTS)
@pytest.mark.parametrize('transport', TRANSPORTS)
def test_refused_row_error_diagnostic_is_combined(form, transport):
    table = read.read_records([dict(GOOD, row_error=['source refused'], side='short')])
    diagnostic = next(u.raw for u in table[0].unread if u.column == 'row_error')
    records = exported(table, form)
    assert records[0]['row_error'] == diagnostic + '; bad_side; bad_type'
    assert check.check_rows(transported(records, transport))['stamp'] is None


@pytest.mark.parametrize('name', STRUCTURAL)
@pytest.mark.parametrize('existing', ['', 'source refused'])
def test_adapt_output_csv_keeps_structural_refusals(name, existing, tmp_path, capsys):
    source, output = tmp_path / 'source.csv', tmp_path / 'output.csv'
    source.write_bytes(structural_bytes(name, existing))
    assert adapt.main([str(source), '-o', str(output)]) == 0
    captured = capsys.readouterr()
    adapter_report = json.loads(captured.err)
    table = read.read_csv_table(output.read_bytes())
    reason = 'overflow_cell' if name == 'overflow' else name
    assert table[0]['row_error'] == (existing + '; ' if existing else '') + reason
    report = check.check_rows(table)
    assert report['counts'] == {'ROW_INVALID': 1} and report['stamp'] is None
    assert adapter_report['rows_refused'].get('row_error') == {
        'rows': 1, 'first_rows': [1], 'row_numbers': [1]}


def test_adapt_report_agrees_with_written_rows(tmp_path, capsys):
    source, output, report_path = (tmp_path / name for name in ('source.csv', 'out.csv', 'report.json'))
    rows = [GOOD, dict(GOOD, side='not-a-side'), dict(GOOD, row_error='source refused'),
            dict(GOOD, turnover='1', quantity='1000')]
    rows += [dict(GOOD, st_status='1.00') for _ in range(12)]
    header = list(dict.fromkeys(k for row in rows for k in row))
    rows = [{key: row.get(key, '') for key in header} for row in rows]
    text = csv_bytes(rows).decode().splitlines()
    source.write_text('\n'.join([*text, text[1] + ',overflow', ','.join(text[1].split(',')[:-1])]) + '\n')
    assert adapt.main([str(source), '-o', str(output), '--report', str(report_path)]) == 0
    capsys.readouterr()
    report = json.loads(report_path.read_text())
    written = list(csv.DictReader(io.StringIO(output.read_text())))
    refused = [i for i, row in enumerate(written, 1) if row['row_error']]
    assert refused == list(range(2, 19))
    assert report['rows_refused']['row_error'] == {
        'rows': len(refused), 'first_rows': refused[:10], 'row_numbers': refused}
    checked = check.check_rows(read.read_csv_table(output.read_bytes()))
    assert checked['counts'] == {'ROW_INVALID': len(refused)} and checked['stamp'] is None


@pytest.mark.parametrize('value', ['2024-06-03T09:31:01.123456+08:00',
    '2024-06-03 09:32', dt.datetime(2024, 6, 3, 9, 33, 12, 987654)])
@pytest.mark.parametrize('form', EXPORTS)
def test_clean_export_retains_exact_stamp_with_time(value, form):
    table = read.read_records([dict(GOOD, date=value, memo=' a\tline\n', fee=Decimal('5.1234567890123456789')),
                               dict(GOOD, code='600002', date='2024-06-03T14:59:59')])
    before = check.check_rows(table)
    assert before['stamp_kind'] == 'verified'
    plain = exported(table, form)
    assert plain[0]['date'] == table[0].trade_time
    assert check.check_rows(plain)['stamp'] == before['stamp']


@pytest.mark.parametrize('provenance', ['x', '', None])
def test_invalid_provenance_is_refused(provenance):
    row = read.read_records([GOOD])[0]
    with pytest.raises(ValueError, match='unknown row provenance'):
        replace(row, provenance=provenance)
    with pytest.raises(ValueError, match='unknown table provenance'):
        read.Table(tuple(row.cells), (row,), provenance=provenance)


@pytest.mark.parametrize('code,phrase', [('SH600001.SZ', 'names two exchanges'),
                                        ('XSHG600001.SH', 'names one exchange twice')])
def test_two_affixes_do_not_pick_an_exchange(code, phrase):
    report = check.check_rows([dict(GOOD, code=code)])
    detail = report['findings'][0]['detail']
    assert phrase in detail and detail.count(phrase) == 1
    assert 'with market=' not in detail and 'write 600001.' not in detail
    assert report['stamp'] is None


@pytest.mark.parametrize('key,flag,value', [('top_codes', '--top-codes', '20'),
                                           ('band_tolerance_pct', '--band-tolerance-pct', '0')])
def test_text_options_discard_outer_blanks_at_all_three_entries(key, flag, value, tmp_path, capsys):
    expected = check.check_rows([GOOD], **{key: value})
    padded = ' \t' + value + '\t '
    assert check.check_rows([GOOD], **{key: padded}) == expected
    assert mcp_server.check_fills([GOOD], **{key: padded}) == expected
    path = tmp_path / 'fills.csv'; path.write_bytes(csv_bytes([GOOD]))
    assert check.main([str(path), flag + '=' + padded]) == 0
    import json
    assert json.loads(capsys.readouterr().out) == expected


def test_incomplete_is_an_internal_invariant_not_a_public_reason(monkeypatch):
    # Pre-check refusals have findings; _check_one's early returns add findings;
    # success returns nonempty flags and the date was already required.
    from test_stamp_transition import CASES
    for case in CASES:
        if 'error' in case:
            continue
        try:
            rows = read.read_csv_table(case['csv'].encode()) if 'csv' in case else case['rows']
            report = check.check_rows(rows, **case['options'])
        except read.InputUnreadable:
            continue
        assert not (report['stamp_withheld'] or '').startswith('INCOMPLETE')
        if not report['findings']:
            assert sum(report['rows_by_basis'].values()) == report['rows']
    monkeypatch.setattr(check, '_check_one', lambda *args: {})
    with pytest.raises(AssertionError, match='clean row lacks a checked basis'):
        check.check_rows([GOOD])


@pytest.mark.parametrize('form', EXPORTS)
@pytest.mark.parametrize('sliced', [False, True])
def test_clean_export_keeps_declared_empty_columns(form, sliced):
    rows = [dict(GOOD, date='2024-06-03T09:31'), dict(GOOD, code='600002', memo='text')]
    table = read.read_records(rows, header=[*GOOD, 'memo', 'empty_column', ''])
    if sliced:
        table = table[:1]
    before = check.check_rows(table)
    assert before['stamp_kind'] == 'verified'
    assert check.check_rows(exported(table, form))['stamp'] == before['stamp']
