"""Auction handling/regulatory fees: independent rate history and refusal boundaries."""
import datetime as dt
from pathlib import Path

import pytest
import yaml

import marina_rules as mr
from marina_rules.contract import resolve

HANDLING = 'handling_fee_each_side'
REGULATORY = 'regulatory_fee_each_side'
RULES = (HANDLING, REGULATORY)
# Suffix, market, scope, rule, first day, exclusive end, turnover fraction.
HISTORY = [
    ('2006-07-01', 'XSHG+XSHE', 'stock', REGULATORY, '2006-07-01', '2012-01-01', .00004),
    ('2012-01-01', 'XSHG+XSHE', 'stock', REGULATORY, '2012-01-01', None, .00002),
    ('convertible.2006-07-01', 'XSHG+XSHE', 'convertible', REGULATORY, '2006-07-01', '2012-01-01', .00001),
    ('convertible.2012-01-01', 'XSHG+XSHE', 'convertible', REGULATORY, '2012-01-01', None, 0),
    ('sse.2006-07-01', 'XSHG', 'stock', HANDLING, '2006-07-01', '2012-06-01', .00011),
    ('szse.2006-07-01', 'XSHE', 'stock', HANDLING, '2006-07-01', '2012-06-01', .000122),
    ('2012-06-01', 'XSHG+XSHE', 'stock', HANDLING, '2012-06-01', '2012-09-01', .000087),
    ('2012-09-01', 'XSHG+XSHE', 'stock', HANDLING, '2012-09-01', '2015-08-01', .0000696),
    ('2015-08-01', 'XSHG+XSHE', 'stock', HANDLING, '2015-08-01', '2023-08-28', .0000487),
    ('2023-08-28', 'XSHG+XSHE', 'stock', HANDLING, '2023-08-28', None, .0000341),
    ('convertible.sse.2006-07-01', 'XSHG', 'convertible', HANDLING, '2006-07-01', '2007-10-12', .00004),
    ('convertible.sse.2007-10-12', 'XSHG', 'convertible', HANDLING, '2007-10-12', '2008-10-06', .00001),
    ('convertible.sse.2008-10-06', 'XSHG', 'convertible', HANDLING, '2008-10-06', '2009-12-01', 0),
    ('convertible.sse.2010-12-01', 'XSHG', 'convertible', HANDLING, '2010-12-01', '2018-08-01', .000001),
    ('convertible.sse.2018-08-01', 'XSHG', 'convertible', HANDLING, '2018-08-01', '2022-08-01', .000001),
    ('convertible.sse.2022-08-01', 'XSHG', 'convertible', HANDLING, '2022-08-01', None, .00004),
    ('convertible.szse.2006-12-30', 'XSHE', 'convertible', HANDLING, '2006-12-30', None, .00004),
]
CASES = [(suffix, market, scope, rule, start, end, rate)
         for suffix, markets, scope, rule, start, end, rate in HISTORY for market in markets.split('+')]


def offset(day, n):
    return (dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat()


def test_history_covers_exactly_the_seventeen_new_records():
    assert {r.id for r in mr.records() if r.rule in RULES} == {
        f'cn.fee.{rule}.{suffix}' for suffix, _, _, rule, _, _, _ in HISTORY}


@pytest.mark.parametrize('suffix,market,scope,rule,start,end,rate', CASES)
def test_every_record_boundaries_and_verified_filter(suffix, market, scope, rule, start, end, rate):
    # An open record has no last day: check the current observation date and a distant carry-forward date.
    for day in (start, offset(end, -1) if end else '2026-12-02', *([] if end else ['2030-01-01'])):
        rec = mr.record_at(rule, day, scope, market)
        assert rec.id == f'cn.fee.{rule}.{suffix}'
        assert rec.value == rate
        assert mr.rule_at(rule, day, scope, market) == rate
        answer = resolve(rule, day, scope, market, min_verification='verified')
        assert answer['status'] == 'UNVERIFIED'      # every record of the two rules is single-source
    for day in [offset(start, -1)] + ([end] if end else []):
        neighbours = [row for row in HISTORY if row[2:4] == (scope, rule) and market in row[1].split('+')
                      and row[4] <= day and (row[5] is None or day < row[5])]
        if neighbours:
            expected = neighbours[0]
            assert mr.record_at(rule, day, scope, market).id == f'cn.fee.{rule}.{expected[0]}'
            assert mr.rule_at(rule, day, scope, market) == expected[-1]
        else:
            assert resolve(rule, day, scope, market)['status'] == 'OUT_OF_COVERAGE'
            with pytest.raises(KeyError):
                mr.rule_at(rule, day, scope, market)


@pytest.mark.parametrize('day,rate', [('2012-06-01', .000087), ('2012-09-01', .0000696),
                                    ('2015-08-01', .0000487), ('2023-08-28', .0000341),
                                    ('2026-11-27', .0000341)])
def test_marketless_handling_shared_series(day, rate):
    assert mr.rule_at(HANDLING, day, 'stock') == rate


@pytest.mark.parametrize('day', ['2006-07-01', '2010-06-01', '2012-05-31'])
def test_marketless_handling_before_shared_series_refuses(day):
    with pytest.raises(mr.RuleConflict):
        mr.rule_at(HANDLING, day, 'stock')


@pytest.mark.parametrize('day,rate', [('2006-07-01', .00004), ('2011-12-31', .00004),
                                    ('2012-01-01', .00002), ('2012-03-01', .00002), ('2026-11-27', .00002)])
def test_marketless_regulatory(day, rate):
    assert mr.rule_at(REGULATORY, day, 'stock') == rate


@pytest.mark.parametrize('rule', RULES)
@pytest.mark.parametrize('market', ['XSHG', 'XSHE'])
@pytest.mark.parametrize('scope,context', [('convertible', None), ('convertible', {'listing_day_index': 2}),
                                         ('convertible_day1', None), ('convertible_day1', {'listing_day_index': 1})])
def test_convertible_context_and_family(rule, market, scope, context):
    answer = resolve(rule, '2026-11-27', scope, market, context)
    assert answer['status'] == 'DETERMINED'
    assert answer['required_context'] == []
    assert answer['result']['value'] == (.00004 if rule == HANDLING else 0)
    assert answer['record_id'] == mr.record_at(rule, '2026-11-27', 'convertible', market).id


@pytest.mark.parametrize('rule', RULES)
@pytest.mark.parametrize('scope,day_index', [('convertible', 1), ('convertible_day1', 2)])
def test_explicit_contradictory_listing_context_is_still_refused(rule, scope, day_index):
    answer = resolve(rule, '2026-11-27', scope, 'XSHG', {'listing_day_index': day_index})
    assert answer['status'] == 'MISSING_CONTEXT'
    assert answer['context_conflicts'][0]['key'] == 'listing_day_index'


@pytest.mark.parametrize('scope', ['convertible', 'convertible_day1'])
def test_known_gap_is_out_of_coverage(scope):
    answer = resolve(HANDLING, '2010-06-01', scope, 'XSHG')
    assert answer['status'] == 'OUT_OF_COVERAGE'
    assert answer['known_gap_ids'] == ['G-0526']
    assert 'G-0526' in answer['reason']
    assert answer['result'] is None


@pytest.mark.parametrize('as_of,status', [('2012-03-01', 'NOT_YET_PUBLISHED'),
                                        ('2012-07-12', 'NOT_YET_PUBLISHED'),
                                        ('2012-07-13', 'DETERMINED'), (None, 'DETERMINED')])
@pytest.mark.parametrize('market', [None, 'XSHG', 'XSHE'])
def test_retroactive_regulatory_as_of_does_not_substitute_predecessor(as_of, status, market):
    answer = resolve(REGULATORY, '2012-03-01', 'stock', market, as_of=as_of)
    assert answer['status'] == status
    if status == 'DETERMINED':
        assert answer['result']['value'] == .00002
    else:
        assert answer['result'] is None
        assert 'does not substitute the predecessor rule' in answer['reason']
        with pytest.raises(mr.NotYetPublished):
            mr.rule_at(REGULATORY, '2012-03-01', 'stock', market, as_of=as_of)


def test_szse_exchange_portion_plus_transfer_fee_matches_table():
    for day in ('2006-07-01', '2010-06-01', '2012-05-31'):
        handling = mr.rule_at(HANDLING, day, 'stock', 'XSHE')
        transfer = mr.rule_at('transfer_fee_each_side', day, 'stock', 'XSHE')
        assert handling == .000122 and transfer == .0000255
        assert handling + transfer == pytest.approx(.0001475, abs=1e-12, rel=0)


@pytest.mark.parametrize('day,market,buy,sell', [('2026-11-27', 'XSHG', 1, 51),
                                             ('2026-11-27', 'XSHE', 1, 51),
                                             ('2010-06-01', 'XSHG', 0, 100),
                                             ('2010-06-01', 'XSHE', 2.55, 102.55)])
def test_statutory_floor_matches_pristine_base(day, market, buy, sell):
    # Values computed with base/ before implementation; handling/regulatory fees never enter this floor.
    for side, expected in [('buy', buy), ('sell', sell)]:
        assert mr.statutory_fee_floor(100000, side, day, market) == expected
        assert not {c['rule'] for c in mr.statutory_fee_components(100000, side, day, market)} & set(RULES)


@pytest.mark.parametrize('rule', RULES)
@pytest.mark.parametrize('scope', ['stock', 'bse_stock', 'convertible', 'convertible_day1'])
def test_bjse_is_not_recorded(rule, scope):
    answer = resolve(rule, '2026-11-27', scope, 'BJSE')
    assert answer['status'] == 'OUT_OF_COVERAGE'
    assert answer['result'] is None


@pytest.mark.parametrize('rule', RULES)
@pytest.mark.parametrize('market', ['XSHG', 'XSHE'])
@pytest.mark.parametrize('scope', ['etf', 'etf_20pct', 'etf_bond', 'etf_money', 'etf_gold', 'etf_commodity',
                                   'etf_crossborder', 'reits', 'reits_day1'])
def test_fund_and_reit_missing_records_never_mean_free(rule, market, scope):
    answer = resolve(rule, '2026-11-27', scope, market)
    family = 'reits' if scope.startswith('reits') else 'etf'
    assert answer['status'] == 'OUT_OF_COVERAGE'
    assert answer['result'] is None
    assert answer['required_context'] == []
    assert f"scope '{family}' on market {market} has no rule named '{rule}'" in answer['reason']
    assert f'{rule} is recorded under scope(s): stock, convertible' in answer['reason']
    assert answer['reason'].endswith('no known gap matches — a blind spot')
    assert rule not in mr.rules_for(scope, market)


@pytest.mark.parametrize('rule', RULES)
@pytest.mark.parametrize('market,scope', [('XHKG', 'hk_stock'), ('XHKG', 'hk_etf_part_b'),
                                        ('XNYS', 'us_stock'), ('XNAS', 'us_etf')])
def test_other_markets_remain_out_of_coverage(rule, market, scope):
    assert mr.lookup_scope(rule, scope, market) == scope
    assert resolve(rule, '2026-11-27', scope, market)['status'] == 'OUT_OF_COVERAGE'


def test_every_record_is_a_fraction_below_one_percent():
    # catches a per-mille figure typed as a percentage for rates of 0.015‰ and above (not for the smallest bond
    # rates); 0 is a sourced waiver
    recs = [r for r in mr.records() if r.rule in RULES]
    assert len(recs) == 17
    for r in recs:
        assert isinstance(r.value, (int, float)) and not isinstance(r.value, bool), r.id
        assert 0 <= r.value < 0.00015, f"{r.id}: {r.value}"      # the largest recorded rate is 0.122‰
        assert r.unit is None, r.id


def test_eight_targets_and_gap_days():
    # scripts/ is not a package: put it on the path, as tests/test_coverage_targets.py does (a bare `pytest` run does
    # not have the repository root on sys.path, unlike `python -m pytest`)
    import sys
    scripts = str(Path(__file__).resolve().parents[1] / 'scripts')
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from coverage_report import run
    rep = run('2026-12-02')
    rows = [t for t in rep['rows'] if t['rule'] in RULES]
    assert len(rows) == 8
    assert {(t['market'], t['scope'], t['rule']) for t in rows} == {
        (m, s, r) for m in ('XSHG', 'XSHE') for s in ('stock', 'convertible') for r in RULES}
    assert sum(g['days'] for t in rows for g in t['gaps']) == 365 + 182      # G-0526, G-0527
    assert not rep['failing_targets']
    targets = yaml.safe_load((Path(__file__).resolve().parents[1] / 'coverage/cn_targets.yaml').read_text())['targets']
    for target in (t for t in targets if t['rule'] in RULES):
        template = next(t for t in targets if t['rule'] == 'stamp_duty_sell'
                        and (t['market'], t['scope']) == (target['market'], target['scope']))
        assert target['applies_to'] == [x for x in template['applies_to'] if x not in ('b_share', 'st_b_share')]
        assert target['start'] == '2006-07-01' and target['existence'] == 'a_share_floor'
