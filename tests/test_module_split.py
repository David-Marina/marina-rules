"""Regression proof for the package split: binding, identity, and cache ownership."""
import ast
import importlib
import inspect
from pathlib import Path
import pickle
import subprocess
import symtable
import sys
import types

import pytest
import marina_rules as mr
import marina_rules_core as core

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'src/marina_rules_core'
# Snapshot before the split, including imported and private package attributes.
FORMER_GLOBALS = frozenset(['Any', 'BeyondTracking', 'ContractRequired', 'DATA_DIR', 'DATA_SCHEMAS', 'DATA_VERSION', 'DataNotInstalled', 'IncompatibleData', 'Iterable', 'MIN_DATA_VERSION', 'MarketRequired', 'NotYetPublished', 'OLDER_DATA_CORE', 'PublicationUnknown', 'Record', 'RuleConflict', 'TRACKING_FILE', 'TRACKING_PREFIXES', 'VERSION', '_BAND_TABLE_RULES', '_BOOL_RULES', '_CN_FEE_RULES', '_CN_MEMBER_SCOPE', '_CODE_RE', '_FAMILY_RULES', '_FRACTION_RULES', '_GROUP_RE', '_HHMM_RE', '_ISO_RE', '_LEVELS', '_LULD_RULES', '_LULD_SEGMENT_KEYS', '_MIN_CODE_PATTERN', '_ORDER_LIMIT_MARKETS', '_ORDER_MULTIPLE_REFERENCES', '_ORDER_MULTIPLE_RULES', '_ORDER_SPREAD_REFERENCES', '_ORDER_SPREAD_RULES', '_PAUSE_RULES', '_PAUSE_SEGMENT_KEYS', '_PDT_RULES', '_PER_LOT_FEE_RULES', '_PER_LOT_FEE_UNITS', '_PRE_SPLIT', '_RECORD_SCHEMAS', '_ROUNDING', '_SCHEMA_SELECTORS', '_SEL_OPS', '_SHA_RE', '_SHORT_SALE_ENUMS', '_SHORT_SALE_HK_ENUMS', '_SHORT_SALE_RULES', '_SHORT_SALE_US_MARKETS', '_TRACKING_KEYS', '_VERSION_PATTERN', '_VERSION_RE', '__all__', '__builtins__', '__cached__', '__doc__', '__file__', '__loader__', '__name__', '__package__', '__path__', '__spec__', '__version__', '_canonical', '_check_as_of', '_check_band_table', '_check_bool', '_check_code_version', '_check_contracts', '_check_data', '_check_date', '_check_fraction', '_check_luld_band', '_check_order_limit_market', '_check_order_price_multiple_limit', '_check_order_spread_limit', '_check_pattern_day_trader', '_check_per_lot_fee', '_check_price_brackets', '_check_short_sale_price_test', '_check_single_stock_pause', '_check_tracking_overlaps', '_check_window', '_citation_impl', '_clause_holds', '_clear_records', '_clear_release_date_cache', '_clear_scopes', '_compiled', '_compiled_for', '_conflicting', '_contract_matches_impl', '_coverage_impl', '_coverage_one_impl', '_decimal', '_digest_dir', '_expand_scopes', '_family_scope', '_gaps_for', '_gaps_for_impl', '_gaps_from_yaml', '_is_digest_path', '_is_number', '_is_pos_int', '_iso_dates', '_iter_files', '_limit_price_decimal', '_limit_price_impl', '_limit_price_one', '_load_tracking', '_locate_data', '_lookup_scope_impl', '_market_codes', '_market_matches', '_market_prefix_for_impl', '_market_set', '_markets_intersect', '_markets_recorded_impl', '_min_tick_band_impl', '_min_tick_value', '_miss_hint', '_month_iter', '_norm_date', '_older_data_hint', '_parse_code_version', '_parse_contract_impl', '_re', '_read_data_meta', '_record_at_impl', '_record_one_impl', '_records_cache_clear', '_records_from_yaml', '_reject_overlaps', '_release_date', '_release_date_for', '_require_published', '_require_tracked', '_round_half_up_impl', '_round_limits', '_rounding_mode', '_rounding_record', '_rounding_tick', '_rule_at_impl', '_rules_for_impl', '_rules_recorded', '_schema_error', '_scope_product', '_scopes', '_scopes_from_yaml', '_scopes_impl', '_scopes_recording', '_selector_overlap', '_statutory_fee_components_impl', '_statutory_fee_components_one', '_statutory_fee_floor_impl', '_strict_date', '_tick_family_impl', '_tick_intervals', '_tick_size_impl', '_tracked_one', '_tracked_scopes_impl', '_tracked_through_impl', '_tracking_entries', '_tracking_from_yaml', '_tracking_state_impl', '_transfer_fee_record', '_untracked_answer', '_version_integer', '_version_key', 'annotations', 'argument_text', 'citation', 'contract_matches', 'coverage', 'dataclass', 'dataset_digest', 'gaps_for', 'hashlib', 'known_gaps', 'limit_price', 'lookup_scope', 'lru_cache', 'market_prefix_for', 'markets', 'markets_recorded', 'math', 'min_tick_band', 'os', 'parse_contract', 'publication_state', 'read', 'read_argument', 'read_argument_date', 'read_rounding_decimals', 'record_at', 'records', 'registry', 'require', 'round_half_up', 'rule_at', 'rules_for', 'scopes', 'similar_names', 'skill_text', 'statutory_fee_components', 'statutory_fee_floor', 'tick_family', 'tick_size', 'tracked_scopes', 'tracked_through', 'tracking_registry', 'tracking_state', 'yaml'])
EXISTING_MODULES = frozenset({
    '__init__', '__main__', '_precompiled', 'adapt', 'check', 'cli', 'contract',
    'diff', 'equity', 'markets', 'mcp_server', 'read', 'registry', 'sourcehash',
})
# No runtime global binding is exempt. Loader leaves have no former-global
# dependencies. Their builtins and function-local imports were never package
# bindings. Deferred annotations are not executed; decorators run once at import,
# as before (and use _mr as well). symtable distinguishes both from runtime loads.
DIRECT_BINDING_EXCEPTIONS = {
    ('_lookup.py', '<import>', 'from . import Record, Iterable'):
        'Deferred annotations only: preserve typing.get_type_hints; runtime loads remain forbidden.',
    ('_tracking.py', '<import>', 'from . import Record'):
        'Deferred annotations only: preserve typing.get_type_hints; runtime loads remain forbidden.',
}


def new_modules():
    return sorted(p for p in CORE.glob('*.py') if p.stem not in EXISTING_MODULES)


class WithoutLocalAnnotations(ast.NodeTransformer):
    """The annotation of a local variable is never evaluated, but symtable counts its names as loads on Python 3.9."""
    def visit_AnnAssign(self, node):
        node.annotation = ast.Constant(None)
        return self.generic_visit(node)


def direct_bindings(source, filename):
    tree = ast.parse(source, filename=filename)
    runtime = ast.unparse(WithoutLocalAnnotations().visit(ast.parse(source)))
    symbols = symtable.symtable(runtime, filename, 'exec')
    found = set()
    # Module-level aliases can hide a stale binding behind a new spelling.
    for node in tree.body:
        if isinstance(node, ast.Import):
            if [(a.name, a.asname) for a in node.names] != [('marina_rules_core', '_mr')]:
                found.add((filename, '<import>', ast.unparse(node)))
        elif isinstance(node, ast.ImportFrom):
            if node.module != '__future__':
                found.add((filename, '<import>', ast.unparse(node)))
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            found.add((filename, '<alias>', ast.unparse(node)))
    def walk(table, owner):
        for symbol in table.get_symbols():
            if symbol.is_global() and symbol.is_referenced() and symbol.get_name() in FORMER_GLOBALS:
                found.add((filename, owner, symbol.get_name()))
        for child in table.get_children():
            walk(child, owner)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            for default in node.args.defaults + [d for d in node.args.kw_defaults if d is not None]:
                for value in ast.walk(default):
                    if ((isinstance(value, ast.Name) and value.id in FORMER_GLOBALS) or
                            (isinstance(value, ast.Attribute) and isinstance(value.value, ast.Name)
                             and value.value.id == '_mr')):
                        found.add((filename, getattr(node, 'name', '<lambda>'), '<captured default>'))
    for child in symbols.get_children():
        walk(child, child.get_name())
    return found


def test_no_stale_package_global_bindings():
    found = set().union(*(direct_bindings(p.read_text(), p.name) for p in new_modules()))
    assert found == set(DIRECT_BINDING_EXCEPTIONS), sorted(found)


def test_binding_guard_rejects_direct_import_and_nested_load():
    source = (CORE / '_tracking.py').read_text()
    mutant = source.replace('import marina_rules_core as _mr',
                            'import marina_rules_core as _mr\nfrom . import _tracking_entries')
    mutant = mutant.replace('_mr._tracking_entries()', '_tracking_entries()')
    assert direct_bindings(source, '_tracking.py') == {key for key in DIRECT_BINDING_EXCEPTIONS if key[0] == '_tracking.py'}
    assert ('_tracking.py', 'tracking_registry', '_tracking_entries') in direct_bindings(mutant, '_tracking.py')
    # the assigned value of an annotated local is a load like any other
    annotated = source + '\ndef example():\n    x: int = records()\n    return x\n'
    assert ('_tracking.py', 'example', 'records') in direct_bindings(annotated, '_tracking.py')
    hidden = source + '\nalias = _mr.records\ndef example():\n    return alias()\n'
    assert direct_bindings(hidden, '_tracking.py')


@pytest.mark.parametrize('package', [core, mr])
def test_patch_tracking_and_records(package, monkeypatch):
    entries = ({'markets': ('XSHG',), 'scopes': frozenset({'stock'}),
                'tracked_through': '2020-01-02'},)
    monkeypatch.setattr(package, '_tracking_entries', lambda: entries)
    monkeypatch.setattr(package, 'records', lambda: ())
    assert core._tracked_one('XSHG', None) == '2020-01-02'
    monkeypatch.setattr(package, '_tracking_entries', lambda: ())
    assert core._tracked_one('XSHG', 'stock') is None


@pytest.mark.parametrize('package', [core, mr])
def test_patch_gaps_and_provenance(package, monkeypatch):
    gap = {'scope': 'stock', 'rule': 'test', 'interval': {'from': None, 'to': None}}
    monkeypatch.setattr(package, 'known_gaps', lambda prefix: (gap,))
    assert core._gaps_for(None, 'stock', 'test', '2020-01-01', '2020-02-01', 'cn') == [gap]
    monkeypatch.setattr(package, 'dataset_digest', lambda: 'z' * 64)
    monkeypatch.setattr(package, '__version__', 'test-version')
    assert core.citation().endswith('sha256:' + 'z' * 16 + ' code: marina-rules-core@test-version')


@pytest.mark.parametrize('package', [core, mr])
def test_patch_release_metadata_and_data_dir(package, monkeypatch):
    calls = []
    monkeypatch.setattr(package, 'DATA_DIR', 'patched-data')
    monkeypatch.setattr(package, '_read_data_meta', lambda d, n: calls.append((d, n)) or '2020.01.02')
    core._release_date_for.cache_clear()
    try:
        assert core._release_date() == '2020-01-02'
        assert calls == [('patched-data', 'VERSION')]
    finally:
        core._release_date_for.cache_clear()


@pytest.mark.parametrize('package', [core, mr])
def test_patch_calculation_callbacks(package, monkeypatch):
    monkeypatch.setattr(package, '_limit_price_one', lambda *a, **k: (111., 99.))
    assert core.limit_price(100, 'main_board', '2026-01-02', 'XSHG') == (111., 99.)
    row = {'rule': 'x', 'rate': .123, 'basis': 'turnover', 'amount': 123}
    monkeypatch.setattr(package, '_statutory_fee_components_one', lambda *a, **k: [row])
    assert core.statutory_fee_components(1000, 'sell', '2026-01-02', 'XSHG') == [row]
    monkeypatch.setattr(package, '_min_tick_value', lambda *a, **k: False)
    assert core.min_tick_band('main_board', '2026-01-02', 'XSHG') is False


@pytest.mark.parametrize('package', [core, mr])
def test_patch_iter_files(package, monkeypatch):
    import hashlib
    monkeypatch.setattr(package, '_iter_files', lambda *a: ())
    assert core._digest_dir(core.DATA_DIR) == hashlib.sha256().hexdigest()


def test_records_cache_clear_reaches_every_original_cache(monkeypatch):
    from marina_rules_core import contract
    clear = core.records.cache_clear
    called = []
    targets = [(core, n) for n in (
        '_release_date_for', 'dataset_digest', 'known_gaps', '_compiled_for', '_scopes',
        '_rules_recorded', '_market_codes', '_scopes_recording', '_tick_intervals', '_tracking_entries')]
    targets += [(core.read, '_context_specs'), (core.read, '_registry_prefixes'),
                (core.registry, '_load'), (contract, '_by_id')]
    for module, name in targets:
        monkeypatch.setattr(module, name, types.SimpleNamespace(cache_clear=lambda n=name: called.append(n)))
    monkeypatch.setattr(core, '_records_cache_clear', lambda: called.append('records'))
    clear()
    assert sorted(called) == sorted([n for _, n in targets] + ['records'])


def test_reexports_and_cache_instances():
    for path in new_modules():
        module = importlib.import_module('marina_rules_core.' + path.stem)
        for node in ast.parse(path.read_text()).body:
            if isinstance(node, ast.FunctionDef):
                value = getattr(module, node.name)
                assert getattr(core, node.name) is value
                assert getattr(mr, node.name) is value
                assert value.__module__ == 'marina_rules_core'
                assert value.__qualname__ == node.name
                assert pickle.loads(pickle.dumps(value)) is value
                if hasattr(value, '__wrapped__'):
                    assert value.__wrapped__.__module__ == 'marina_rules_core'
    assert FORMER_GLOBALS <= set(dir(core))
    assert FORMER_GLOBALS <= set(dir(mr))


def test_record_and_exception_identity():
    record = core.Record('id', 'XSHG', 'stock', 'x', 1, '2020-01-01', None, 'unverified', (), '', 'x.yaml')
    assert pickle.loads(pickle.dumps(record)) == record
    assert isinstance(record, mr.Record)
    for name in core.__all__:
        value = getattr(core, name)
        if isinstance(value, type) and (issubclass(value, BaseException) or value is core.Record):
            # MarketRequired has always lived in markets.py.
            expected = 'marina_rules_core.markets' if name == 'MarketRequired' else 'marina_rules_core'
            assert value.__module__ == expected
            assert getattr(mr, name) is value
            assert pickle.loads(pickle.dumps(value)) is value


def test_loader_hash_detects_one_character_in_moved_validator(monkeypatch):
    import test_precompiled as test
    original = inspect.getsource
    def changed(module):
        source = original(module)
        if module.__name__ == 'marina_rules_core._loading':
            source = source.replace('must be true or false', 'must be True or false')
        return source
    with monkeypatch.context() as patch:
        patch.setattr(test.inspect, 'getsource', changed)
        with pytest.raises(AssertionError, match='loader code changed'):
            test.test_loader_revision_pins_the_loader_source()
    test.test_loader_revision_pins_the_loader_source()


@pytest.mark.parametrize('path', sorted(p for p in CORE.glob('*.py') if p.name != '__init__.py'), ids=lambda p: p.stem)
def test_submodule_first_import(path):
    # __main__ is a CLI; run it with its read-only version command.
    code = ('import sys; sys.argv = ["marina-rules", "version"]; '
            'import importlib; importlib.import_module(' + repr('marina_rules_core.' + path.stem) + ')')
    result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


# Original public callable metadata; docstrings are represented by the digest of inspect.cleandoc(), because the
# compiler strips their indentation from Python 3.13 on. Computed from the code before the split (skill_text: 1.2.1).
PUBLIC_METADATA = {'BeyondTracking': ('(record: "\'Record\'", date: \'str\', tracked: \'str | None\', market: \'str\')',
                    'marina_rules_core',
                    'BeyondTracking',
                    '2eb2c1534e873131b12c241d51a1b9740b49f19481d360cc8de65aa6677ed9f7'),
 'ContractRequired': ("(msg: 'str', records: 'tuple' = ())",
                      'marina_rules_core',
                      'ContractRequired',
                      'f88f507d160ccab0463cbf7b4e9d5c0738808161e94290e94700a86a940e7bc7'),
 'DataNotInstalled': (None,
                      'marina_rules_core',
                      'DataNotInstalled',
                      '503266fa3c84a110336d249c0537aa8423abcb48b355ec606f35266cb29f7e83'),
 'IncompatibleData': (None,
                      'marina_rules_core',
                      'IncompatibleData',
                      '5df6abd5bc591df33e53d5938e4b1397a1f01b28fb545dc9d30ba825ab92a96c'),
 'MarketRequired': ('(values, records=())',
                    'marina_rules_core.markets',
                    'MarketRequired',
                    'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'),
 'NotYetPublished': ('(record: "\'Record\'", as_of: \'str\')',
                     'marina_rules_core',
                     'NotYetPublished',
                     '1e931fd2e0dbc563ebf4580814df5cd4b1cc86c513ef78d334dffaf31fe89221'),
 'PublicationUnknown': ('(record: "\'Record\'", as_of: \'str\')',
                        'marina_rules_core',
                        'PublicationUnknown',
                        '806d229e60072073fa357938ff2a61eeafa744566420c7529869056de7f45db4'),
 'Record': ("(id: 'str', market: 'str', scope: 'str', rule: 'str', value: 'Any', effective_from: 'str', "
            "effective_to: 'str | None', verification: 'str', sources: 'tuple', notes: 'str', file: 'str', "
            "published_at: 'str | None' = None, recorded_at: 'str | None' = None, unit: 'str | None' = None, "
            "contracts: 'Any' = None, record_ids: 'tuple' = ()) -> None",
            'marina_rules_core',
            'Record',
            '479cf5b9533060ddcc419b0db1d86f9a0d77e2b490dc6788b57169c7d228c9b4'),
 'RuleConflict': (None,
                  'marina_rules_core',
                  'RuleConflict',
                  '18782aed4764d73624abfcd8b15bb47bf81875037c2b523189aee82d742d7a3b'),
 'citation': ("(short: 'bool' = True) -> 'str'",
              'marina_rules_core',
              'citation',
              '5f7626b89c1bbf4ee68b72bfd89f2b453df441cd1e492acfeb0cfc03a9d989c3'),
 'contract_matches': ("(selector: 'dict', contract: 'str', date: 'str', scope: 'str | None' = None) -> "
                      "'bool'",
                      'marina_rules_core',
                      'contract_matches',
                      '18be5d9d536cd2f55adc2e962a4d533295553a497512d0883537dda1b4114f43'),
 'coverage': ("(market: 'str | None', scope: 'str', rules: 'Iterable[str]', start: 'str', end: 'str', "
              "strict: 'bool' = False, market_prefix: 'str | None' = None, *, as_of: 'str | None' = None, "
              "contract: 'str | None' = None, require_tracked: 'bool' = False) -> 'dict'",
              'marina_rules_core',
              'coverage',
              'fdba3e2c2dca57fbaf0169901a9e584cf3271aa7637601a1d99163bf4ec45464'),
 'dataset_digest': ("() -> 'str'",
                    'marina_rules_core',
                    'dataset_digest',
                    'fc7ee509196d0bad4df3f361bfdd25a7c835dbe0f18f1387ca9b52bc68c2284c'),
 'gaps_for': ("(market: 'str | None', scope: 'str', rule: 'str', start: 'str', end: 'str', market_prefix: "
              "'str | None' = None, *, contract: 'str | None' = None) -> 'list'",
              'marina_rules_core',
              'gaps_for',
              '299dc2c664204c3daa54c09d9b15b5c027e4131600a23f3211afdadcd48770c8'),
 'known_gaps': ("(market_prefix: 'str' = 'cn') -> 'tuple'",
                'marina_rules_core',
                'known_gaps',
                'edf4e74739e61b239c2053b6a74d0739e5a63a8e8834e8358a43c60719186fb9'),
 'limit_price': ("(prev_close: 'float', scope: 'str', date: 'str', market: 'str | None' = None, decimals: "
                 "'int | None' = None, strict: 'bool' = False, *, as_of: 'str | None' = None) -> "
                 "'tuple[float, float] | None'",
                 'marina_rules_core',
                 'limit_price',
                 'b9e11091dd4edbedbcfd03f11032184801b08e3bd1f5d1149a7fee91d152ff59'),
 'lookup_scope': ("(rule: 'str', scope: 'str', market: 'str | None' = None, *, date: 'str | None' = None) -> "
                  "'str'",
                  'marina_rules_core',
                  'lookup_scope',
                  '29d193df205c95a4b62dc257c6b7ffeb1a0ce7f7ee0751b6e4a9e1a7d24f5a42'),
 'market_prefix_for': ("(market: 'str | None') -> 'str'",
                       'marina_rules_core',
                       'market_prefix_for',
                       '40e61ff82ca6e9663c3cd956911752d3c0c0a9bf302ced56c6cbac4770a96ca4'),
 'markets_recorded': ("(scope: 'str') -> 'list'",
                      'marina_rules_core',
                      'markets_recorded',
                      '287e5efa692e6eb02db96ac6170933e0aa49a68bef158dd2c32707fcb79a679e'),
 'min_tick_band': ("(scope: 'str', date: 'str', market: 'str | None' = None, *, as_of: 'str | None' = None) "
                   "-> 'bool'",
                   'marina_rules_core',
                   'min_tick_band',
                   'a644b332975faa9c53fc5d18340eb3ced4f255f4b71fd869711ef8dafb57f53b'),
 'parse_contract': ("(code: 'str', trade_date: 'str', scope: 'str | None' = None) -> 'tuple'",
                    'marina_rules_core',
                    'parse_contract',
                    'cb8285316403956d2dfd6422590588901985a98cd1ebdd20f640cf7ced397d93'),
 'record_at': ("(rule: 'str', date: 'str', scope: 'str' = 'stock', market: 'str | None' = None, strict: "
               "'bool' = False, *, as_of: 'str | None' = None, contract: 'str | None' = None, "
               "require_tracked: 'bool' = False) -> 'Record'",
               'marina_rules_core',
               'record_at',
               '181af73910d785d4c56cee5b408a9d7042a199a2020d7734630c592943292277'),
 'records': ("() -> 'tuple[Record, ...]'",
             'marina_rules_core',
             'records',
             'e82485d6134d841d9d6ad1f11c4a5ff896c47d1e4b95fbf796d0659d65b6ee6e'),
 'round_half_up': ("(x: 'float', decimals: 'int' = 2) -> 'float'",
                   'marina_rules_core',
                   'round_half_up',
                   'e51e66e1574f5bbec9616a25d98482f72133c9589483275aa2c8e55b223d18ad'),
 'rule_at': ("(rule: 'str', date: 'str', scope: 'str' = 'stock', market: 'str | None' = None, strict: 'bool' "
             "= False, *, as_of: 'str | None' = None, contract: 'str | None' = None, require_tracked: 'bool' "
             '= False)',
             'marina_rules_core',
             'rule_at',
             '060480264604db8def34a2619831ad8e5f48b53ed55e2a34d868c1f657edc493'),
 'rules_for': ("(scope: 'str' = 'stock', market: 'str | None' = None) -> 'dict'",
               'marina_rules_core',
               'rules_for',
               '55acfe0c0b3bd5690275a3db2889937277e9bd56e3441ed992b54bdddcd161a5'),
 'scopes': ("(market_prefix: 'str' = 'cn') -> 'dict'",
            'marina_rules_core',
            'scopes',
            '79565d4b587021e52047cf8073e975f618e69233a808ff038bb60e9dd6e1f325'),
 'skill_text': ("(topic: 'str | None' = None) -> 'str'",
                'marina_rules_core',
                'skill_text',
                '2d430dcfe9ba293207e524c624d531002f9e96cdec03e4fdd4ccafe89a8113e3'),
 'statutory_fee_components': ("(turnover: 'float', side: 'str', date: 'str', market: 'str | None' = None, "
                              "strict: 'bool' = False) -> 'list'",
                              'marina_rules_core',
                              'statutory_fee_components',
                              '9911ec50308a8ef5a01fd4067b61667e164db561a1cacf2e832dcdd7c095e958'),
 'statutory_fee_floor': ("(turnover: 'float', side: 'str', date: 'str', market: 'str | None' = None, strict: "
                         "'bool' = False) -> 'float'",
                         'marina_rules_core',
                         'statutory_fee_floor',
                         '07d2e0f99068c7fb22d32891878c65c078f44214c060845777486592c67c0ece'),
 'tick_family': ("(scope: 'str', market: 'str | None' = None, *, date: 'str | None' = None) -> 'str'",
                 'marina_rules_core',
                 'tick_family',
                 'e4652a2f4f29d3e4ef5d57c6f4ffe1d7132970694841ed0452af2ec20cb2607f'),
 'tick_size': ("(scope: 'str', date: 'str', market: 'str | None' = None, strict: 'bool' = False, *, as_of: "
               "'str | None' = None) -> 'float'",
               'marina_rules_core',
               'tick_size',
               'a98865e934e520aba6a1b469dabe37ae3084135b0ec0913488f5610c35641cae'),
 'tracked_scopes': ("(market: 'str') -> 'dict[str, str]'",
                    'marina_rules_core',
                    'tracked_scopes',
                    '606902bf8e0c3d516603253a2f0c9eb9b099399c208b176ec81bc6448fc60401'),
 'tracked_through': ("(market: 'str | None', scope: 'str | None' = None) -> 'str | None'",
                     'marina_rules_core',
                     'tracked_through',
                     '1660d80180d549f882833b691e50ab87634eca3e2c2a09cb9d672606147057b7'),
 'tracking_registry': ("(market_prefix: 'str | None' = None) -> 'list'",
                       'marina_rules_core',
                       'tracking_registry',
                       'f43bb5169dbe67be06990f0906f6cd1cdbfdd5a388adf6d8426cb6fb1439e60a'),
 'tracking_state': ("(market: 'str | None', scope: 'str | None', date: 'str') -> 'dict'",
                    'marina_rules_core',
                    'tracking_state',
                    'f47a3c2effa65aa5f7db27e93d064ae8fde52ac90dd307f016a00eb5669c0682')}


def test_public_metadata_matches_before_split():
    import hashlib
    import typing
    for name, (signature, module, qualname, doc_digest) in PUBLIC_METADATA.items():
        value = getattr(core, name)
        if signature is not None:
            assert str(inspect.signature(value)) == signature, name
        assert value.__module__ == module, name
        assert value.__qualname__ == qualname, name
        assert hashlib.sha256(inspect.cleandoc(value.__doc__ or '').encode()).hexdigest() == doc_digest, name
        if inspect.isfunction(value) and sys.version_info >= (3, 10):
            # The original deferred union annotations require 3.10 to evaluate.
            typing.get_type_hints(value)
