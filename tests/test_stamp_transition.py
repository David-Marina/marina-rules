"""Full-report transition oracle, independent of candidate output and stamp functions."""
import json
from pathlib import Path

import pytest
import marina_rules_core as mr
from marina_rules_core import adapt, check, read, registry
from stamp_oracle import expected_report, RANK, duplicate_header, expected_file_error

CASES=json.loads((Path(__file__).parent/'fixtures/stamp_transition_base.json').read_text())


def release_inputs(case):
    # Per-case hash injections are independent of the package's live citation.
    citation=(f'rules: marina-rules@{mr.DATA_VERSION} sha256:{mr.dataset_digest()[:16]} '
              f'code: marina-rules-core@{mr.__version__}')
    return dict(core_version=check.__version__, data_version=check.VERSION,
                digest=case['digest'] if 'digest' in case else check.dataset_digest(), citation=citation)


@pytest.mark.parametrize('case',CASES,ids=lambda c:c['name'])
def test_complete_transition(case,monkeypatch):
    if 'digest' in case:
        monkeypatch.setattr(check,'dataset_digest',lambda:case['digest'])
    if 'error' in case or duplicate_header(case):
        expected=expected_file_error(case)
        with pytest.raises(ValueError) as error:
            check.check_rows(read.read_csv_table(case['csv'].encode()) if 'csv' in case else case['rows'],**case['options'])
        assert str(error.value)==expected
        return
    expected=expected_report(case, **release_inputs(case))  # derive the ENTIRE expected object before running the candidate
    if 'boolean_case' in case:
        table,_=adapt.adapt_rows(case['rows'])
        exported = [dict(row) for row in case['corrected_rows']]
        if case['boolean_case']['value'] == '1.00':
            exported[0]['row_error'] = 'bad_bool'
        assert table.to_records()==exported
    elif case.get('adapted'):
        table=read.read_records(case['corrected_rows'],provenance='adapted')
    elif 'csv' in case:
        table=read.read_csv_table(case['csv'].encode())
    else:
        table=read.read_records(case['rows'])
    actual=check.check_table(table,read.read_check_options(**case['options']))
    assert actual==expected
    assert RANK[expected['stamp_kind']] <= RANK[case['report']['stamp_kind']], case['name']


def test_no_stronger_logs():
    stronger=[c['name'] for c in CASES if 'report' in c and not duplicate_header(c) and
              RANK[expected_report(c, **release_inputs(c))['stamp_kind']]>RANK[c['report']['stamp_kind']]]
    assert stronger==[]


def test_boolean_transition_covers_every_registry_boolean():
    cases=[case for case in CASES if 'boolean_case' in case]
    columns={key for key in registry.context_names() if registry.context_key(key).type=='bool'}
    assert {(c['boolean_case']['column'],c['boolean_case']['value']) for c in cases} == {
        (column,value) for column in columns for value in ('true','false','1.00')}
    assert len(cases)==3*len(columns)+1


def test_boolean_transition_has_rule_coverage_and_exact_meaning():
    from marina_rules_core import record_at
    for case in CASES:
        if 'boolean_case' not in case:
            continue
        spec = case['boolean_case']
        row = case['rows'][0]
        if spec['column'] in ('share_reform_completed', 'underlying_t0') and spec.get('scope') != 'etf_crossborder':
            assert record_at('price_limit_pct', row['date'], row['scope'], market=row['market']) is not None
        table, _ = adapt.adapt_rows(case['rows'])
        if spec['value'] in ('true', 'false'):
            assert table[0][spec['column']] is (spec['value'] == 'true')
            assert 'RULE_MISSING' not in check.check_rows(table)['counts']
        if spec.get('scope') == 'etf_crossborder':
            assert check.check_rows(table)['counts'] == {'SCOPE_CONTEXT_CONFLICT': 1}
