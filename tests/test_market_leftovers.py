"""Prerequisites for market decisions: reject ambiguity and invalidate derivations."""
import copy
from pathlib import Path
import shutil
import pytest
import yaml
import marina_rules_core as mr
from marina_rules_core import registry, mcp_server


def test_current_scope_markets_cover_every_record():
    for r in mr.records():
        assert set(r.market.split('+')) <= set(registry.scope(r.scope).markets), r.id


def test_duplicate_yaml_keys_are_rejected(tmp_path):
    path=tmp_path/'markets.yaml'
    path.write_text('schema: 1.3\nschema: 1.3\n')
    with pytest.raises(ValueError,match='duplicate YAML key'):
        registry.document(path)


def test_duplicate_prefixes_are_rejected():
    data=registry._from_yaml(mr.DATA_DIR)
    data['allocation'].append(dict(data['allocation'][0]))
    with pytest.raises(ValueError,match='duplicate code allocation prefix'):
        registry._validate(data)


def test_longest_active_prefix_wins_and_unknown_is_explicit(monkeypatch):
    data=registry._from_yaml(mr.DATA_DIR)
    row=dict(data['allocation'][-2],prefix='15',exchange='XSHE',security_class='fund')
    data['allocation'].append(row)
    registry._validate(data)
    index=registry._index(data,mr.records())
    monkeypatch.setattr(registry,'_data',lambda:index)
    assert registry.code('159001').security_class=='fund'
    assert registry.code('159001').exchange=='XSHE'
    assert registry.code('199001').security_class=='fund_or_bond'
    assert registry.code('777777').exchange is None
    assert registry.code('777777').security_class is None


def test_record_market_references_are_checked():
    data=registry._from_yaml(mr.DATA_DIR)
    data['markets']['XSHE']['record']=next(r.id for r in mr.records() if r.market=='XHKG')
    with pytest.raises(ValueError,match='not of that market'):
        registry._validate_references(data,mr.DATA_DIR,mr.records())


def test_scope_market_validation_refuses_inconsistent_records():
    data=registry._from_yaml(mr.DATA_DIR)
    data['scopes']['cn']['stock']['markets']=['XSHG']
    with pytest.raises(ValueError,match='outside scope'):
        registry._validate_references(data,mr.DATA_DIR,mr.records())


def test_unknown_coverage_scope_has_same_refusal(capsys):
    from marina_rules_core import cli
    with pytest.raises(registry.RegistryGap): mr.coverage('XSHG','bogus',['tick_size'],'2024-01-01','2025-01-01')
    with pytest.raises(mcp_server.ToolFailure,match='unknown scope'):
        mcp_server.run_tool('coverage',dict(market='XSHG',scope='bogus',rules=['tick_size'],start='2024-01-01',end='2025-01-01'))
    # No CLI coverage subcommand exists; the query entry shares the registry refusal
    # envelope, tested in test_market_semantics for the contract itself.


def test_records_cache_clear_rebuilds_declared_orders(tmp_path,monkeypatch):
    data=tmp_path/'data';shutil.copytree(mr.DATA_DIR,data)
    monkeypatch.setattr(mr,'DATA_DIR',str(data))
    mr.records.cache_clear()
    try:
        assert registry.price_scope('limit_price_min_tick','main_board','XSHE','2020-01-02')=='stock'
        targets=[r for r in mr.records() if r.rule=='limit_price_min_tick' and r.scope=='stock'
                 and 'XSHE' in r.market.split('+') and r.active_on('2020-01-02')]
        assert targets
        for filename in {r.file for r in targets}:
            path=data/filename;doc=yaml.safe_load(path.read_text())
            for row in doc['records']:
                if row['id'] in {r.id for r in targets}: row['effective_from']='2021-01-01'
            path.write_text(yaml.safe_dump(doc,allow_unicode=True,sort_keys=False))
        mr.records.cache_clear()  # Only invalidation entry point, no registry.clear.
        with pytest.raises(registry.RecordLookupGap):
            registry.price_scope('limit_price_min_tick','main_board','XSHE','2020-01-02')
    finally:
        mr.records.cache_clear()


def test_fee_missing_record_restores_interval_hint():
    with pytest.raises(KeyError,match='records of this rule exist for'):
        mr._transfer_fee_record('1990-01-01','XSHG',False)
