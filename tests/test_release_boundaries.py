"""Explicit source facts and consistent input boundaries."""
import csv
import datetime as dt
import io
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import marina_rules_core as mr
from marina_rules_core import adapt, check, cli, contract, diff, mcp_server, read, registry

ROOT = Path(__file__).resolve().parents[1]
GOOD = dict(date='2024-06-14', code='600000', side='buy', price='10', prev_close='10', scope='main_board',
            market='XSHG', board='main_board', st_status='false', listing_day_index='100')
RANK = {None: 0, 'as_declared': 1, 'as_inferred': 2, 'verified': 3}


def csv_bytes(rows):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, list(rows[0]), lineterminator='\n')
    writer.writeheader(); writer.writerows(rows)
    return stream.getvalue().encode()


ALIASES = {}
for formats in (adapt.FILL_FORMATS, adapt.BAR_FORMATS, adapt.LISTING_FORMATS, adapt.ST_FORMATS):
    for spec in formats.values():
        for field, names in spec['columns'].items():
            target = 'market' if field == 'exchange' else field
            if target in read.standard_columns():
                for name in names:
                    if name.strip().lower() not in read.standard_columns():
                        ALIASES.setdefault(name, target)


@pytest.mark.parametrize('name,target', sorted(ALIASES.items()))
def test_aliases_refused_by_every_direct_entrance(name, target, tmp_path, capsys):
    rows = [dict(GOOD, **{name: 'true'})]
    outputs = [check.check_rows(rows), mcp_server.check_fills(rows),
               check.check_table(read.read_records(rows), read.read_check_options())]
    path = tmp_path / 'fills.csv'; path.write_bytes(csv_bytes(rows))
    assert check.main([str(path)]) == 1
    outputs.append(json.loads(capsys.readouterr().out))
    for out in outputs:
        assert out['stamp'] is None and out['counts']['COLUMN_NAME_AMBIGUOUS'] == 1
        assert repr(target) in out['findings'][0]['detail'] and 'adapt / --format' in out['findings'][0]['detail']
    assert outputs.count(outputs[0]) == len(outputs)


@pytest.mark.parametrize('name', ['is_st', 'isST', 'ipo_date', 'listed_date'])
def test_material_alias_facts_are_not_ignored(name):
    row = dict(GOOD, price='10.90')
    row.pop('listing_day_index' if 'date' in name else 'st_status')
    row[name] = '2024-06-14' if 'date' in name else 'true'
    assert check.check_rows([row])['counts']['COLUMN_NAME_AMBIGUOUS'] == 1
    out = check.check_rows(adapt.adapt_rows([row])[0])
    assert 'SCOPE_CONTEXT_CONFLICT' in out['counts'] and 'COLUMN_NAME_AMBIGUOUS' not in out['counts']


def test_unknown_columns_still_affect_fingerprint():
    a, b = [check.check_rows([dict(GOOD, memo=value)]) for value in ('one', 'two')]
    assert a['stamp_kind'] == b['stamp_kind'] == 'verified' and a['stamp'] != b['stamp']
    assert check.check_rows([GOOD])['counts'] == {}


@pytest.mark.parametrize('missing', [('board',), ('market',), ('board', 'market')])
def test_adapter_cannot_promote_code_inference(missing, tmp_path, capsys):
    rows = [{k: v for k, v in GOOD.items() if k not in missing}]
    before = check.check_rows(rows)
    assert before['stamp_kind'] == 'as_inferred'
    table, report = adapt.adapt_rows(rows)
    assert all(table.to_records()[0][key] == '' for key in missing)
    assert 'code_allocation' not in report['conversions']
    assert RANK[check.check_rows(table.to_records())['stamp_kind']] <= RANK[before['stamp_kind']]
    source, output = tmp_path / 'source.csv', tmp_path / 'output.csv'
    source.write_bytes(csv_bytes(rows))
    assert adapt.main([str(source), '-o', str(output)]) == 0
    capsys.readouterr()
    assert RANK[check.check_rows(read.read_csv_table(output))['stamp_kind']] <= RANK[before['stamp_kind']]


@pytest.mark.parametrize('offset', ['', '+08:00', '+08', '+0800'])
@pytest.mark.parametrize('time', ['09:31', '09:31:02', '09:31:02.123456'])
def test_explicit_timestamp_grammar(offset, time):
    value = '2024-06-14T' + time + offset
    clock = '09:31:00.000000' if len(time) == 5 else '09:31:02.000000' if len(time) == 8 else time
    expected = '2024-06-14T' + clock + '+08:00'
    assert read.read_trade_date(value, complete=True) == expected
    assert read.require(read.read_argument_date(value)) == '2024-06-14'
    assert adapt.adapt_rows([dict(GOOD, date=value)])[0].to_records()[0]['date'] == expected
    assert mr.rule_at('stamp_duty_sell', value) == 0.0005


@pytest.mark.parametrize('tail', ['T25:00', 'T09:61', 'T09:31:60', 'T09:31:00.1234567', 'T09:31Z', 'junk'])
def test_invalid_time_never_disappears(tail):
    value = '2024-06-14' + tail
    assert isinstance(read.read_trade_date(value), read.Unread) and adapt.to_iso(value) is None
    assert check.check_rows(adapt.adapt_rows([dict(GOOD, date=value)])[0])['stamp'] is None


def test_timestamp_survives_daily_join_and_affects_stamp():
    value = dt.datetime(2024, 6, 13, 20, 31, tzinfo=dt.timezone.utc)
    table, _ = adapt.adapt_rows([dict(GOOD, date=value, prev_close='')],
                               bars=[dict(code='600000', date='2024-06-14', prev_close='10')])
    rows = table.to_records()
    assert rows[0]['date'] == '2024-06-14T04:31:00.000000+08:00' and rows[0]['prev_close'] == '10'
    before = check.check_rows(rows)
    rows[0]['date'] = '2024-06-14T04:32:00.000000+08:00'
    assert before['stamp_kind'] == 'verified' and check.check_rows(rows)['stamp'] != before['stamp']


@pytest.mark.parametrize('place', ['header', 'date', 'memo', 'end'])
def test_nul_is_always_a_file_error(place, tmp_path, capsys):
    raw = csv_bytes([GOOD])
    if place == 'header': raw = raw.replace(b'date,', b'da\x00te,')
    elif place == 'date': raw = raw.replace(b'2024-06-14', b'2024-06-14\x00')
    elif place == 'memo': raw = csv_bytes([dict(GOOD, memo='\x00')])
    else: raw += b'\x00'
    path = tmp_path / 'fills.csv'; path.write_bytes(raw)
    for fn in (read.read_csv_table, adapt.read_table):
        with pytest.raises(ValueError, match='^CSV contains NUL byte$'): fn(path)
    for args in ([str(path)], [str(path), '--format', 'generic']):
        assert check.main(args) == 2
        captured = capsys.readouterr()
        assert captured.out == '' and captured.err == 'marina-check: CSV contains NUL byte\n'
    assert adapt.main([str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == '' and captured.err == 'marina-rules adapt: CSV contains NUL byte\n'
    assert check.check_rows([dict(GOOD, memo='\x00')])['stamp_kind'] == 'verified'


@pytest.mark.parametrize('key', [k for k in registry.context_names() if registry.context_key(k).type == 'bool'])
@pytest.mark.parametrize('value', ['true', 'false', 'TRUE', 'yes', 0, 1])
def test_context_requires_actual_bool(key, value):
    for fn in (contract.resolve, mcp_server.resolve):
        with pytest.raises(ValueError, match=key):
            fn('price_limit_pct', '2024-06-14', 'main_board', 'XSHG', context={key: value})


@pytest.mark.parametrize('text', ['1', '0', 'TRUE', 'False', 'yes', 'garbage'])
def test_cli_context_requires_lowercase_bool(text, capsys):
    assert cli.main(['query', 'price_limit_pct', '2024-06-14', 'st_main', 'XSHG',
                     '--context', 'board=main_board,st_status=' + text]) == 2
    captured = capsys.readouterr()
    assert not captured.out and len(captured.err.splitlines()) == 1


def test_valid_context_has_identical_answers(capsys):
    for text, value, scope in [('true', True, 'st_main'), ('false', False, 'main_board')]:
        context = {'board': 'main_board', 'st_status': value, 'listing_day_index':100}
        expected = contract.resolve('price_limit_pct', '2024-06-14', scope, 'XSHG', context=context)
        assert expected['status'] == 'DETERMINED'
        assert mcp_server.resolve('price_limit_pct', '2024-06-14', scope, 'XSHG', context=context) == dict(expected, citation=mr.citation())
        assert cli.main(['query', 'price_limit_pct', '2024-06-14', scope, 'XSHG', '--context',
                         'board=main_board,listing_day_index=100,st_status=' + text]) == 0
        assert json.loads(capsys.readouterr().out) == expected


def test_report_partitions_and_adapter_reason_counts():
    rows = [GOOD, dict(GOOD, code='600001', fee='1', turnover='1000'),
            dict(GOOD, code='159919', market='', scope='etf', board='', st_status='', listing_day_index=''),
            dict(GOOD, code='113001', market='', scope='convertible_bond', board='', st_status='', listing_day_index=''),
            dict(GOOD, code='600002', price='bad')]
    result = check.check_rows(rows, per_row=True)
    refused = {f['row'] for f in result['findings'] if f['check'] in check.PRECHECK_REFUSALS}
    assert result['counts']['MARKET_REQUIRED'] == 2
    for kind in ('fee_check', 'tick_check'):
        assert len(rows) == result[kind]['rows_checked'] + result[kind]['rows_not_checked'] + len(refused)
        assert all(code in result[kind]['note'] for code in check.PRECHECK_REFUSALS)
    assert len(rows) == sum(result['rows_by_basis'].values()) + len(refused)
    table, report = adapt.adapt_rows([dict(GOOD, fee='1.123456789'), dict(GOOD, fee='-5', share_reform_completed='on')])
    assert report['rows_refused']['row_error']['rows'] == 2
    assert report['rows_refused']['bad_number']['rows'] == 2 and report['rows_refused']['bad_bool']['rows'] == 1
    assert all(u.reason in report['rows_refused'] for row in table for u in row.unread)


@pytest.mark.parametrize('market,scope,rule,start', [('BJSE','bse_stock','price_limit_pct','2021-01-01'),
    ('XSHG','main_board','session_schedule','2024-01-01'), ('XSHG+XSHE','stock','stamp_duty_sell','2004-01-01')])
def test_every_gap_has_same_fields(market, scope, rule, start):
    gaps = mr.coverage(market, scope, [rule], start, '2025-01-01')['gaps']
    assert gaps
    for gap in gaps:
        assert set(gap) == {'rule','market','reason_code','from','to','known_gap_ids','known'}
        assert gap['market'] in market.split('+') and gap['reason_code'] in ('EXCHANGE_NOT_OPEN','MISSING_EXCHANGE')


@pytest.mark.parametrize('path', sorted(p for p in (ROOT/'examples').glob('*.py') if 'scripts' not in p.read_text()))
def test_standalone_example_exits_successfully(path):
    result = subprocess.run([sys.executable, '-B', str(path)], cwd=ROOT,
                            env=dict(os.environ, PYTHONPATH=str(ROOT/'src')), text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    if path.name == 'agent_walkthrough.py':
        assert 'scope lof_gold: ValueError' in result.stdout and "naive (fees under 'chinext'): partial" in result.stdout


def test_skill_stopping_templates_match_answers():
    text = (ROOT/'SKILL.md').read_text()
    with pytest.raises(ValueError, match='unknown scope'):
        mr.coverage('XSHG','unicorn',['price_limit_pct'],'2024-01-01','2025-01-01')
    assert 'Scope `unicorn` raises `ValueError`' in text
    result = mr.coverage('XSHG','main_board',['session_schedule'],'2024-01-01','2025-01-01')
    assert result['status'] == 'unsupported' and result['gaps'][0]['reason_code'] == 'MISSING_EXCHANGE'
    assert mr.coverage('XSHG','reits',['price_limit_pct'],'2024-01-01','2025-01-01')['status'] == 'complete'
    assert 'REIT price limits on XSHG in 2024 are `complete`' in text


def test_diagnostics_describe_actual_invalid_cells():
    for change in ({'market':'XSHE'}, {'list_date':'2025-01-01'}, {'fee':'bad'}):
        result = check.check_rows([dict(GOOD, **change)])
        assert result['counts']['ROW_INVALID'] and not result['findings'][0]['detail'].startswith('need date, code, side')
    assert check.check_rows([dict(GOOD, price='bad')])['findings'][0]['detail'].startswith('need date, code, side')
    raw = dt.datetime(2024,6,14,9,31,tzinfo=dt.timezone.utc)
    with pytest.raises(ValueError) as error: mr.rule_at('stamp_duty_sell', raw)
    assert 'raw=2024-06-14T09:31:00+00:00' in str(error.value)


def test_new_scope_exclusions_leave_existing_queries_unchanged(tmp_path, monkeypatch):
    from copy import deepcopy
    import shutil
    from test_diff_scope_routes import answer
    from test_diff_registry import edit, behavioral
    roots = [tmp_path/'old', tmp_path/'new']
    for root in roots: shutil.copytree(mr.DATA_DIR, root)
    def add(doc):
        doc['scopes']['new_scope'] = deepcopy(doc['scopes']['main_board'])
        doc['scopes']['main_board']['excludes'].append('new_scope')
    edit(roots[1], 'cn/scopes.yaml', add)
    for day in ('2008-01-01', '2020-06-01', '2024-06-14'):
        call = lambda: behavioral(contract.resolve('price_limit_pct', day, 'main_board', 'XSHG',
                                                   context={'board':'main_board', 'st_status':False, 'listing_day_index':100}))
        before, after = [answer(root, monkeypatch, call) for root in roots]
        assert before == after and before['status'] == 'DETERMINED'
    result = diff.diff_rules(*(str(root) for root in roots))
    assert any(c['record_id'].endswith('#main_board') for c in result['changes'])
    assert result['rerun_all_dates'] == []
    assert result['rerun_intervals'] == []
    # Removing an old exclusion or changing another field remains a full rerun.
    edit(roots[1], 'cn/scopes.yaml', lambda doc: doc['scopes']['main_board']['asserts'].update(st_status=True))
    assert diff.diff_rules(*(str(root) for root in roots))['rerun_all_dates']


def test_comparison_text_is_compact_and_market_specific(tmp_path, capsys):
    from test_diff_registry import pair, edit
    roots = pair(tmp_path)
    assert diff.main([str(roots[0]), str(roots[1])]) == 0
    assert 'summary: no changes' in capsys.readouterr().out
    edit(roots[1], 'scopes.yaml', lambda d: d['scopes']['stock'].update(requires=['board']))
    assert diff.main([str(roots[0]), str(roots[1])]) == 0
    text = capsys.readouterr().out
    rows = [line for line in text.splitlines() if line.startswith('  scope_constraints ')]
    assert len(rows) == 1 and 'XSHE+XSHG/stock/all' in rows[0]
    assert 'requires:' in rows[0] and 'description:' not in rows[0] and 'None' not in text
    assert diff.main(['--unknown']) == 2
    assert capsys.readouterr().err.startswith('marina_rules.diff:')


def test_migration_text_discloses_uncompared_answers(tmp_path, capsys):
    import yaml
    from test_diff_registry import pair, declare_cn_tracking, market_doc
    roots = pair(tmp_path)
    declare_cn_tracking(roots[1])
    (roots[1]/'markets.yaml').write_text(yaml.safe_dump(market_doc('2020-01-02')))
    assert diff.main([str(root) for root in roots]) == 0
    assert ('registry files introduced by this migration are not compared; answers that depend on them may differ, '
            'see the changelog of the newer version') in capsys.readouterr().out
    assert diff.diff_rules(*(str(root) for root in roots))['schema_migration']['registry_answers_compared'] is False


# Declared spelling conversions and selected-format column semantics are distinct.
CORPUS_CONVERSIONS = {
    'tests/fixtures/source_preservation/turnover_form_feed.csv': 'existing Unicode White_Space conversion: U+000C',
    'tests/fixtures/adapter_formats/generic.csv': 'generic declares .SH code affixes and 0/1 ST flags',
    'tests/fixtures/source_preservation/fills_own_list_date_differs.csv': 'generic declares .SH code affixes',
}


CORPUS_FORMAT_COLUMNS = {
    'tests/fixtures/input_boundaries/unused_amount.csv':
        'generic does not read the amount alias declared by gm/backtrader',
}


@pytest.mark.parametrize('source', sorted((ROOT/'examples').rglob('*.csv')) +
                         sorted((ROOT/'tests/fixtures').rglob('*.csv')),
                         ids=lambda p: str(p.relative_to(ROOT)))
def test_standard_source_file_corpus_never_promotes_inference(source, tmp_path, capsys):
    try:
        before = check.check_rows(read.read_csv_table(source))['stamp_kind']
    except read.InputUnreadable:
        before = None
    output = tmp_path/'out.csv'
    try:
        converted, report = adapt.adapt_files(str(source), {})
    except (ValueError, UnicodeError):
        assert adapt.main([str(source), '-o', str(output)]) == 2
        assert not output.exists()
        return
    assert adapt.main([str(source), '-o', str(output)]) == 0
    capsys.readouterr()
    after = [check.check_rows(converted.to_records())['stamp_kind'],
             check.check_rows(read.read_csv_table(output))['stamp_kind']]
    records = adapt.read_table(str(source))
    via_rows, _ = adapt.adapt_rows(records)
    after.append(check.check_rows(via_rows.to_records())['stamp_kind'])
    if str(source.relative_to(ROOT)) in CORPUS_CONVERSIONS:
        assert before is None and after == ['as_inferred'] * 3
    elif str(source.relative_to(ROOT)) in CORPUS_FORMAT_COLUMNS:
        assert 'amount' in report['columns_not_used']
        # Scope and market are explicit; status facts are absent, so only a declaration is checked.
        assert before is None and after == ['as_declared'] * 3
    else:
        assert all(RANK[kind] <= RANK[before] for kind in after), source


@pytest.mark.parametrize('code', ['600000.XSHG', 'XSHG600000'])
def test_explicit_code_exchange_does_not_create_a_market_cell(code):
    row = dict(GOOD, code=code)
    del row['market']
    before = check.check_rows([row])
    table, _ = adapt.adapt_rows([row])
    output = table.to_records()
    assert output[0]['market'] == '' and output[0]['code'] == '600000.XSHG'
    assert before['stamp_kind'] == check.check_rows(output)['stamp_kind'] == 'as_inferred'


def test_large_version_digits_ignore_interpreter_integer_limit():
    import marina_rules
    text = '1' + '0' * 5000 + '.0.0'
    expected = (10 ** 5000, 0, 0)
    assert mr._parse_code_version(text) == expected
    assert marina_rules._parse_code_version(text) == expected
    from marina_rules_core.equity import parse_context_value
    with pytest.raises(ValueError, match='exceeds 4096'):
        parse_context_value('listing_day_index', '1' * 5000)


def test_missing_st_table_member_never_becomes_false():
    source = dict(GOOD)
    source.pop('st_status')
    source.pop('scope')
    table, report = adapt.adapt_rows([source], st=[dict(code='600001', date=source['date'], st='true')])
    assert table.to_records()[0]['st'] == ''
    assert report['st']['fills_st_unknown'] == 1
    assert 'st_absence' not in report['conversions']
    assert check.check_rows(table.to_records())['stamp_kind'] is None
    explicit, _ = adapt.adapt_rows([source], st=[dict(code=source['code'], date=source['date'], st='false')])
    assert explicit.to_records()[0]['st'] == 'false'


@pytest.mark.parametrize('until', ['20240614', '2024-W24-5', '2024-06-14T09:31', '2024-02-30'])
def test_coverage_report_date_argument_has_explicit_grammar(until, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location('coverage_report_date_probe', ROOT/'scripts/coverage_report.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, 'load', lambda _: {})
    with pytest.raises(ValueError, match='bad_date|bad_time'):
        module.run(until)


def test_adapter_reason_counts_unique_rows_across_stages():
    rows = [dict(GOOD, row_error='bad_number', fee='-5') for _ in range(12)]
    _, report = adapt.adapt_rows(rows)
    assert report['rows_refused']['bad_number'] == {'rows': 12, 'first_rows': list(range(1, 11))}
    assert report['rows_refused']['row_error']['rows'] == 12


@pytest.mark.parametrize('column,reason', [('price','cell_too_long'), ('fee','cell_too_long'),
    ('code','bad_code'), ('date','bad_date'), ('side','cell_too_long'), ('listing_day_index','cell_too_long')])
def test_adapter_large_python_integers_are_refused_as_cells(column, reason):
    table, report = adapt.adapt_rows([dict(GOOD, **{column: 10**5000})])
    row = table.to_records()[0]
    assert row[column] == '1' + '0' * 5000
    assert reason in row['row_error']
    assert report['rows_refused'][reason]['rows'] == 1
    assert check.check_rows(row for row in table.to_records())['stamp'] is None


@pytest.mark.parametrize('role,name', [
    ('fills', name) for name in ('is-st', 'Is ST', 'list-date', 'IPO Date')
] + [('bars', name) for name in ('is-st', 'Is ST', 'prev-close', 'Day High')]
  + [('listing', name) for name in ('list-date', 'IPO Date', 'listed-date', 'row-error')]
  + [('st', name) for name in ('is-st', 'Is ST', 'trade-date', 'row-error')])
def test_adapter_rejects_unread_similar_columns(role, name, tmp_path, capsys):
    row = dict(code='600000', date='2024-06-14')
    if role == 'listing':
        row = dict(code='600000', list_date='2000-01-01')
        if name in ('list-date', 'IPO Date', 'listed-date'):
            del row['list_date']
    if role == 'fills':
        row = dict(GOOD)
    row[name] = 'true'
    kwargs = {} if role == 'fills' else {role: [row]}
    with pytest.raises(read.InputUnreadable, match='COLUMN_NAME_AMBIGUOUS|more than once'):
        adapt.adapt_rows([row] if role == 'fills' else [GOOD], **kwargs)
    source = tmp_path/'source.csv'
    source.write_bytes(csv_bytes([row]))
    fills = source
    args = []
    if role != 'fills':
        fills = tmp_path/'fills.csv'; fills.write_bytes(csv_bytes([GOOD]))
        args = ['--' + role, str(source)]
    output = tmp_path/'output.csv'
    assert adapt.main([str(fills), *args, '-o', str(output)]) == 2
    assert not output.exists()


@pytest.mark.parametrize('market', ['XHKG', 'XNAS', 'XSHGG', ' XHKG ', 'X SHG'])
def test_adapter_preserves_unread_exchange(market):
    table, _ = adapt.adapt_rows([dict(GOOD, market=market)])
    assert table.to_records()[0]['market'] == market
    assert check.check_rows(table.to_records())['stamp'] is None


@pytest.mark.parametrize('name', ['row_error', 'ROW_ERROR', 'Row_Error'])
def test_adapter_preserves_source_row_error(name):
    table, _ = adapt.adapt_rows([dict(GOOD, **{name: 'bad'})])
    assert table.to_records()[0]['row_error'] == 'bad'
    assert check.check_rows(table.to_records())['stamp'] is None


@pytest.mark.parametrize('raw', [b'date,Date\n2024-06-14,2024-06-14\n', b'date,code\n"unclosed,600000\n',
                              b'date,code\n2024-06-14,\xff\n'])
def test_csv_structure_refused_identically(raw, tmp_path):
    path = tmp_path/'source.csv'; path.write_bytes(raw)
    messages = []
    for fn in (read.read_csv_table, adapt.read_table):
        with pytest.raises(read.InputUnreadable) as exc:
            fn(path)
        messages.append(str(exc.value))
    assert messages[0] == messages[1]


@pytest.mark.parametrize('encoding', ['utf-16', 'utf-16-le', 'utf-16-be'])
def test_utf16_diagnostic_is_not_nul(encoding, tmp_path, capsys):
    path = tmp_path/'source.csv'; path.write_bytes('date,code\n2024-06-14,600000\n'.encode(encoding))
    for fn in (read.read_csv_table, adapt.read_table):
        with pytest.raises(read.InputUnreadable, match=r'not UTF-8 \(UTF-16\?\)'):
            fn(path)
    assert check.main([str(path)]) == adapt.main([str(path)]) == 2
    assert 'NUL byte' not in capsys.readouterr().err


def test_selected_format_does_not_claim_other_format_aliases():
    table, report = adapt.adapt_rows([dict(GOOD, amount='1000')])
    assert 'amount' in report['columns_not_used']
    assert table.to_records()[0]['turnover'] == ''


def test_alias_diagnostics_preserve_all_format_meanings(monkeypatch):
    result = check.check_rows([dict(GOOD, amount='1000', time='09:31')])
    detail = ' '.join(f['detail'] for f in result['findings'])
    assert "--format gm reads it as 'turnover'" in detail
    assert "--format backtrader reads it as 'quantity'" in detail
    assert 'name Marina does not use' in detail and 'combined with the day' in detail
    monkeypatch.setitem(adapt.FILL_FORMATS, 'synthetic', {'columns': {'quantity': ('pre-close',)}})
    detail = check.check_rows([dict(GOOD, pre_close='10')])['findings'][0]['detail']
    assert "resembles 'pre-close', which --format synthetic reads as 'quantity'" in detail
    assert "--format generic reads it as 'prev_close'" in detail


@pytest.mark.parametrize('key', list(registry.context_names()))
def test_registered_context_argument_types(key, capsys):
    info = registry.context_key(key)
    valid = {'bool': False, 'int': info.minimum, 'enum': next(iter(info.values), ''), 'str': 'text'}[info.type]
    assert read.require(read.read_context_mapping({key: valid})) == {key: valid}
    invalid = {'bool': ['false', 1], 'int': ['100', 100.0, True],
               'enum': ['UNREGISTERED', 1], 'str': []}[info.type]
    for value in invalid:
        for fn in (contract.resolve, mcp_server.resolve):
            with pytest.raises(ValueError, match=key):
                fn('price_limit_pct', '2024-06-14', 'main_board', 'XSHG', context={key: value})
    texts = {'bool': ['TRUE', '0'], 'int': ['1_0', '００１', '1.0', '+1'],
             'enum': ['UNREGISTERED'], 'str': []}[info.type]
    for text in texts:
        assert cli.main(['query', 'price_limit_pct', '2024-06-14', 'main_board', 'XSHG',
                         '--context', key + '=' + text]) == 2
        assert not capsys.readouterr().out


def test_numpy_bool_diagnostic_without_numpy_dependency():
    with pytest.raises(ValueError, match=r'bool\(x\)'):
        read.require(read.read_context_mapping({'st_status': object()}))


def test_st_help_explains_unknown_and_relaxed_exit():
    table, report = adapt.adapt_rows([{k: v for k, v in GOOD.items() if k not in ('scope', 'st_status')}],
                                    st=[dict(code='600001', date='2024-06-14')])
    assert '--assume-not-st' in report['st']['hint'] and 'true/false' in report['st']['hint']
    result = check.check_rows(table)
    assert result['counts']['SCOPE_UNDETERMINED'] == 1
    assert '--assume-not-st' in result['hints'][0]['detail']
    assert all('absence is unknown' in spec['title'] for spec in adapt.ST_FORMATS.values())


@pytest.mark.parametrize('args', [[], ['--help'], *[[cmd, '--help'] for cmd in
    ('check', 'adapt', 'query', 'fees', 'rules', 'scopes', 'capabilities', 'schema', 'version', 'skill', 'mcp')]])
def test_every_command_help_is_plain_text(args, capsys):
    assert cli.main(args) == 0
    assert '``' not in capsys.readouterr().out


def test_readme_csv_example_executes(monkeypatch):
    text = (ROOT/'docs/CHECKER.md').read_text()
    marker = 'Read a CSV file with its structural checks intact:'
    block = text.split(marker, 1)[1].split('```python', 1)[1].split('```', 1)[0]
    monkeypatch.chdir(ROOT)
    exec(compile(block, 'README CSV example', 'exec'), {})


def test_library_runpy_keeps_importerror(tmp_path):
    import shutil
    for package in ('marina_rules', 'marina_rules_core'):
        shutil.copytree(ROOT/'src'/package, tmp_path/package)
    shutil.copytree(ROOT/'data', tmp_path/'marina_rules/data')
    (tmp_path/'marina_rules/data/MIN_CODE_VERSION').write_text('99.0.0\n')
    script = "import runpy\ntry:\n runpy.run_module('marina_rules.diff')\nexcept ImportError as exc:\n assert type(exc).__name__ == 'IncompatibleData'\nelse:\n raise AssertionError('expected ImportError')\n"
    result = subprocess.run([sys.executable, '-B', '-c', script], cwd=tmp_path,
                            env=dict(os.environ, PYTHONPATH=str(tmp_path)), capture_output=True, text=True)
    assert result.returncode == 0 and not result.stderr


@pytest.mark.parametrize('key', [k for k in registry.context_names() if registry.context_key(k).type == 'int'])
def test_cli_context_integer_uses_ascii_decimal_grammar(key):
    value = registry.context_key(key).minimum
    assert read.read_cli_context(key + '=000' + str(value)) == {key: value}
    assert read.read_cli_context(key + '=' + '0' * 5000 + str(value)) == {key: value}
    with pytest.raises(ValueError):
        read.read_cli_context(key + '=' + '9' * 5000)


@pytest.mark.parametrize('join,values', [('bars', {'code': '00700.HK', 'date': '2024-06-14'}),
    ('bars', {'code': '600000', 'date': 'bad'}), ('listing', {'code': '600000', 'list_date': 'bad'})])
def test_unread_join_keys_are_counted_without_supplying_facts(join, values):
    table, report = adapt.adapt_rows([GOOD], **{join: [values]})
    reason = 'code_not_read' if values['code'] == '00700.HK' else 'date_not_read' if join == 'bars' else 'list_date_not_read'
    assert report[join]['rows_skipped'] == {reason: {'rows': 1, 'first_rows': [1]}}
    assert table.to_records()[0]['list_date'] == ''
    assert table.to_records()[0]['prev_close'] == GOOD['prev_close']


def test_unread_alternative_cell_refuses_row():
    table, _ = adapt.adapt_rows([dict(GOOD, trade_price='bad')])
    assert 'price_not_read' in table.to_records()[0]['row_error'] or 'cannot be read' in table.to_records()[0]['row_error']
    assert check.check_rows(table.to_records())['stamp'] is None


def test_diff_help_is_plain_text(capsys):
    assert diff.main(['--help']) == 0
    assert '``' not in capsys.readouterr().out


@pytest.mark.parametrize('key', list(registry.context_names()))
def test_null_context_is_an_absent_fact(key):
    assert read.require(read.read_context_mapping({key: None})) == {}
    for fn in (contract.resolve, mcp_server.resolve):
        args = ('price_limit_pct', '2024-06-14', 'main_board', 'XSHG')
        assert fn(*args, context={key: None}) == fn(*args, context={})
        known = {'board': 'main_board', 'st_status': False, 'listing_day_index': 100}
        known.pop(key, None)
        assert fn(*args, context=dict(known, **{key: None})) == fn(*args, context=known)


@pytest.mark.parametrize('text', ['board=', 'listing_day_index=', 'st_status=',
                                  'board=null', 'listing_day_index=null', 'st_status=null'])
def test_cli_context_has_no_null_spelling(text, capsys):
    assert cli.main(['query', 'price_limit_pct', '2024-06-14', 'main_board', 'XSHG',
                     '--context', text]) == 2
    assert not capsys.readouterr().out


@pytest.mark.parametrize('key', ['listing_day_index', 'delisting_day_index', 'event_day_index'])
def test_context_integer_length_limit(key):
    largest = 10 ** 4096 - 1
    for value in (largest, -largest):
        assert read.require(read.read_context_mapping({key: value})) == {key: value}
        assert read.read_cli_context(key + '=' + str(value)) == {key: value}
    for value in (10 ** 4096, -(10 ** 4096)):
        with pytest.raises(ValueError, match='out_of_range'):
            read.require(read.read_context_mapping({key: value}))
    for text in ('1' + '0' * 4096, '-1' + '0' * 4096):
        with pytest.raises(ValueError, match='out_of_range'):
            read.read_cli_context(key + '=' + text)


# These rows are declarations of each engine's vocabulary, not captured adapter output.
ENGINE_ROWS = {
    'generic': dict(date='2024-06-14', code='600000', side='buy', price='10', quantity='100'),
    'rqalpha': dict(datetime='2024-06-14', order_book_id='600000', side='BUY', last_price='10', last_quantity='100'),
    'vnpy': dict(datetime='2024-06-14', symbol='600000', direction='long', price='10', volume='100'),
    'backtrader': dict(date='2024-06-14', symbol='600000', price='10', amount='100'),
    'gm': dict(created_at='2024-06-14', symbol='600000', side='1', price='10', volume='100', amount='1000'),
}
ENGINE_CONVERSIONS = {
    'generic': 'canonical field names and quantity-to-turnover',
    'rqalpha': 'datetime/order_book_id/last_price/last_quantity and BUY',
    'vnpy': 'datetime/symbol/direction/volume and long',
    'backtrader': 'symbol/amount and quantity-sign side',
    'gm': 'created_at/symbol/volume/amount and numeric side',
}
JOIN_CASES = [dict(bars=[dict(code='600000', date='2024-06-14', prev_close='10')]),
              dict(listing=[dict(code='600000', list_date='2000-01-01')]),
              dict(st=[dict(code='600000', date='2024-06-14', st='false')])]


def engine_row(fmt):
    return dict(prev_close='10', market='XSHG', board='main_board', listing_day_index='100', st_status='false',
                **ENGINE_ROWS[fmt])


@pytest.mark.parametrize('fmt', list(ENGINE_ROWS))
@pytest.mark.parametrize('column', read.standard_columns())
def test_every_resolved_standard_column_preserves_refusal(fmt, column):
    source = engine_row(fmt)
    source[column] = '\u3000'
    assert check.check_rows([source])['stamp'] is None
    try:
        table, report = adapt.adapt_rows([source], fmt)
    except read.InputUnreadable:
        return
    assert check.check_rows(table.to_records())['stamp'] is None, (fmt, column)
    assert column in set(report['columns_used'].values()) | set(report['columns_compared'])


@pytest.mark.parametrize('column', read.standard_columns())
@pytest.mark.parametrize('space', ['\u3000', '\u00a0', ' \t\u3000\u00a0\n', '\x1c', '\x1d', '\x1e', '\x1f'])
def test_whitespace_only_cells_never_become_absent(column, space):
    table, report = adapt.adapt_rows([dict(GOOD, **{column: space})])
    written = table.to_records()[0]
    assert space in written[column]
    assert check.check_rows([written])['stamp'] is None
    assert 'whitespace_trim' not in report['conversions']


def test_resolved_consumption_guard_detects_unimplemented_field(monkeypatch):
    monkeypatch.setattr(adapt, 'standard_columns', lambda: tuple(read.standard_columns()) + ('future_fact',))
    with pytest.raises(AssertionError, match='resolved columns were not consumed'):
        adapt.adapt_rows([dict(GOOD, future_fact='unread')])


@pytest.mark.parametrize('fmt', list(ENGINE_ROWS))
@pytest.mark.parametrize('join_mask', range(8))
@pytest.mark.parametrize('mode', ['default', 'mapped', 'signed'])
def test_engine_roundtrip_with_join_and_option_matrix(fmt, join_mask, mode, tmp_path):
    assert set(ENGINE_CONVERSIONS) == set(adapt.FILL_FORMATS)
    source = engine_row(fmt)
    kwargs = {}
    for index, join in enumerate(JOIN_CASES):
        if join_mask & (1 << index):
            kwargs.update(join)
    if mode == 'mapped':
        kwargs['mapping'] = {'price': next(k for k in ('price', 'last_price') if k in source), 'exchange': 'market'}
    elif mode == 'signed':
        source['signed_qty'] = '100'
        kwargs['side_from_sign'] = 'signed_qty'
    table, report = adapt.adapt_rows([source], fmt, **kwargs)
    expected = 'as_inferred'  # no explicit scope in these source declarations
    assert check.check_rows(table.to_records())['stamp_kind'] == expected
    path = tmp_path/'converted.csv'
    path.write_bytes(csv_bytes(table.to_records()))
    assert check.check_rows(read.read_csv_table(path))['stamp_kind'] == expected
    # Refusals must survive each format, every join combination and both option paths.
    source['fee'] = '\u3000'
    table, _ = adapt.adapt_rows([source], fmt, **kwargs)
    path.write_bytes(csv_bytes(table.to_records()))
    assert check.check_rows(table.to_records())['stamp'] is None
    assert check.check_rows(read.read_csv_table(path))['stamp'] is None


@pytest.mark.parametrize('fmt,options', [('generic', {'side_from_sign': 'qty'}), ('backtrader', {})])
def test_signed_direction_compares_existing_side(fmt, options):
    source = dict(GOOD, side='sell', fee='10', turnover='100000', qty='10000')
    if fmt == 'backtrader':
        source.update(symbol=source.pop('code'), amount='10000')
    table, report = adapt.adapt_rows([source], fmt, **options)
    assert report['rows_refused']['side_columns_disagree']['rows'] == 1
    assert check.check_rows(table.to_records())['stamp'] is None


@pytest.mark.parametrize('fmt,mapping', [('vnpy', None), ('generic', {'exchange': 'exchange'}),
                                        ('generic', {'market': 'MKT'})])
def test_market_aliases_are_one_consumed_field(fmt, mapping):
    source = engine_row(fmt)
    if mapping and 'market' in mapping:
        source.pop('market')
        source['MKT'] = 'XHKG'
    else:
        source.update(exchange='SSE', market='XHKG')
    table, report = adapt.adapt_rows([source], fmt, mapping=mapping)
    assert check.check_rows(table.to_records())['stamp'] is None
    assert 'market' not in report['columns_not_used']


def test_rqalpha_duplicate_cells_must_match_exactly(tmp_path):
    source = ROOT/'tests/fixtures/adapter_formats/rqalpha_index.csv'
    raw = source.read_bytes()
    assert raw.startswith(b'\xef\xbb\xbf') and b'\r' not in raw
    table, report = adapt.adapt_files(str(source), {'format': 'rqalpha'})
    assert not table.to_records()[0]['row_error']
    assert 'trading_datetime' in report['columns_compared']
    assert 'from the RQAlpha source, not from a generated file' in report['basis']
    # Same instant in a different spelling is still not the duplicated index text.
    for replacement in ('2024-06-14T10:00:00', '2024-06-15 10:00:00', ''):
        text = raw.decode('utf-8-sig').splitlines()
        cells = text[1].split(','); cells[1] = replacement
        path = tmp_path/'source.csv'
        path.write_text(text[0]+'\n'+','.join(cells)+'\n')
        table, report = adapt.adapt_files(str(path), {'format': 'rqalpha'})
        assert 'duplicate_datetime_disagrees' in table.to_records()[0]['row_error']
        assert check.check_rows(table.to_records())['stamp'] is None
    for fmt in set(adapt.FILL_FORMATS) - {'rqalpha'}:
        with pytest.raises(read.InputUnreadable, match='more than once'):
            adapt.adapt_files(str(source), {'format': fmt})
    for header in ('datetime,datetime,datetime', 'datetime,DATETIME', 'side,side', 'date,dates'):
        path.write_text(header+'\nx,x,x\n')
        with pytest.raises(read.InputUnreadable, match='more than once'):
            adapt.adapt_files(str(path), {'format': 'rqalpha'})


@pytest.mark.parametrize('trading', ['2024-06-15', 'night', '\u3000'])
def test_rqalpha_trading_date_is_compared(trading):
    table, report = adapt.adapt_rows([dict(engine_row('rqalpha'), trading_datetime=trading)], 'rqalpha')
    assert table.to_records()[0]['row_error']
    assert 'trading_datetime' in report['columns_compared']
    assert check.check_rows(table.to_records())['stamp'] is None


@pytest.mark.parametrize('encoding', ['utf-8', 'gb18030'])
@pytest.mark.parametrize('delimiter', ['comma', 'tab'])
def test_explicit_transport_all_inputs_and_commands(encoding, delimiter, tmp_path, capsys):
    import hashlib
    sources = {'fills': [dict(GOOD, memo='中文')],
               'bars': JOIN_CASES[0]['bars'], 'listing': JOIN_CASES[1]['listing'], 'st': JOIN_CASES[2]['st']}
    options = {'format': 'generic', 'encoding': encoding, 'delimiter': delimiter}
    argv = ['--format', 'generic', '--encoding', encoding, '--delimiter', delimiter]
    paths = {}
    for role, rows in sources.items():
        stream = io.StringIO(newline='')
        writer = csv.DictWriter(stream, list(rows[0]), delimiter=',' if delimiter == 'comma' else '\t', lineterminator='\n')
        writer.writeheader(); writer.writerows(rows)
        path = tmp_path/(role+'.csv'); path.write_bytes(stream.getvalue().encode(encoding)); paths[role] = path
        if role != 'fills':
            options[role] = str(path); argv.extend(['--'+role, str(path)])
    table, report = adapt.adapt_files(str(paths['fills']), options)
    assert report['source_transport'] == {str(p): {'source_encoding': encoding, 'delimiter': delimiter} for p in paths.values()}
    assert report['source_sha256'] == {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths.values()}
    assert check.check_rows(table.to_records())['stamp_kind'] == 'verified'
    assert adapt.adapt_files(str(paths['fills']), {k: v for k, v in options.items() if k not in ('encoding', 'delimiter')},
                             encoding=encoding, delimiter=delimiter)[1] == report
    output = tmp_path/'output.csv'
    assert adapt.main([str(paths['fills']), *argv, '-o', str(output)]) == 0
    capsys.readouterr()
    assert check.main([str(paths['fills']), *argv]) == 0
    assert json.loads(capsys.readouterr().out)['adapter'] == report
    assert check.main([str(paths['fills']), '--encoding', encoding]) == 2
    assert 'require --format' in capsys.readouterr().err
    assert check.check_rows(read.read_csv_table(output))['stamp_kind'] == 'verified'


def test_ignore_only_unselected_columns_and_record_exclusions(tmp_path, capsys):
    source = dict(GOOD, time='10:00', **{'Is ST': 'unrelated label'})
    with pytest.raises(read.InputUnreadable, match='COLUMN_NAME_AMBIGUOUS'):
        adapt.adapt_rows([source])
    table, report = adapt.adapt_rows([source], ignore=['time', 'Is ST'])
    assert report['columns_ignored'] == ['time', 'Is ST']
    assert not set(report['columns_ignored']) & set(table.to_records()[0])
    assert check.check_rows(table.to_records())['stamp_kind'] == 'verified'
    for name in ('date', 'code', 'market', 'absent'):
        with pytest.raises(ValueError, match='--ignore'):
            adapt.adapt_rows([source], ignore=[name])
    with pytest.raises(ValueError, match='--ignore'):
        adapt.adapt_rows([dict(GOOD, qty='100')], side_from_sign='qty', ignore=['qty'])
    path = tmp_path/'source.csv'; path.write_bytes(csv_bytes([source]))
    assert adapt.main([str(path), '--ignore', 'time', '--ignore', 'Is ST']) == 0
    assert json.loads(capsys.readouterr().err)['columns_ignored'] == ['time', 'Is ST']
    table, report = adapt.adapt_rows([dict(GOOD, trade_date=GOOD['date'])])
    assert report['columns_compared'] == ['trade_date'] and 'trade_date' not in report['columns_not_used']


@pytest.mark.parametrize('role', ['bars', 'listing', 'st'])
def test_join_blank_rows_have_one_report_shape(role):
    row = dict(code='', **({'list_date': ''} if role == 'listing' else {'date': ''}))
    _, report = adapt.adapt_rows([GOOD], **{role: [row]})
    assert report[role]['rows_skipped'] == {'empty_row': {'rows': 1, 'first_rows': [1]}}


def test_tushare_listing_market_is_unrelated():
    table, report = adapt.adapt_rows([GOOD], listing=[dict(ts_code='600000.SH', list_date='20000101', market='主板')], listing_format='tushare')
    assert report['listing']['columns_not_used'] == ['market']
    assert table.to_records()[0]['list_date'] == '2000-01-01'


def test_source_row_error_case_survives_width_error():
    path = ROOT/'tests/fixtures/source_preservation/uppercase_row_error_overflow.csv'
    table, report = adapt.adapt_files(str(path), {})
    assert report['columns_used']['row_error'] == 'ROW_ERROR'
    assert any(row['row_error'] for row in table.to_records())
    assert check.check_rows(table.to_records())['stamp'] is None


from stamp_oracle import COLUMN_HINT_PARTS


@pytest.mark.parametrize('name', list(COLUMN_HINT_PARTS))
def test_column_hint_has_literal_truthful_spelling(name):
    from stamp_oracle import literal_column_hint
    assert adapt.column_name_hint(name) == literal_column_hint(name)


@pytest.mark.parametrize('name,value', [('is_st', 'false'), ('amount', '1000'), ('time', '2024-06-14')])
def test_hint_promised_fill_readings_are_actually_consumed(name, value):
    import re
    hint = adapt.column_name_hint(name)
    promises = re.findall(r"--format ([a-z]+) reads it as '([^']+)'", hint)
    assert promises
    for fmt, field in promises:
        source = engine_row(fmt)
        if name == 'time':
            source.pop('date')
        source[name] = value
        if fmt == 'backtrader':
            source['prev_close'] = '10'
        table, report = adapt.adapt_rows([source], fmt)
        assert name in set(report['columns_used'].values()) | set(report['columns_compared'])
        assert name not in report['columns_not_used']
        assert not table.to_records()[0]['row_error']


@pytest.mark.parametrize('components', [dict(commission='5', tax=''), dict(commission='', tax='1')])
def test_partly_empty_fee_components_cannot_disappear(components):
    table, report = adapt.adapt_rows([dict(GOOD, **components)])
    assert report['rows_refused']['fee_parts_incomplete']['rows'] == 1
    assert check.check_rows(table.to_records())['stamp'] is None


@pytest.mark.parametrize('role,values,fmt', [
    ('bars', dict(ts_code='600000.SH', trade_date='20240614', **{'Pre-Close': '10'}), 'tushare'),
    ('listing', dict(ts_code='600000.SH', **{'List-Date': '20000101'}), 'tushare'),
    ('st', dict(ts_code='600000.SH', **{'Trade-Date': '20240614'}), 'tushare')])
def test_join_name_remedies_do_not_offer_unavailable_map(role, values, fmt):
    with pytest.raises(read.InputUnreadable) as error:
        adapt.adapt_rows([GOOD], **{role: [values], role+'_format': fmt})
    assert '--map' not in str(error.value) and 'resembles' in str(error.value)


@pytest.mark.parametrize('raw,remedy', [(b'date;code\n2024-06-14;600000\n', 'semicolons'),
                                      (b'date\tcode\n2024-06-14\t600000\n', '--delimiter tab'),
                                      ('date,code,备注\n2024-06-14,600000,中文\n'.encode('gb18030'), '--encoding gb18030')])
def test_transport_error_explains_explicit_remedy(raw, remedy, tmp_path):
    path = tmp_path/'source.csv'; path.write_bytes(raw)
    for reader in (read.read_csv_table, adapt.read_table):
        with pytest.raises(read.InputUnreadable) as error:
            reader(path)
        assert remedy in str(error.value)



def test_uppercase_source_diagnostic_survives_a_short_row(tmp_path):
    path = tmp_path/'source.csv'
    path.write_text('date,code,side,price,ROW_ERROR\n2024-06-14,600000,buy,10,\n2024-06-14,600000,buy,10\n')
    table, report = adapt.adapt_files(str(path), {})
    assert report['columns_used']['row_error'] == 'ROW_ERROR'
    assert 'short_row' in table.to_records()[1]['row_error']


@pytest.mark.parametrize('role,registry_name', [('bars', 'BAR_FORMATS'), ('listing', 'LISTING_FORMATS'), ('st', 'ST_FORMATS')])
def test_join_consumption_guard_detects_unimplemented_field(role, registry_name, monkeypatch):
    formats = getattr(adapt, registry_name)
    spec = dict(formats['generic'], columns=dict(formats['generic']['columns'], future_fact=('future_fact',)))
    monkeypatch.setitem(formats, 'generic', spec)
    row = dict(code='600000', future_fact='unread', **({'list_date': '2000-01-01'} if role == 'listing' else {'date': GOOD['date']}))
    with pytest.raises(AssertionError, match='resolved columns were not consumed'):
        adapt.adapt_rows([GOOD], **{role: [row]})
