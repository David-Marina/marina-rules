"""Pinned v4 corpus, generated once; transition oracle lives in test_stamp_transition."""
import json
from pathlib import Path
from marina_rules_core import check, read


def test_all_existing_stamped_grammar_conforming_fixtures(monkeypatch):
    cases=json.loads((Path(__file__).parent/'fixtures/stamp_v4.json').read_text())
    assert len(cases)>=100
    for case in cases:
        kind=case['expected'][2]
        if any('is_st' in row for row in case['rows']):
            # This historical fixture names a noncanonical ST column, now explicitly refused.
            current = check.check_rows(case['rows'], **case['options'])
            assert current['stamp'] is None and current['counts']['COLUMN_NAME_AMBIGUOUS'] == 1
            continue
        if kind is None:
            assert check.check_rows(case['rows'],**case['options'])['stamp'] is None
        else:
            assert check.check_rows(case['rows'],**case['options'])['stamp_kind']==kind,case['name']
            digest=check.stamp_fingerprint(read.read_records(case['rows']),read.read_check_options(**case['options']),
                kind,core_version=case['core_version'],data_version=case['data_version'],digest=case['digest'])
            stamp=f"{check.STAMP_PREFIXES[kind]}@{case['data_version']}+core{case['core_version']}:{digest[:32]}"
            assert (stamp,digest,kind)==tuple(case['expected']),case['name']
