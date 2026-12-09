import json
from pathlib import Path
import pytest
from marina_rules_core.check import check_rows

FIXTURE=json.loads((Path(__file__).parent/'fixtures/checker_market_equivalence.json').read_text())


@pytest.mark.parametrize('name',sorted(FIXTURE))
def test_checker_base_reports(name, monkeypatch):
    import marina_rules_core as mr
    from marina_rules_core import check
    digest = FIXTURE[name]['report']['dataset_sha256']
    monkeypatch.setattr(mr, 'dataset_digest', lambda: digest)
    monkeypatch.setattr(check, 'dataset_digest', lambda: digest)
    from copy import deepcopy
    case=FIXTURE[name]
    old=deepcopy(case['report'])
    opening = 'need date, code, side (buy|sell), and finite numeric price and prev_close: '
    for finding in old['findings']:
        if finding['check'] == 'ROW_INVALID' and finding['detail'].startswith(opening + 'market '):
            finding['detail'] = finding['detail'][len(opening):]
    new=check_rows(case['rows'],strict=True)
    if old==new: return
    new_checks={f['check'] for f in new['findings']}
    old_checks={f['check'] for f in old['findings']}
    if 'MARKET_REQUIRED' in new_checks-old_checks:
        assert new['stamp'] is None
        return
    if name.startswith('external-1 False'):
        assert 'ROWS_DISAGREE' in new_checks and new['stamp'] is None
        return
    assert old['findings']==new['findings'], (name,old,new)
    assert old['counts']==new['counts']


@pytest.mark.parametrize('reverse',[False,True])
def test_same_day_market_spelling_does_not_hide_conflict(reverse):
    case=FIXTURE['external-1 False '+str(reverse)]
    assert case['report']['stamp'] is not None
    report=check_rows(case['rows'],strict=True)
    assert report['stamp'] is None
    assert 'ROWS_DISAGREE' in report['counts']


def test_unknown_code_on_two_explicit_exchanges_remains_two_instruments():
    row=dict(date='2024-06-03',code='777777',scope='main_board',side='buy',price='10',prev_close='10',st='false',list_date='2000-01-01')
    out=check_rows([dict(row,market='XSHG'),dict(row,market='XSHE',price='12',prev_close='12')])
    assert 'ROWS_DISAGREE' not in out['counts']


def test_unspecified_main_board_tick_range_does_not_expand_to_bjse():
    row=dict(date='2010-06-03',code='600001',scope='main_board',market='',side='buy',
             price='10',prev_close='10',st='false',list_date='2000-01-01')
    out=check_rows([row],strict=True)
    assert out['findings']==[]
    assert out['tick_check']['rows_checked']==1
    assert out['tick_check']['rows_not_checked']==0
