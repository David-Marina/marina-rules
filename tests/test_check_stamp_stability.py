"""Replay every grammar-conforming stamped call observed in the original checker tests.

Corpus: pristine test_check*, test_declared_facts, test_event_scopes, test_adapt,
test_audit_fixes, test_mcp_server, test_dates, test_fee_zero_records, test_tracking,
and every examples/*.csv fill log, with both strict modes for the example files.
The stored digest includes tests that deliberately pin an older dataset digest.
"""
import json
from pathlib import Path

import marina_rules_core.check as check
from marina_rules_core.read import read_csv_table, read_records

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'tests' / 'fixtures' / 'check_stamp_p1a.json'


def test_all_existing_stamped_grammar_conforming_fixtures(monkeypatch):
    cases = json.loads(CORPUS.read_text())
    assert len(cases) >= 100
    for i, case in enumerate(cases):
        assert case['rows'] and not any(r.unread for r in read_records(case['rows'])), i
        monkeypatch.setattr(check, 'dataset_digest', lambda: case['digest'])
        rows = read_csv_table(case['csv_text'].encode()) if 'csv_text' in case else case['rows']
        out = check.check_rows(rows, *case['args'], **case['kwargs'])
        assert out['stamp'] == case['stamp'], (i, out['findings'])
