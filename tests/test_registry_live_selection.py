"""live record selection, strict registry grammar and explicit refusals."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml
import marina_rules_core as mr
from marina_rules_core import registry, equity, check, read, contract, cli

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests/fixtures'
BASE = json.loads((FIXTURES / 'registry_live_selection_base.json').read_text())


def clear():
    for fn in (mr.records, mr.scopes, mr.known_gaps, mr.dataset_digest, mr._tracking_entries):
        fn.cache_clear()


@pytest.fixture
def modified_data(tmp_path, monkeypatch):
    data = tmp_path / 'data'
    shutil.copytree(mr.DATA_DIR, data)
    monkeypatch.setattr(mr, 'DATA_DIR', str(data))
    clear()
    yield data
    clear()


def test_added_scope_records_change_price_without_registry_edits(modified_data):
    assert mr.limit_price(0.04, 'star', '2025-06-03', 'XSHG') == (0.05, 0.03)
    shutil.copyfile(FIXTURES / 'registry_added_records.yaml', modified_data / 'cn/added.yaml')
    clear()
    assert list(mr.limit_price(0.04, 'star', '2025-06-03', 'XSHG')) == BASE['added_records_limit_price'] == [0.04, 0.04]
    # Strict selection ignores unverified records at each step of the declared order.
    assert mr.limit_price(0.04, 'star', '2025-06-03', 'XSHG', strict=True) == (0.05, 0.03)
    assert registry.price_scope('limit_price_rounding', 'star', 'XSHG', '2025-01-01') == 'stock'
    assert registry.price_scope('limit_price_rounding', 'star', 'XSHG', '2025-01-02') == 'star'


def test_substitute_boundary_moves_with_first_record(modified_data):
    source = next(r for r in mr.records() if r.scope == 'stock' and r.rule == 'tick_size')
    doc = {'schema': 1.2, 'market': source.market, 'records': [dict(
        id='test.earlier.tick', scope='stock', rule='tick_size', value=0.01,
        effective_from='2000-01-01', effective_to='2006-07-01', verification='unverified')]}
    (modified_data / 'cn/earlier.yaml').write_text(yaml.safe_dump(doc))
    clear()
    assert registry.rounding_tick_basis('stock', 'XSHG', '1999-12-31') == ('substitute', 0.01)
    assert registry.rounding_tick_basis('stock', 'XSHG', '2000-01-01') == ('record', 'stock')


@pytest.mark.parametrize('file,path,value,match', [
    ('markets.yaml', ['markets','XSHG','record'], 'dangling.id', r'markets.yaml.*record.*dangling'),
    ('cn/scopes.yaml', ['scopes','star','price_lookup','limit_price_rounding','order'], ['absent'], r'scopes.yaml.*star.*target'),
    ('cn/scopes.yaml', ['scopes','stock','substitute','tick_size','gap'], 'G-no', r'scopes.yaml.*substitute.*gap'),
    ('cn/scopes.yaml', ['scopes','star','lookup','default'], 'absent', r'scopes.yaml.*star.*lookup'),
])
def test_dangling_references_refuse_dataset(modified_data, file, path, value, match):
    target = modified_data / file
    doc = yaml.safe_load(target.read_text())
    parent = doc
    for key in path[:-1]: parent = parent[key]
    parent[path[-1]] = value
    target.write_text(yaml.safe_dump(doc))
    with pytest.raises(ValueError, match=match): registry._from_yaml(str(modified_data))


def test_documented_schema_is_exact_runtime_grammar():
    assert json.loads((ROOT / 'docs/registry.schema.json').read_text()) == registry.json_schema()


def grammar_cases():
    """One bad extra key, missing required key and wrong type per declared structure.

    Traverse real documents, selecting the matching union branch. Deduplicate by
    schema shape so repeated scopes do not multiply fixture or disk space.
    """
    cases, seen = [], set()
    def walk(value, schema, filename, path):
        if 'oneOf' in schema:
            for branch in schema['oneOf']:
                try: registry._validate_node(value, branch, 'fixture')
                except ValueError: continue
                walk(value, branch, filename, path)
            return
        signature = json.dumps(schema, sort_keys=True)
        if signature not in seen:
            seen.add(signature)
            if schema.get('type') == 'object' and schema['additionalProperties'] is False:
                cases.append((filename, path, 'extra', 'bogus_field'))
            if schema.get('required'):
                for key in schema['required']:
                    cases.append((filename, path, 'missing', key))
            if 'type' in schema or 'const' in schema or 'enum' in schema:
                cases.append((filename, path, 'value', ['wrong-shape'] if not isinstance(value, list) else {'bogus_field': True}))
            if 'enum' in schema or 'const' in schema:
                cases.append((filename, path, 'value', 'guess'))
            if 'format' in schema:
                cases.append((filename, path, 'value', '2024-02-31'))
            if 'pattern' in schema:
                cases.append((filename, path, 'value', 'not-a-prefix'))
        if isinstance(value, dict):
            properties = schema.get('properties', {})
            for key, item in value.items():
                child = properties[key] if key in properties else schema['additionalProperties']
                walk(item, child, filename, path + [key])
        elif isinstance(value, list):
            for i, item in enumerate(value): walk(item, schema['items'], filename, path + [i])
    for filename in ('markets.yaml', 'cn/scopes.yaml', 'hk/scopes.yaml', 'us/scopes.yaml',
                     'cn/code_allocation.yaml', 'cn/rules.yaml'):
        doc = yaml.safe_load((ROOT / 'data' / filename).read_text())
        walk(doc, registry.DOCUMENT_SCHEMAS[Path(filename).name], filename, [])
    return cases


@pytest.mark.parametrize('filename,path,action,value', grammar_cases())
def test_strict_document_grammar(tmp_path, filename, path, action, value):
    doc = yaml.safe_load((ROOT / 'data' / filename).read_text())
    target = doc
    for key in path: target = target[key]
    if action == 'extra': target[value] = True
    elif action == 'missing': del target[value]
    elif path:
        parent = doc
        for key in path[:-1]: parent = parent[key]
        parent[path[-1]] = value
    else: doc = value
    file = tmp_path / Path(filename).name
    file.write_text(yaml.safe_dump(doc))
    with pytest.raises(ValueError, match=Path(filename).name): registry.document(file)


@pytest.mark.parametrize('command', [['-c', 'import marina_rules_core'],
                                    ['-m', 'marina_rules_core.cli', 'version']])
def test_schema_12_refused_at_import(tmp_path, command):
    site = tmp_path / 'site'
    shutil.copytree(ROOT / 'src/marina_rules_core', site / 'marina_rules_core')
    shutil.copytree(ROOT / 'tests/fixtures/old_data_package/marina_rules', site / 'marina_rules')
    shutil.copytree(FIXTURES / 'schema_1_2', site / 'marina_rules/data')
    result = subprocess.run([sys.executable, '-B'] + command, cwd=site,
        env=dict(os.environ, PYTHONPATH=str(site)), text=True, capture_output=True)
    assert result.returncode == 1 and not result.stdout and 'Traceback' in result.stderr
    last = result.stderr.strip().splitlines()[-1]
    assert 'IncompatibleData' in last and 'schema 1.2' in last
    assert 'Upgrade the data: pip install -U marina-rules - or' in last
    assert last.endswith('"marina-rules-core==1.1.0"')


UNKNOWN = {
    'rule_at': lambda: mr.rule_at('tick_size','2023-04-10','foo','XSHG'),
    'record_at': lambda: mr.record_at('tick_size','2023-04-10','foo','XSHG'),
    'min_tick_band': lambda: mr.min_tick_band('foo','2023-04-10','XSHG'),
    'limit_price': lambda: mr.limit_price(1,'foo','2023-04-10','XSHG'),
    'tick_size': lambda: mr.tick_size('foo','2023-04-10','XSHG'),
    'tick_family': lambda: mr.tick_family('foo','XSHG'),
    'lookup_scope': lambda: mr.lookup_scope('tick_size','foo','XSHG'),
    'rules_for': lambda: mr.rules_for('foo','XSHG'),
    'markets_recorded': lambda: mr.markets_recorded('foo'),
    'gaps_for': lambda: mr.gaps_for('XSHG','foo','tick_size','2023-01-01','2024-01-01'),
    'coverage': lambda: mr.coverage('XSHG','foo',['tick_size'],'2023-01-01','2024-01-01'),
    'tracked_through': lambda: mr.tracked_through('XSHG','foo'),
    'tracking_state': lambda: mr.tracking_state('XSHG','foo','2023-04-10'),
    'parse_contract': lambda: mr.parse_contract('au2606','2026-01-01','foo'),
    'contract_matches': lambda: mr.contract_matches({'any':[{'code':{'in':['au2606']}}]},'au2606','2026-01-01','foo'),
    'resolve': lambda: contract.resolve('tick_size','2023-04-10','foo','XSHG'),
    'rules_payload': lambda: cli.rules_payload('foo'),
}


@pytest.mark.parametrize('name', UNKNOWN)
def test_unknown_scope_refused_consistently(name):
    if name == 'resolve':
        result = UNKNOWN[name]()
        assert result['status'] == 'OUT_OF_COVERAGE' and result['result'] is None
    else:
        with pytest.raises(ValueError, match="unknown scope 'foo'"):
            UNKNOWN[name]()
    if name != 'rules_payload': assert name in BASE['unknown_scope']


def test_legacy_context_helpers():
    assert [equity.parse_context_value('st','true'), equity.context_kind('foo')] == BASE['legacy_context']
    assert equity.parse_context_value('foo', 'true') == 'true'
    with pytest.raises(ValueError, match='unknown context key'):
        contract.resolve('tick_size', '2024-01-01', context={'foo': True})


@pytest.mark.parametrize('name', ['f1_fund_derived.csv', 'f1_bshare_derived.csv'])
@pytest.mark.parametrize('price,scope,market', [('10','etf','XSHG'), ('20','etf','XSHG'),
                                            ('10','b_share','XSHE'), ('10','etf','')])
def test_refused_inferred_row_matches_named_group(name, price, scope, market):
    row = read.read_csv_table(FIXTURES / 'repro' / name)[0]
    neighbor = dict(row, scope=scope, price=price, market=market, prev_close='10')
    for key in ('board','st','list_date'): neighbor.pop(key, None)
    inferred = check.check_rows([row, neighbor])
    named = check.check_rows([dict(row, scope='main_board'), neighbor])
    assert [f for f in inferred['findings'] if f['row'] != 1] == [f for f in named['findings'] if f['row'] != 1]
    neighbors = [f for f in inferred['findings'] if f['row'] != 1]
    if any(f['check'] == 'MARKET_REQUIRED' for f in neighbors):
        assert market == '' and inferred['stamp'] is None
    else:
        from copy import deepcopy
        expected = deepcopy(BASE['named_group_neighbors']['|'.join((name,price,scope,market))])
        opening = 'need date, code, side (buy|sell), and finite numeric price and prev_close: '
        for finding in expected:
            if finding['check'] == 'ROW_INVALID' and finding['detail'].startswith(opening + 'market '):
                finding['detail'] = finding['detail'][len(opening):]
        assert neighbors == expected
    assert inferred['stamp'] is None and named['stamp'] is None
    if name == 'f1_bshare_derived.csv':
        assert [f['check'] for f in inferred['findings'] if f['row'] == 1] == BASE['bshare_named_findings'] == ['ROW_INVALID']


def test_dangling_source_refused_by_record_loader(modified_data):
    file = modified_data / 'markets.yaml'
    doc = yaml.safe_load(file.read_text())
    doc['markets']['XSHG']['record'] = 'does.not.exist'
    file.write_text(yaml.safe_dump(doc))
    with pytest.raises(ValueError, match=r'markets.yaml.*XSHG.record.*does.not.exist'):
        mr.records()


@pytest.fixture(scope='module')
def registry_payload():
    return registry._from_yaml(str(ROOT / 'data'))


@pytest.mark.parametrize('path,value,match', [
    (['scopes','cn','star','markets'], ['FAKE'], 'markets.*MIC'),
    (['scopes','cn','star','requires'], ['unknown'], 'requires.*unknown'),
    (['scopes','cn','star','asserts'], {'unknown': True}, 'asserts.*unknown'),
    (['scopes','cn','star','lookup','tick_size'], 'unknown', 'lookup.*target'),
    (['scopes','cn','star','lookup'], {'default': 'self', 'not_a_rule': 'self'}, 'lookup.*rule'),
    (['scopes','cn','star','price_lookup','not_a_rule'], {'order':['self'], 'by_market':{}}, 'unknown rule'),
    (['scopes','cn','star','price_lookup','limit_price_rounding','by_market'], {'FAKE':['self']}, 'by_market.*FAKE'),
    (['contexts','cn','board'], {'type':'enum'}, 'values.*domain'),
    (['contexts','cn','board'], {'type':'bool','values':['x']}, 'values.*enums'),
    (['contexts','cn','board'], {'type':'bool','min':1}, 'bounds.*int'),
    (['contexts','cn','listing_day_index'], {'type':'int','min':2,'max':1}, 'reversed'),
    (['allocation',0,'exchange'], 'FAKE', 'allocation.*exchange'),
    (['allocation',0,'board'], 'FAKE', 'allocation.*board'),
    (['allocation',0,'from'], '9999-01-01', None),
    (['selection','unknown_registry'], 'FAKE', 'selection.*unknown_registry'),
    (['selection','default_scope'], 'FAKE', 'selection.*default_scope'),
    (['selection','statutory_fee_market'], 'FAKE', 'selection.*statutory_fee_market'),
    (['scopes','cn','star','asserts'], {'st_status': 'true'}, 'context type/domain'),
    (['scopes','cn','star','asserts'], {'board': {'when': {'FAKE': True}, 'eq':'star'}}, 'unknown names'),
    (['scopes','cn','star','selected_by'], {'st_status': 1}, 'context type/domain'),
    (['rules','tick_size','context'], ['unknown'], 'unknown context'),
])
def test_registry_semantic_domains(registry_payload, path, value, match):
    data = copy.deepcopy(registry_payload)
    parent = data
    for key in path[:-1]: parent = parent[key]
    parent[path[-1]] = value
    if match is None:
        parent['to'] = '2000-01-01'
        match = 'reversed allocation'
    with pytest.raises(ValueError, match=match): registry._validate(data)


@pytest.mark.parametrize('value', ['20240101', '2024-1-01', '2024-02-31', '２０２４-01-01'])
def test_registry_dates_use_complete_iso_spelling(value):
    with pytest.raises(ValueError, match='invalid ISO date'):
        registry._validate_node(value, registry._DATE, 'scopes.yaml.asserts.from')
