"""Query-scope filters agree with the product's market and rule routing."""
import shutil

import pytest
import marina_rules_core as mr
from marina_rules_core.contract import resolve
from test_diff_registry import edit, compare, behavioral


@pytest.fixture
def roots(tmp_path):
    paths = [tmp_path / 'old', tmp_path / 'new']
    for path in paths:
        shutil.copytree(mr.DATA_DIR, path)
    return paths


def change_record(root, filename, record_id, **fields):
    def change(doc):
        record = next(r for r in doc['records'] if r['id'] == record_id)
        record.update(fields)
    edit(root, filename, change)


def answer(root, monkeypatch, call):
    with monkeypatch.context() as patch:
        patch.setattr(mr, 'DATA_DIR', str(root))
        mr.records.cache_clear()
        try:
            return call()
        finally:
            mr.records.cache_clear()


def price(scope, market):
    try:
        return mr.limit_price(10.11, scope, '2019-01-03', market)
    except (KeyError, ValueError) as exc:
        return (type(exc).__name__, str(exc))


@pytest.mark.parametrize('scope,market,changed', [
    ('hk_stock', 'XHKG', False), ('shfe_cu', 'XSGE', False),
    ('us_stock', 'XNAS', False), ('st_main', 'XSHG', True)])
def test_rounding_filter_matches_product_query(roots, monkeypatch, scope, market, changed):
    change_record(roots[1], 'cn/equity_price_limits.yaml', 'cn.limit.rounding.1996-12-16',
                  value='toward_prev_close')
    before, after = [answer(root, monkeypatch, lambda: price(scope, market)) for root in roots]
    assert (before != after) == changed
    for rule in (None, 'limit_price_rounding'):
        result = compare(roots, scope=scope, rule=rule)
        assert bool(result['changes']) == bool(result['rerun_intervals']) == changed
        assert result['rerun_all_dates'] == []
        assert all(c['key'][2] == 'limit_price_rounding' for c in result['changes'])
        assert 'bse_stock' not in result['scope_filter']['expanded'].get('limit_price_min_tick', [])
    assert compare(roots, scope=scope, rule='tick_size')['changes'] == []


def test_route_for_one_rule_does_not_include_other_rule_records(roots, monkeypatch):
    change_record(roots[1], 'cn/equity_fees.yaml', 'cn.fee.stamp_duty_sell.2008-09-19', value=0.002)
    call = lambda: behavioral(resolve('stamp_duty_sell', '2019-01-03', 'st_main', 'XSHG'))
    before, after = [answer(root, monkeypatch, call) for root in roots]
    assert before == after
    result = compare(roots, scope='st_main')
    assert result['changes'] == result['rerun_intervals'] == []
    assert 'stamp_duty_sell' not in result['scope_filter']['expanded']


def test_global_rule_change_targets_requested_market_scope_once(roots, monkeypatch):
    for root in roots:
        edit(root, 'hk/scopes.yaml', lambda d: d['scopes']['hk_stock'].update(requires=['spread_table']))
        edit(root, 'cn/rules.yaml', lambda d: d['rules']['stamp_duty_sell']['context_by_registry'].update(hk=[]))
    edit(roots[1], 'cn/rules.yaml', lambda d: d['rules']['stamp_duty_sell']['context_by_registry'].update(hk=['spread_table']))
    call = lambda: behavioral(resolve('stamp_duty_sell', '2019-01-03', 'hk_stock', 'XHKG'))
    before, after = [answer(root, monkeypatch, call) for root in roots]
    assert before != after
    for rule in (None, 'stamp_duty_sell'):
        result = compare(roots, scope='hk_stock', rule=rule)
        assert [c['key'] for c in result['changes']] == [('XHKG', 'hk_stock', 'stamp_duty_sell')]
        assert [(i['market'], i['scope'], i['rule']) for i in result['rerun_all_dates']] == [
            ('XHKG', 'hk_stock', 'stamp_duty_sell')]
    assert compare(roots, scope='shfe_cu')['changes'] == []
    assert compare(roots, scope='hk_stock', rule='tick_size')['changes'] == []


def test_lookup_chain_stops_at_product_storage_target(roots, monkeypatch):
    import yaml
    tick = next(r for r in mr.records() if r.scope == 'stock' and r.rule == 'tick_size'
                and 'XSHG' in r.market.split('+') and r.active_on('2022-01-03'))
    for root in roots:
        def chain(doc):
            # st_main -> stock -> route_tail: the second arrow is not followed.
            doc['scopes']['stock']['lookup']['tick_size'] = 'route_tail'
            doc['scopes']['route_tail'] = dict(description='Stored tick', requires=[],
                markets=['XSHG'], security_class='stock', lookup={'default':'self'}, price_lookup={})
        edit(root, 'cn/scopes.yaml', chain)
        record = dict(id='fixture.tick.tail', market='XSHG', scope='route_tail', rule='tick_size',
                      value=0.01, unit=tick.unit, effective_from='2020-01-01', effective_to=None,
                      verification='verified', sources=[{'url':'https://example.invalid/tick', 'content_sha256':'0'*64, 'quote':'Synthetic tick fixture'}], notes='')
        (root / 'cn/route_ticks.yaml').write_text(yaml.safe_dump({'schema':1, 'records':[record]}))
    change_record(roots[1], 'cn/route_ticks.yaml', 'fixture.tick.tail', value=0.02)
    call = lambda: behavioral(resolve('tick_size', '2022-01-03', 'st_main', 'XSHG'))
    before, after = [answer(root, monkeypatch, call) for root in roots]
    assert before == after and before['status'] == 'DETERMINED'
    result = compare(roots, scope='st_main', rule='tick_size')
    assert result['scope_filter']['expanded'] == {'tick_size': ['stock']}
    assert result['changes'] == result['rerun_intervals'] == []
    # The first hop still matters: change its stored tick and query the same scope.
    change_record(roots[1], tick.file, tick.id, value=0.02)
    assert answer(roots[1], monkeypatch, call) != before
    result = compare(roots, scope='st_main', rule='tick_size')
    assert len(result['changes']) == 1 and result['changes'][0]['key'][1] == 'stock'


def test_requested_scope_constraints_survive_storage_routing(roots, monkeypatch):
    edit(roots[1], 'cn/scopes.yaml', lambda d: d['scopes']['st_main']['asserts'].update(board='chinext'))
    call = lambda: behavioral(resolve('tick_size', '2022-01-03', 'st_main', 'XSHG',
                                      context={'board':'main_board', 'st_status':True}))
    before, after = [answer(root, monkeypatch, call) for root in roots]
    assert before['status'] == 'DETERMINED' and before != after
    result = compare(roots, scope='st_main', rule='tick_size')
    assert result['scope_filter']['expanded'] == {'tick_size':['stock']}
    assert {c['key'] for c in result['changes']} == {
        ('XSHG','st_main','tick_size'), ('XSHE','st_main','tick_size')}
    assert {(i['market'], i['scope'], i['rule']) for i in result['rerun_all_dates']} == {
        ('XSHG','st_main','tick_size'), ('XSHE','st_main','tick_size')}
