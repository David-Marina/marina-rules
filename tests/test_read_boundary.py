"""Keep direct-cell parsing in read.py and guard the supported Python syntax."""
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
    for name in ('read.py', 'check.py', 'adapt.py', 'mcp_server.py'):
        path = ROOT / 'src/marina_rules_core' / name
        ast.parse(path.read_text(), filename=str(path), feature_version=(3, 9))
