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
        if any(f['check'] in ('MARKET_REQUIRED', 'ROWS_DISAGREE') for f in out['findings']):
            assert out['stamp'] is None, (i, out['findings'])
        elif any(f['check'] == 'RULE_MISSING' and 'limit_price_min_tick' in f['detail'] for f in out['findings']):
            # Row 3: pre-2006 computations previously guessed that no floor applied.
            # Prove the absent component from the declared lookup, independently.
            from marina_rules_core import registry
            for finding in out['findings']:
                if finding['check'] == 'RULE_MISSING' and 'limit_price_min_tick' in finding['detail']:
                    row = rows[finding['row'] - 1]
                    try:
                        registry.price_scope('limit_price_min_tick', row['scope'], row.get('market'), row['date'])
                    except registry.RecordLookupGap:
                        pass
                    else:
                        raise AssertionError('floor record exists; refusal is not table row 3')
            assert out['stamp'] is None
        else:
            assert out['stamp'] == case['stamp'], (i, out['findings'])
