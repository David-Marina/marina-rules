"""Auxiliary AST blacklist for cell/argument parsing, not a proof of complete isolation."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_checker_has_no_external_text_parsers():
    tree = ast.parse((ROOT / 'src/marina_rules_core/check.py').read_text())
    forbidden = {'_iso', '_check_date', 'parse_context_value', 'clean_keys'}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert not {'csv', 're'} & {alias.name for alias in node.names}
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in forbidden
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr not in {'strip', 'lower', 'upper'}
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    assert not any(isinstance(node, ast.Slice) for node in ast.walk(functions['canonical_row']))
    # Numeric API conversion has an explicit admitted-Decimal type check, never float(raw_text).
    assert any(isinstance(node, ast.Raise) for node in ast.walk(functions['_f']))


def test_modified_runtime_modules_parse_as_python_39():
    for name in [p.name for p in (ROOT / 'src/marina_rules_core').glob('*.py')]:
        path = ROOT / 'src/marina_rules_core' / name
        ast.parse(path.read_text(), filename=str(path), feature_version=(3, 9))


# These are explicit exceptions to an auxiliary blacklist, not proof of a complete
# input boundary. It follows parameter names and assignment aliases within public
# functions only; it cannot infer runtime string types or interprocedural flows.
ARGUMENT_PARSER_ALLOW = {
    ('diff.py', '_main_impl'): 'Slice argv and truncate already-generated numeric display strings.', 
    ('__init__.py', '_parse_contract_impl'): 'Contract regex admission and already-read query date; contract grammar unchanged.',
    ('__init__.py', '_coverage_impl'): 'Slice generated gap lists, not external text.',
    ('markets.py', 'exchange_ranges'): 'Calendar subtraction on already-admitted half-open interval end.',
    ('markets.py', 'merge_tracking'): 'Calendar arithmetic on registry tracking dates.',
    ('__init__.py', '_coverage_one_impl'): 'Calendar arithmetic on admitted dates / tracking data; cuts is a list.',
    ('__init__.py', 'similar_names'): 'Slice a list of suggestions, not external text.',
    ('__init__.py', '_round_half_up_impl'): 'Historical arithmetic on a reader-admitted number.',
    ('equity.py', 'parse_context_value'): 'Existing query context conventions belong to the later registry stage.',
    ('equity.py', 'listing_index_from_list_date'): 'Calendar arithmetic after shared date readers.',
    ('equity.py', 'listing_index_bounds'): 'Calendar arithmetic after shared date readers.',
    ('check.py', 'row_problems'): 'Prefix of a code already read by read_records.',
    ('check.py', 'scope_conflict'): 'Prefix of an admitted code; existing board semantics unchanged.',
    ('check.py', 'fact_bases'): 'Prefix of an admitted code; existing fact provenance unchanged.',
    ('check.py', 'check_table'): 'Admitted boolean stamp encoding, date year, generated digest and list slicing.',
    ('sourcehash.py', 'is_html'): 'Source-document bytes sniffing, not a trading query argument.',
    ('cli.py', 'main'): 'Slice argv list to dispatch the subcommand; argparse reads its values.',
    ('adapt.py', 'adapt_rows'): 'Adapter-derived totals use exact Decimal arithmetic; source numbers remain unchanged.',
    ('adapt.py', 'to_iso'): 'Adapter reading conventions explicitly outside P1b.',
    ('adapt.py', 'split_options'): 'Slice a recognized option name, not a meaning-bearing value.',
    ('contract.py', 'plain_event_context'): 'Existing query context conventions belong to the later registry stage.',
}


def parameter_parsers(function):
    """Auxiliary blacklist, not a proof: track names/aliases, without type inference."""
    tainted = {arg.arg for arg in function.args.posonlyargs + function.args.args + function.args.kwonlyargs}
    def uses(node):
        return bool(tainted & {n.id for n in ast.walk(node) if isinstance(n, ast.Name)})
    while True:
        before = set(tainted)
        for node in ast.walk(function):
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None and uses(node.value):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                tainted.update(n.id for target in targets for n in ast.walk(target) if isinstance(n, ast.Name))
        if before == tainted:
            break
    found = []
    for node in ast.walk(function):
        if isinstance(node, ast.Call) and uses(node):
            name = ast.unparse(node.func)
            if name in {'float', 'int', 'Decimal'} or name.endswith(('.Decimal', 'date.fromisoformat', 'datetime.strptime')):
                found.append(node.lineno)
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice) and uses(node.value):
            found.append(node.lineno)
    return found


def test_public_parameter_parsing_stays_at_the_read_boundary():
    seen = set()
    failures = []
    for path in (ROOT / 'src/marina_rules_core').glob('*.py'):
        if path.name == 'read.py':
            continue
        tree = ast.parse(path.read_text())
        for function in tree.body:
            if not isinstance(function, ast.FunctionDef) or (function.name.startswith('_') and not function.name.endswith('_impl')):
                continue
            found = parameter_parsers(function)
            if found:
                key = (path.name, function.name)
                seen.add(key)
                if key not in ARGUMENT_PARSER_ALLOW:
                    failures.append((key, found))
    assert not failures, failures
    assert seen == set(ARGUMENT_PARSER_ALLOW), 'Remove stale exceptions instead of silently growing the allow-list.'


def test_auxiliary_blacklist_follows_parameter_aliases():
    functions = ast.parse('def example(price):\n    raw = price\n    return float(raw[:10])\n').body
    assert parameter_parsers(functions[0])
