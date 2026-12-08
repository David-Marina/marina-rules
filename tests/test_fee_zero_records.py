"""Explicit non-levy records and China-only fee family/context semantics."""
import datetime as dt
from pathlib import Path
import re

import pytest
import yaml

import marina_rules as mr
from marina_rules.contract import resolve
from marina_rules_core import _CN_FEE_RULES
from marina_rules_core.sourcehash import content_sha256, html_to_text

ROOT = Path(__file__).resolve().parents[1]
ZERO_RULES = ('stamp_duty_sell', 'stamp_duty_buy', 'transfer_fee_each_side')
STARTS = {'convertible': '2006-07-01', 'etf': '2006-07-01', 'reits': '2021-01-29'}
MEMBERS = {'convertible_day1': 'convertible', 'reits_day1': 'reits',
           **dict.fromkeys(('etf_20pct', 'etf_bond', 'etf_money', 'etf_gold', 'etf_commodity', 'etf_crossborder'), 'etf')}
CONTEXTS = {'convertible_day1': {'listing_day_index': 1}, 'reits_day1': {'listing_day_index': 1},
            'etf_20pct': {'fund_constituents': 'all_20pct_band'}, 'etf_bond': {'fund_type': 'bond_etf'},
            'etf_money': {'fund_type': 'money_market'}, 'etf_gold': {'fund_type': 'gold_etf'},
            'etf_commodity': {'fund_type': 'commodity_futures_etf'},
            'etf_crossborder': {'fund_type': 'cross_border', 'underlying_t0': True}}


def assert_zero(rule, day, scope, market, context=None):
    family = MEMBERS.get(scope, scope)
    answer = resolve(rule, day, scope, market, context)
    assert answer['status'] == 'DETERMINED', answer
    assert answer['result']['value'] == 0.0
    assert answer['record_id'] == f'cn.fee.{rule}.{family}.{STARTS[family]}'
    assert answer['required_context'] == []


@pytest.mark.parametrize('scope', STARTS)
@pytest.mark.parametrize('rule', ZERO_RULES)
@pytest.mark.parametrize('market', ('XSHG', 'XSHE'))
def test_zero_interval(scope, rule, market):
    days = [STARTS[scope], '2026-11-27']
    if scope != 'reits':
        days.append('2010-06-01')
    for day in days:
        assert_zero(rule, day, scope, market)
    before = (dt.date.fromisoformat(STARTS[scope]) - dt.timedelta(days=1)).isoformat()
    assert resolve(rule, before, scope, market)['status'] == 'OUT_OF_COVERAGE'


@pytest.mark.parametrize('scope', MEMBERS)
@pytest.mark.parametrize('rule', ZERO_RULES)
@pytest.mark.parametrize('market', ('XSHG', 'XSHE'))
@pytest.mark.parametrize('with_context', (False, True))
def test_member_zero_interval(scope, rule, market, with_context):
    context = CONTEXTS[scope] if with_context else None
    family = MEMBERS[scope]
    days = [STARTS[family], '2026-11-27'] + (['2010-06-01'] if family != 'reits' else [])
    for day in days:
        assert_zero(rule, day, scope, market, context)
    before = (dt.date.fromisoformat(STARTS[family]) - dt.timedelta(days=1)).isoformat()
    assert resolve(rule, before, scope, market, context)['status'] == 'OUT_OF_COVERAGE'


def test_convertible_commission_context_and_gap():
    for scope, ctx in [('convertible', None), ('convertible_day1', None),
                       ('convertible_day1', {'listing_day_index': 1})]:
        answer = resolve('commission_cap', '2020-06-01', scope, 'XSHG', ctx)
        assert answer['status'] == 'DETERMINED'
        assert answer['result']['value'] == 0.0002
        assert mr.record_at('commission_cap', '2020-06-01', 'convertible', 'XSHG').id == answer['record_id']
    answer = resolve('commission_cap', '2020-06-01', 'convertible', 'XSHG', {'listing_day_index': 1})
    assert answer['status'] == 'MISSING_CONTEXT'
    assert answer['context_conflicts'][0]['key'] == 'listing_day_index'
    assert answer['missing_context'] == []
    for scope in ('convertible', 'convertible_day1'):
        assert resolve('commission_cap', '2026-11-27', scope, 'XSHG')['status'] == 'OUT_OF_COVERAGE'


@pytest.mark.parametrize('member', MEMBERS)
@pytest.mark.parametrize('rule', ('commission_cap', 'commission_min_per_order_cny', 'session_schedule'))
def test_other_member_rules_resolve_without_context(member, rule):
    family = MEMBERS[member]
    day = '2020-06-01' if family == 'convertible' else '2026-11-27'
    record = mr.record_at(rule, day, family, 'XSHG')
    for context in (None, CONTEXTS[member]):
        answer = resolve(rule, day, member, 'XSHG', context)
        assert answer['status'] == 'DETERMINED', answer
        assert answer['record_id'] == record.id
        assert answer['result']['value'] == record.value


@pytest.mark.parametrize('member', ('convertible_day1', 'reits_day1'))
def test_day_one_holding_rule_resolves_without_context(member):
    answer = resolve('min_holding_days', '2026-11-27', member, 'XSHG')
    assert answer['status'] == 'DETERMINED'
    assert answer['result']['value'] == mr.rule_at('min_holding_days', '2026-11-27', MEMBERS[member], 'XSHG')


def test_checker_still_excludes_nonstock_fee_floors():
    from marina_rules.check import check_rows
    rows = [dict(date='2026-11-27', code=code, scope=scope, market='XSHG', side='sell',
                 price='100', prev_close='100', fee='0', turnover='100000', **context)
            for code, scope, context in [('113000', 'convertible', {'listing_day_index': '2'}),
                                         ('510300', 'etf', {'fund_constituents': 'mixed'}),
                                         ('508000', 'reits', {'listing_day_index': '2'})]]
    answer = check_rows(rows)
    assert answer['fee_check']['rows_checked'] == 0
    assert answer['fee_check']['rows_not_checked'] == 3
    assert not answer['findings']


@pytest.mark.parametrize('scope,rule', [('convertible', 'price_limit_pct'),
                                      ('convertible_day1', 'price_limit_pct_of_issue_price'),
                                      ('reits', 'price_limit_pct'), ('reits_day1', 'price_limit_pct')])
def test_price_limits_still_need_listing_context(scope, rule):
    answer = resolve(rule, '2026-11-27', scope, 'XSHG')
    assert answer['status'] == 'MISSING_CONTEXT'
    assert 'listing_day_index' in answer['missing_context']


@pytest.mark.parametrize('scope,bad', [('etf_20pct', {'fund_constituents': 'mixed'}),
                                     ('etf_bond', {'fund_type': 'gold_etf'}),
                                     ('etf_crossborder', {'underlying_t0': False}),
                                     ('convertible_day1', {'listing_day_index': 2})])
def test_supplied_member_contradictions_are_not_ignored(scope, bad):
    answer = resolve('stamp_duty_sell', '2026-11-27', scope, 'XSHG', bad)
    assert answer['status'] == 'MISSING_CONTEXT'
    assert answer['context_conflicts']


def test_hong_kong_preserves_context_and_absent_rule_behavior():
    answer = resolve('stamp_duty_sell', '2026-11-27', 'hk_etf_part_b', 'XHKG')
    # The pristine baseline skips missing-context refusal for rules absent from this scope.
    # Fees live under hk_etf; changing this to MISSING_CONTEXT would change Hong Kong behavior.
    assert answer['status'] == 'OUT_OF_COVERAGE'
    assert answer['required_context'] == ['spread_table']
    answer = resolve('tick_size_table', '2026-11-27', 'hk_etf_part_b', 'XHKG')
    assert answer['status'] == 'MISSING_CONTEXT'
    assert answer['missing_context'] == ['spread_table']


def test_member_mapping_equals_coverage_targets():
    targets = yaml.safe_load((ROOT / 'coverage/cn_targets.yaml').read_text())['targets']
    rules = _CN_FEE_RULES | {'min_holding_days', 'session_schedule'}
    declared = {(t['market'], member, t['rule']): t['scope']
                for t in targets if t['scope'] in STARTS and t['rule'] in rules
                for member in t.get('applies_to', [])}
    # transfer_fee_par_value has no target for these products; its fee-family routing is still defined.
    # A family target may run across a known gap; the mapping does not depend on what is recorded.
    target_rules = {t['rule'] for t in targets if t['scope'] in STARTS and t['rule'] in rules}
    actual = {(market, member, rule): mr.lookup_scope(rule, member, market)
              for market in ('XSHG', 'XSHE') for member in MEMBERS for rule in target_rules
              if mr.lookup_scope(rule, member, market) != member}
    assert {"handling_fee_each_side", "regulatory_fee_each_side"} <= target_rules
    assert actual == declared
    own = {"etf_bond", "etf_money"}                 # waived by provisions of their own: not read from `etf`
    for member, family in MEMBERS.items():
        for rule in ("transfer_fee_par_value", "handling_fee_each_side", "regulatory_fee_each_side"):
            expected = member if rule == "handling_fee_each_side" and member in own else family
            assert mr.lookup_scope(rule, member, "XSHG") == expected
    for scope in mr.scopes('cn'):
        if scope not in MEMBERS:
            for rule in rules:
                expected = "b_share" if scope == "st_b_share" and rule in (
                    "handling_fee_each_side", "regulatory_fee_each_side") else scope
                assert mr.lookup_scope(rule, scope, 'XSHG') == expected
    assert mr.lookup_scope("handling_fee_each_side", "stock", "BJSE") == "bse_stock"
    # With no record in either candidate there is no unique storage target for this undated inventory.
    with pytest.raises(mr.registry.RecordLookupGap, match="supply a date"):
        mr.lookup_scope("regulatory_fee_each_side", "stock", "BJSE")
    assert mr.lookup_scope("stamp_duty_sell", "stock", "BJSE") == "stock"
    assert mr.lookup_scope("handling_fee_each_side", "stock", "XSHG+XSHE+BJSE") == "stock"
    assert mr.lookup_scope("handling_fee_each_side", "stock", "XSHG") == "stock"
    assert mr.lookup_scope("handling_fee_each_side", "stock") == "stock"
    for market, prefix in [('XHKG', 'hk'), ('XNYS', 'us')]:
        for scope in mr.scopes(prefix):
            for rule in rules:
                assert mr.lookup_scope(rule, scope, market) == scope


@pytest.mark.parametrize('member', MEMBERS)
def test_all_apis_share_the_member_lookup(member):
    family = MEMBERS[member]
    for rule in _CN_FEE_RULES | {'min_holding_days', 'session_schedule'}:
        if mr.lookup_scope(rule, member, 'XSHG') != family:
            continue
        intervals = mr.rules_for(family, 'XSHG').get(rule)
        if not intervals:
            assert rule not in mr.rules_for(member, 'XSHG')
            continue
        assert mr.rules_for(member, 'XSHG')[rule] == intervals
        day = intervals[0][0]
        assert mr.rule_at(rule, day, member, 'XSHG') == mr.rule_at(rule, day, family, 'XSHG')
        end = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
        answer = mr.coverage('XSHG', member, [rule], day, end)
        assert answer['status'] == 'complete'
        assert mr.record_at(rule, day, family, 'XSHG').id in answer['records']



def test_no_record_is_hidden_behind_the_member_scope_lookup():
    """The lookup sends a member scope to its family unconditionally. A record stored under the member scope for a
    rule that is mapped would then be readable through record_at() only: there must be none."""
    import marina_rules as mr
    fees = set(mr._CN_FEE_RULES) | {"session_schedule"}
    day_one = {"convertible_day1", "reits_day1"}
    hidden = sorted((r.id) for r in mr.records() if r.scope in mr._CN_MEMBER_SCOPE and
                    (r.rule in fees or (r.rule == "min_holding_days" and r.scope in day_one))
                    and mr.lookup_scope(r.rule, r.scope, r.market.split("+")[0]) != r.scope)
    assert hidden == []
    # the handling fee of bond and money-market ETFs is the one fee stored under a member scope, and it is read there
    own = {r.scope for r in mr.records() if r.scope in mr._CN_MEMBER_SCOPE and r.rule in fees}
    assert own <= {"etf_bond", "etf_money"}
    assert all(mr.lookup_scope("min_holding_days", s, "XSHG") == s for s in mr._CN_MEMBER_SCOPE if s not in day_one)


def test_member_scope_lookup_without_a_market_and_on_other_markets():
    import marina_rules as mr
    from marina_rules.contract import resolve
    d = resolve("stamp_duty_sell", "2026-11-27", "convertible_day1")          # no market: the China family
    assert d["status"] == "DETERMINED" and d["result"]["value"] == 0.0
    assert d["record_id"] == "cn.fee.stamp_duty_sell.convertible.2006-07-01"
    d = resolve("stamp_duty_sell", "2026-11-27", "convertible", "BJSE")       # recorded for XSHG and XSHE only
    assert d["status"] == "OUT_OF_COVERAGE" and d["result"] is None
    for scope in mr._CN_MEMBER_SCOPE:                                           # other families: nothing is mapped
        assert mr.lookup_scope("stamp_duty_sell", scope, "XHKG") == scope
        assert mr.lookup_scope("stamp_duty_sell", scope, "XNYS") == scope
    for board in ("main_board", "star", "st_main"):                             # a stock's fees are asked under `stock`
        assert mr.lookup_scope("stamp_duty_sell", board, "XSHG") == board
        d = resolve("stamp_duty_sell", "2026-11-27", board, "XSHG")
        assert d["status"] == "OUT_OF_COVERAGE" and "stock" in d["reason"]


def test_what_a_cautious_caller_gets_from_the_zero_records():
    """No published_at and single-source: with as_of the answer is UNKNOWN_PUBLICATION, with a verified threshold
    UNVERIFIED. Documented in SCHEMA; pinned here so that the documentation cannot drift from the behaviour."""
    from marina_rules.contract import resolve
    for scope in ("convertible", "etf", "reits"):
        for rule in ("stamp_duty_sell", "stamp_duty_buy", "transfer_fee_each_side"):
            assert resolve(rule, "2026-11-27", scope, "XSHG", as_of="2026-11-27")["status"] == "UNKNOWN_PUBLICATION"
            assert resolve(rule, "2026-11-27", scope, "XSHG", None, "verified")["status"] == "UNVERIFIED"
            assert resolve("transfer_fee_par_value", "2010-06-01", scope, "XSHG")["status"] == "OUT_OF_COVERAGE"


def test_the_zero_records_point_to_the_other_fee_rules():
    import marina_rules as mr
    new = [r for r in mr.records() if r.rule in ("stamp_duty_sell", "stamp_duty_buy", "transfer_fee_each_side")
           and r.scope in ("convertible", "etf", "reits")]
    assert len(new) == 9
    for r in new:
        assert r.value == 0.0 and "经手费" in r.notes
        if r.scope == "convertible":
            assert "handling_fee_each_side, regulatory_fee_each_side, recorded for convertible bonds" in r.notes
        else:
            assert "are separate rules (handling_fee_each_side, regulatory_fee_each_side;" in r.notes
            assert "NOT recorded" not in r.notes
        assert not any("/202512/" in s["url"] for s in r.sources)              # the tables that are gone are not cited
    early = [r for r in new if r.rule.startswith("stamp_duty") and r.effective_from == "2006-07-01"]
    assert len(early) == 4 and all(min(s["date"] for s in r.sources if s["date"]) <= "2005-01-24" for r in early)
