"""Run focused regression tests against independent temporary code mutations, offline."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
MUTATIONS = (
    ('protect_diagnostics', 'adapt.py', 'def _validate_options(mapping=None, ignore=()) -> tuple:',
     'def _validate_options(mapping=None, ignore=()) -> tuple:\n    return _ignore_names(ignore)',
     'test_adapter_source_boundaries.py::test_structure_options_rejected_before_read'),
    ('restrict_exchange_prefix', 'adapt.py', '    return token\n', '    return token.rsplit(".", 1)[-1]\n',
     'test_adapter_source_boundaries.py::test_dotted_exchange_is_not_a_suffix'),
    ('unicode_white_space', 'adapt.py', 'normalized = raw.strip(UNICODE_WHITE_SPACE)', 'normalized = raw.strip()',
     'test_adapter_source_boundaries.py::test_information_separator_fixtures'),
    ('unsettled_listing', 'adapt.py', '            if r["code"] not in unsettled:\n                r["list_date"]',
     '            if True:\n                r["list_date"]',
     'test_adapter_source_boundaries.py::test_unread_listing_date_unsettles_code'),
    ('consumption_guard', 'adapt.py', 'if missing:\n            raise AssertionError',
     'if False:\n            raise AssertionError', 'test_resolved_consumption_guard_detects_unimplemented_field'),
    ('clear_whitespace', 'adapt.py', 'return normalized if normalized or not raw else raw',
     'return normalized', 'test_whitespace_only_cells_never_become_absent'),
    ('discard_side_comparison', 'adapt.py', "if sign_col is not None and 'side' in cols:", 'if False:',
     'test_signed_direction_compares_existing_side'),
    ('discard_duplicate_comparison', 'read.py', "errors.append(Unread(name, None, 'duplicate_datetime_disagrees'))",
     'pass', 'test_rqalpha_duplicate_cells_must_match_exactly'),
    ('inferred_board', 'adapt.py', 'row["code"], row["market"] = sc',
     'row["code"], row["market"] = sc; row["board"] = board_for_code(sc[0])[0] if board_for_code(sc[0]) else ""',
     'test_adapter_cannot_promote_code_inference'),
    ('adapter_aliases', 'read.py', 'if column_signature(name) in known)', 'if False)',
     'test_aliases_refused_by_every_direct_entrance'),
    ('compact_offset', 'read.py', 'if offset in ("", "+08:00", "+0800", "+08"):',
     'if offset in ("", "+08:00", "+08"):', 'test_explicit_timestamp_grammar'),
    ('csv_nul', 'read.py', "if b'\\x00' in raw:", 'if False:', 'test_nul_is_always_a_file_error'),
    ('context_bool', 'read.py', "if info.type == 'bool' and type(item) is not bool:",
     'if False:', 'test_context_requires_actual_bool'),
    ('new_scope_exclusions', 'diff.py', 'if only_new_exclusions:', 'if False:',
     'test_new_scope_exclusions_leave_existing_queries_unchanged'),
    ('precheck_count', 'check.py', "'ROWS_DISAGREE', 'MARKET_UNSUPPORTED', 'MARKET_REQUIRED'))",
     "'ROWS_DISAGREE', 'MARKET_UNSUPPORTED'))", 'test_report_partitions_and_adapter_reason_counts'),
    ('legacy_column_matching', 'adapt.py', 'return column_signature(name)',
     'return _key(name)', 'test_adapter_rejects_unread_similar_columns'),
    ('null_context_type_error', 'read.py', 'if item is None:',
     'if False:', 'test_null_context_is_an_absent_fact'),
    ('discard_exchange', 'adapt.py', "row['market'] = ex_cell or ''",
     "row['market'] = ''", 'test_adapter_preserves_unread_exchange'),
    ('reader_reason_outside_row', 'adapt.py', '        elif any_errors:', '        elif False:',
     'test_adapter_source_boundaries.py::test_copied_reader_rows_keep_structural_refusal'),
    ('map_column_row_error', 'adapt.py', "        if _column_key(column) == _column_key('row_error'):",
     '        if False:', 'test_adapter_source_boundaries.py::test_map_column_cannot_be_row_error'),
    ('skip_unreadable_join_code', 'adapt.py', '    if not text.strip(UNICODE_WHITE_SPACE) or _foreign_code(text):',
     '    if True:', 'test_adapter_source_boundaries.py::test_unreadable_join_code_refuses_the_table'),
    ('unsettled_listing_not_compared', 'adapt.py', '    hit = 0\n',
     '    for code in unsettled:\n        dates.pop(code, None)\n    hit = 0\n',
     'test_adapter_source_boundaries.py::test_fill_list_date_is_compared_with_every_readable_date'),
    ('side_header_normalization', 'adapt.py', 'row["side"] = values.get(_fold(r.get(cols["side"])), "")',
     'row["side"] = values.get(_key(r.get(cols["side"])), "")',
     'test_adapter_source_boundaries.py::test_byte_order_mark_in_a_cell_is_never_removed'),
    ('mapping_row_structure', 'adapt.py', '            structural = unnamed_cell(key, value)\n',
     '            structural = None\n',
     'test_adapter_source_boundaries.py::test_mapping_rows_without_a_column_name_are_refused_by_every_row_entry'),
    ('dictreader_row_width', 'adapt.py', '    if isinstance(source, csv.DictReader):\n', '    if False:\n',
     'test_adapter_source_boundaries.py::test_dictreader_rows_get_the_file_row_structure'),
    ('digits_only_ticker_skipped', 'adapt.py', '    if len(before) + len(after) <= 1:\n        return True\n', '',
     'test_adapter_source_boundaries.py::test_unreadable_join_code_refuses_the_table'),
    ('spelling_ticker_skipped', 'adapt.py',
     '        if letters in EXCHANGES and len(other) <= 1:\n            return True\n', '',
     'test_adapter_source_boundaries.py::test_unreadable_join_code_refuses_the_table'),
    ('spelling_and_letter_ticker_skipped', 'adapt.py',
     '        if not other and (letters[1:] in EXCHANGES or letters[:-1] in EXCHANGES):\n            return True\n', '',
     'test_adapter_source_boundaries.py::test_unreadable_join_code_refuses_the_table'),
    ('hyphen_hides_digits', 'adapt.py', '    ticker = ticker.replace("-", "")\n', '',
     'test_adapter_source_boundaries.py::test_unreadable_join_code_refuses_the_table'),
    ('mixed_ticker_refused', 'adapt.py', '    if token in EXCHANGES:\n',
     '    if token in EXCHANGES or re.search("[0-9]{6}", ticker):\n',
     'test_adapter_source_boundaries.py::test_rows_of_securities_the_stock_tables_do_not_cover_are_skipped'),
    ('unsettled_bars', 'adapt.py', '                if r["code"] not in unsettled:\n                    r[k] = v',
     '                if True:\n                    r[k] = v',
     'test_adapter_source_boundaries.py::test_unsettled_bar_supplies_nothing_but_is_compared'),
    ('unsettled_fill_with_a_bar', 'adapt.py', 'matched += r["code"] not in unsettled and ', 'matched += ',
     'test_adapter_source_boundaries.py::test_unsettled_bar_supplies_nothing_but_is_compared'),
    ('empty_bar_with_a_bar', 'adapt.py', ' and any(v.strip(UNICODE_WHITE_SPACE) for v in hit.values())', '',
     'test_adapter_source_boundaries.py::test_a_bar_with_every_value_empty_is_not_a_bar_of_the_fill'),
    ('blank_bar_with_a_bar', 'adapt.py', 'any(v.strip(UNICODE_WHITE_SPACE) for v in hit.values())',
     'any(v != "" for v in hit.values())',
     'test_adapter_source_boundaries.py::test_a_bar_with_every_value_blank_is_not_a_bar_of_the_fill_and_is_never_stamped'),
    ('source_row_error_text_as_key', 'adapt.py', "reason if reason in _STRUCTURE_REASONS else 'source_row_error'",
     "reason if reason in _STRUCTURE_REASONS or re.fullmatch('[a-z_]+', reason) else 'source_row_error'",
     'test_adapter_source_boundaries.py::test_a_source_row_error_is_counted_under_one_fixed_reason'),
    ('mcp_empty_column_name_refused', 'mcp_server.py',
     '            if isinstance(key, str) and unnamed_cell(key, None) is not None:\n', '            if False:\n',
     'test_mcp_server.py::test_check_fills_reads_a_cell_under_an_empty_column_name_as_check_rows_does'),
    ('skipped_join_rows_trimmed', 'adapt.py',
     '    bars, listing, st = (_source_rows(source) for source in (bars, listing, st))\n',
     '    bars, listing, st = (_source_rows(source) for source in (bars, listing, st))\n'
     '    for row in [r for source in (bars, listing, st) for r in source or ()]:\n        _count_trims(row, converted)\n',
     'test_adapter_source_boundaries.py::test_skipped_join_rows_count_no_conversion'),
    ('unnamed_empty_list', 'read.py', 'return () if raw is None or (type(raw) is str and raw == "") else',
     'return () if _empty_cell(raw) else',
     'test_adapter_source_boundaries.py::test_an_unnamed_cell_is_empty_only_when_none_or_an_empty_string'),
    ('ignore_any_iterable', 'adapt.py', '    if not isinstance(ignore, (list, tuple)):\n', '    if False:\n',
     'test_adapter_source_boundaries.py::test_ignore_must_be_a_column_name_or_a_list_of_them'),
)



def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--work', required=True, type=Path)
    args = parser.parse_args()
    args.work = args.work.resolve()
    args.work.mkdir(parents=True, exist_ok=True)
    results = []
    for name, module, before, after, test in MUTATIONS:
        stage = args.work / name
        stage.mkdir()
        shutil.copyfile(ROOT / 'pyproject.toml', stage / 'pyproject.toml')
        for directory in ('src', 'tests', 'data'):
            shutil.copytree(ROOT / directory, stage / directory,
                            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        path = stage / 'src/marina_rules_core' / module
        source = path.read_text()
        assert source.count(before) == 1, name
        path.write_text(source.replace(before, after))
        command = [sys.executable, '-B', '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
                   '--basetemp', str(stage / 'test_temp'),
                   'tests/' + (test if '::' in test else 'test_release_boundaries.py::' + test)]
        result = subprocess.run(command, cwd=stage,
                                env=dict(os.environ, PYTHONPATH=str(stage / 'src')),
                                capture_output=True, text=True)
        (args.work / (name + '.log')).write_text(result.stdout + result.stderr)
        killed = result.returncode == 1 and 'failed' in result.stdout and 'ERROR collecting' not in result.stdout
        results.append(dict(mutation=name, killed=killed, exit_code=result.returncode, test=test))
        print(json.dumps(results[-1]), flush=True)
    (args.work / 'results.json').write_text(json.dumps(results, indent=2) + '\n')
    return 0 if all(item['killed'] for item in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
