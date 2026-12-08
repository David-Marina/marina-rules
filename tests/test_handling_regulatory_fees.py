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
    # batch 2: listed funds, REITs, B shares, BSE shares
    ('etf.2006-07-01', 'XSHG+XSHE', 'etf', REGULATORY, '2006-07-01', '2012-01-01', .00004),
    ('etf.2012-01-01', 'XSHG+XSHE', 'etf', REGULATORY, '2012-01-01', None, 0),
    ('reits.2021-01-29', 'XSHG+XSHE', 'reits', REGULATORY, '2021-01-29', None, 0),
    ('b_share.2006-07-01', 'XSHG+XSHE', 'b_share', REGULATORY, '2006-07-01', '2012-01-01', .00004),
    ('b_share.2012-01-01', 'XSHG+XSHE', 'b_share', REGULATORY, '2012-01-01', None, .00002),
    ('etf.sse.2006-07-01', 'XSHG', 'etf', HANDLING, '2006-07-01', '2021-07-19', .000045),
    ('etf.szse.2006-12-30', 'XSHE', 'etf', HANDLING, '2006-12-30', '2015-08-01', .0000975),
    ('etf.szse.2015-08-01', 'XSHE', 'etf', HANDLING, '2015-08-01', '2021-07-19', .0000487),
    ('etf.2021-07-19', 'XSHG+XSHE', 'etf', HANDLING, '2021-07-19', None, .00004),
    ('etf_bond.sse.2013-02-08', 'XSHG', 'etf_bond', HANDLING, '2013-02-08', None, 0),
    ('b_share.sse.2006-07-01', 'XSHG', 'b_share', HANDLING, '2006-07-01', '2015-08-01', .00026),
    ('b_share.szse.2006-12-30', 'XSHE', 'b_share', HANDLING, '2006-12-30', '2015-08-01', .000301),
    ('b_share.2015-08-01', 'XSHG+XSHE', 'b_share', HANDLING, '2015-08-01', '2023-08-28', .0000487),
    ('b_share.2023-08-28', 'XSHG+XSHE', 'b_share', HANDLING, '2023-08-28', None, .0000341),
    ('reits.sse.2021-02-05', 'XSHG', 'reits', HANDLING, '2021-02-05', None, 0),
    ('reits.szse.2021-01-29', 'XSHE', 'reits', HANDLING, '2021-01-29', None, 0),
    ('etf_bond.szse.2013-08-01', 'XSHE', 'etf_bond', HANDLING, '2013-08-01', None, 0),
    ('etf_money.sse.2015-08-01', 'XSHG', 'etf_money', HANDLING, '2015-08-01', None, 0),
    ('etf_money.szse.2015-08-01', 'XSHE', 'etf_money', HANDLING, '2015-08-01', None, 0),
    ('bjse.2021-11-15', 'BJSE', 'bse_stock', HANDLING, '2021-11-15', '2022-12-01', .0005),
    ('bjse.2022-12-01', 'BJSE', 'bse_stock', HANDLING, '2022-12-01', '2023-08-28', .00025),
    ('bjse.2023-08-28', 'BJSE', 'bse_stock', HANDLING, '2023-08-28', None, .000125),
]
CASES = [(suffix, market, scope, rule, start, end, rate)
         for suffix, markets, scope, rule, start, end, rate in HISTORY for market in markets.split('+')]


def offset(day, n):
    return (dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat()


def test_history_covers_exactly_the_recorded_series():
    assert {r.id for r in mr.records() if r.rule in RULES} == {
        f'cn.fee.{rule}.{suffix}' for suffix, _, _, rule, _, _, _ in HISTORY}


@pytest.mark.parametrize('suffix,market,scope,rule,start,end,rate', CASES)
def test_every_record_boundaries_and_verified_filter(suffix, market, scope, rule, start, end, rate):
    # An open record has no last day: check the current observation date and a distant carry-forward date.
    for day in (start, offset(end, -1) if end else '2026-12-03', *([] if end else ['2030-01-01'])):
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
    if day < '2021-11-15':
        assert mr.rule_at(HANDLING, day, 'stock') == rate
    else:
        with pytest.raises(mr.MarketRequired): mr.rule_at(HANDLING, day, 'stock')
    assert mr.rule_at(HANDLING, day, 'stock', 'XSHG+XSHE') == rate


@pytest.mark.parametrize('day', ['2006-07-01', '2010-06-01', '2012-05-31'])
def test_marketless_handling_before_shared_series_refuses(day):
    with pytest.raises(mr.MarketRequired):
        mr.rule_at(HANDLING, day, 'stock')


@pytest.mark.parametrize('day,rate', [('2006-07-01', .00004), ('2011-12-31', .00004),
                                    ('2012-01-01', .00002), ('2012-03-01', .00002), ('2026-11-27', .00002)])
def test_marketless_regulatory(day, rate):
    if day < '2021-11-15':
        assert mr.rule_at(REGULATORY, day, 'stock') == rate
    else:
        with pytest.raises(KeyError): mr.rule_at(REGULATORY, day, 'stock')
    assert mr.rule_at(REGULATORY, day, 'stock', 'XSHG+XSHE') == rate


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


@pytest.mark.parametrize('scope', ['stock', 'bse_stock'])
@pytest.mark.parametrize('day,rate', [('2021-11-15', .0005), ('2022-11-30', .0005), ('2022-12-01', .00025),
                                    ('2023-08-27', .00025), ('2023-08-28', .000125), ('2026-11-27', .000125)])
def test_bse_share_handling_fee_under_stock_and_bse_stock(scope, day, rate):
    # `stock` asked about BJSE reads the BSE family, as the tick does; the board scopes do not inherit fees
    assert mr.rule_at(HANDLING, day, scope, 'BJSE') == rate
    answer = resolve(HANDLING, day, scope, 'BJSE')
    assert answer['status'] == 'DETERMINED' and answer['result']['value'] == rate
    assert answer['record_id'].startswith('cn.fee.handling_fee_each_side.bjse.')
    assert resolve(HANDLING, day, 'bse', 'BJSE')['status'] == 'OUT_OF_COVERAGE'


@pytest.mark.parametrize('rule,scope', [(REGULATORY, 'stock'), (REGULATORY, 'bse_stock'),
                                      (HANDLING, 'convertible'), (HANDLING, 'convertible_day1'),
                                      (REGULATORY, 'convertible'), (HANDLING, 'etf'), (REGULATORY, 'etf')])
def test_bjse_series_that_are_not_recorded(rule, scope):
    answer = resolve(rule, '2026-11-27', scope, 'BJSE')
    assert answer['status'] == 'OUT_OF_COVERAGE'
    assert answer['result'] is None


def test_bse_handling_fee_starts_with_the_exchange():
    assert resolve(HANDLING, '2021-11-14', 'bse_stock', 'BJSE')['status'] == 'OUT_OF_COVERAGE'
    with pytest.raises(mr.MarketRequired): mr.rule_at(HANDLING, '2026-11-27', 'stock')
    # three exchanges in one question: no record covers them all, and the BSE rate is not substituted
    answer = resolve(HANDLING, '2026-11-27', 'stock', 'XSHG+XSHE+BJSE')
    assert answer['status'] == 'MARKET_REQUIRED' and answer['result'] is None


@pytest.mark.parametrize('scope', ['stock', 'bse_stock'])
@pytest.mark.parametrize('day', ['2021-11-15', '2026-11-27'])
def test_bse_regulatory_fee_is_a_named_gap_not_the_shanghai_rate(scope, day):
    answer = resolve(REGULATORY, day, scope, 'BJSE')
    assert answer['status'] == 'OUT_OF_COVERAGE' and answer['result'] is None
    assert answer['known_gap_ids'] == ['G-0532']
    with pytest.raises(KeyError):
        mr.rule_at(REGULATORY, day, scope, 'BJSE')
    assert mr.rule_at(REGULATORY, day, 'stock', 'XSHG') == .00002


@pytest.mark.parametrize('scope', ['etf_bond', 'etf_money'])
def test_waived_etf_without_a_market(scope):
    # one record per exchange (different texts and dates): without a market the question is refused, never answered
    # with the fund rate; the regulatory fee and the fund handling fee have one record for both exchanges
    answer = resolve(HANDLING, '2026-11-27', scope)
    assert answer['status'] == 'DETERMINED' and answer['result']['value'] == 0
    assert answer['record_id'] is None and len(answer['record_ids']) == 2
    assert mr.rule_at(HANDLING, '2026-11-27', scope) == 0
    assert mr.rule_at(REGULATORY, '2026-11-27', scope) == 0
    assert mr.rule_at(HANDLING, '2026-11-27', 'etf') == .00004


FUND_MEMBERS = ['etf_20pct', 'etf_gold', 'etf_commodity', 'etf_crossborder']


@pytest.mark.parametrize('market', ['XSHG', 'XSHE'])
@pytest.mark.parametrize('scope', ['etf'] + FUND_MEMBERS)
def test_fund_handling_fee_and_members(market, scope):
    for day, rate in [('2010-06-01', .000045 if market == 'XSHG' else .0000975),
                      ('2015-08-01', .000045 if market == 'XSHG' else .0000487),
                      ('2021-07-18', .000045 if market == 'XSHG' else .0000487),
                      ('2021-07-19', .00004), ('2026-11-27', .00004)]:
        answer = resolve(HANDLING, day, scope, market)
        assert answer['status'] == 'DETERMINED' and answer['result']['value'] == rate
        assert answer['required_context'] == []
        assert answer['record_id'] == mr.record_at(HANDLING, day, 'etf', market).id


@pytest.mark.parametrize('market', ['XSHG', 'XSHE'])
@pytest.mark.parametrize('scope', ['etf', 'etf_bond', 'etf_money'] + FUND_MEMBERS)
def test_fund_regulatory_fee_covers_every_fund_category(market, scope):
    for day, rate in [('2006-07-01', .00004), ('2011-12-31', .00004), ('2012-01-01', 0), ('2026-11-27', 0)]:
        answer = resolve(REGULATORY, day, scope, market)
        assert answer['status'] == 'DETERMINED' and answer['result']['value'] == rate
        assert answer['record_id'] == mr.record_at(REGULATORY, day, 'etf', market).id


# scope, market, first listing (coverage start), first day waived, known gap before it
WAIVED = [('etf_bond', 'XSHG', '2013-03-25', '2013-02-08', None),
          ('etf_bond', 'XSHE', '2013-08-05', '2013-08-01', None),
          ('etf_money', 'XSHG', '2013-01-28', '2015-08-01', 'G-0530'),
          ('etf_money', 'XSHE', '2014-10-20', '2015-08-01', 'G-0531')]


@pytest.mark.parametrize('scope,market,listed,waived,gap', WAIVED)
def test_bond_and_money_etf_handling_fee_is_never_the_fund_rate(scope, market, listed, waived, gap):
    assert mr.lookup_scope(HANDLING, scope, market) == scope
    for day in (waived, '2021-07-19', '2026-11-27'):
        answer = resolve(HANDLING, day, scope, market)
        assert answer['status'] == 'DETERMINED' and answer['result']['value'] == 0
        assert answer['record_id'].startswith(f'cn.fee.handling_fee_each_side.{scope}.')
        assert mr.rule_at(HANDLING, day, 'etf', market) > 0            # the fund rate is another record
    before = offset(waived, -1)
    answer = resolve(HANDLING, before, scope, market)
    assert answer['status'] == 'OUT_OF_COVERAGE' and answer['result'] is None
    with pytest.raises(KeyError):
        mr.rule_at(HANDLING, before, scope, market)
    if gap:
        assert listed < waived
        for day in (listed, before):
            answer = resolve(HANDLING, day, scope, market)
            assert answer['status'] == 'OUT_OF_COVERAGE' and answer['known_gap_ids'] == [gap]
    else:
        assert waived <= listed                                        # waived before the first fund listed


@pytest.mark.parametrize('market,start', [('XSHG', '2021-02-05'), ('XSHE', '2021-01-29')])
@pytest.mark.parametrize('scope', ['reits', 'reits_day1'])
def test_reit_fees(market, start, scope):
    for day in (start, '2021-06-21', '2026-11-27'):
        for rule in RULES:
            answer = resolve(rule, day, scope, market)
            assert answer['status'] == 'DETERMINED' and answer['result']['value'] == 0
            assert answer['required_context'] == []
    assert resolve(HANDLING, offset(start, -1), scope, market)['status'] == 'OUT_OF_COVERAGE'
    assert resolve(REGULATORY, '2021-01-28', scope, market)['status'] == 'OUT_OF_COVERAGE'


@pytest.mark.parametrize('scope', ['b_share', 'st_b_share'])
def test_b_share_fees(scope):
    for market, day, rate in [('XSHG', '2006-07-01', .00026), ('XSHG', '2015-07-31', .00026),
                              ('XSHE', '2006-12-30', .000301), ('XSHE', '2015-07-31', .000301),
                              ('XSHG', '2015-08-01', .0000487), ('XSHE', '2023-08-27', .0000487),
                              ('XSHG', '2023-08-28', .0000341), ('XSHE', '2026-11-27', .0000341)]:
        assert mr.rule_at(HANDLING, day, scope, market) == rate
        assert resolve(HANDLING, day, scope, market)['record_id'].startswith('cn.fee.handling_fee_each_side.b_share.')
    for market in ('XSHG', 'XSHE'):
        for day, rate in [('2006-07-01', .00004), ('2011-12-31', .00004), ('2012-01-01', .00002), ('2026-11-27', .00002)]:
            assert mr.rule_at(REGULATORY, day, scope, market) == rate
    answer = resolve(HANDLING, '2006-10-01', scope, 'XSHE')
    assert answer['status'] == 'OUT_OF_COVERAGE' and answer['known_gap_ids'] == ['G-0529']
    # the A-share series never answers for B shares, and the other fees of B shares are still asked under `stock`
    assert mr.rule_at(HANDLING, '2010-06-01', 'stock', 'XSHG') == .00011
    assert mr.lookup_scope('stamp_duty_sell', scope, 'XSHG') == scope


@pytest.mark.parametrize('scope,rule', [('etf', REGULATORY), ('b_share', REGULATORY), ('etf_money', REGULATORY)])
def test_retroactive_exemption_and_cut_follow_publication(scope, rule):
    new = 0 if scope.startswith('etf') else .00002
    assert resolve(rule, '2012-03-01', scope, 'XSHG')['result']['value'] == new
    assert resolve(rule, '2012-03-01', scope, 'XSHG', as_of='2012-07-12')['status'] == 'NOT_YET_PUBLISHED'
    assert resolve(rule, '2012-03-01', scope, 'XSHG', as_of='2012-07-13')['result']['value'] == new


def test_fund_gap_before_the_first_szse_table():
    answer = resolve(HANDLING, '2006-10-01', 'etf', 'XSHE')
    assert answer['status'] == 'OUT_OF_COVERAGE' and answer['known_gap_ids'] == ['G-0528']
    assert mr.rule_at(HANDLING, '2006-10-01', 'etf', 'XSHG') == .000045


@pytest.mark.parametrize('rule', RULES)
@pytest.mark.parametrize('market,scope', [('XHKG', 'hk_stock'), ('XHKG', 'hk_etf_part_b'),
                                        ('XNYS', 'us_stock'), ('XNAS', 'us_etf')])
def test_other_markets_remain_out_of_coverage(rule, market, scope):
    assert mr.lookup_scope(rule, scope, market) == scope
    assert resolve(rule, '2026-11-27', scope, market)['status'] == 'OUT_OF_COVERAGE'


def test_every_record_is_a_small_fraction():
    # catches a per-mille figure typed as a percentage (not for the smallest bond rates); 0 is a sourced waiver or
    # exemption. The largest recorded rate is the BSE 0.5‰; outside the BSE and B shares nothing reaches 0.15‰.
    recs = [r for r in mr.records() if r.rule in RULES]
    assert len(recs) == len(HISTORY) == 39
    for r in recs:
        assert isinstance(r.value, (int, float)) and not isinstance(r.value, bool), r.id
        bound = 0.00051 if r.scope in ('bse_stock', 'b_share') else 0.00015
        assert 0 <= r.value < bound, f"{r.id}: {r.value}"
        assert r.unit is None, r.id
        assert r.verification == 'single-source', r.id


def test_targets_and_gap_days():
    # scripts/ is not a package: put it on the path, as tests/test_coverage_targets.py does (a bare `pytest` run does
    # not have the repository root on sys.path, unlike `python -m pytest`)
    import sys
    scripts = str(Path(__file__).resolve().parents[1] / 'scripts')
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from coverage_report import run
    rep = run('2026-12-02')
    rows = [t for t in rep['rows'] if t['rule'] in RULES]
    both = {(m, s, r) for m in ('XSHG', 'XSHE') for s in ('stock', 'convertible', 'etf', 'reits', 'b_share') for r in RULES}
    waived = {(m, s, HANDLING) for m in ('XSHG', 'XSHE') for s in ('etf_bond', 'etf_money')}
    assert {(t['market'], t['scope'], t['rule']) for t in rows} == both | waived | {('BJSE', 'bse_stock', HANDLING)}
    assert len(rows) == 25
    gaps = {(t['market'], t['scope'], t['rule']): sum(g['days'] for g in t['gaps']) for t in rows if t['gaps']}
    assert gaps == {('XSHG', 'convertible', HANDLING): 365,           # G-0526
                    ('XSHE', 'convertible', HANDLING): 182,           # G-0527
                    ('XSHE', 'etf', HANDLING): 182,                   # G-0528
                    ('XSHE', 'b_share', HANDLING): 182,               # G-0529
                    ('XSHG', 'etf_money', HANDLING): 915,             # G-0530
                    ('XSHE', 'etf_money', HANDLING): 285}             # G-0531
    assert not rep['failing_targets']
    targets = yaml.safe_load((Path(__file__).resolve().parents[1] / 'coverage/cn_targets.yaml').read_text())['targets']
    by_id = {t['id']: t for t in targets}
    for target in (t for t in targets if t['rule'] in RULES and t['scope'] in ('stock', 'convertible')):
        template = next(t for t in targets if t['rule'] == 'stamp_duty_sell'
                        and (t['market'], t['scope']) == (target['market'], target['scope']))
        assert target['applies_to'] == [x for x in template['applies_to'] if x not in ('b_share', 'st_b_share')]
        assert target['start'] == '2006-07-01' and target['existence'] == 'a_share_floor'
    for market in ('XSHG', 'XSHE'):
        # bond and money-market ETFs are left out of the fund handling-fee target and have targets of their own
        assert by_id[f'{market}:etf:{HANDLING}']['applies_to'] == ['etf_20pct', 'etf_gold', 'etf_commodity', 'etf_crossborder']
        assert set(by_id[f'{market}:etf:{REGULATORY}']['applies_to']) == set(
            by_id[f'{market}:etf:stamp_duty_sell']['applies_to'])
        for rule in RULES:
            assert by_id[f'{market}:b_share:{rule}']['applies_to'] == ['st_b_share']
            assert by_id[f'{market}:reits:{rule}']['applies_to'] == ['reits_day1']
    gap_ids = {g['gap_id'] for g in mr.known_gaps() if g['rule'] in RULES}
    assert gap_ids == {f'G-{n:04d}' for n in range(526, 533)}       # G-0532: BSE regulatory fee, not targeted
