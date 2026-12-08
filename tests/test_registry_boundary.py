"""Auxiliary AST literal blacklist, not a proof that all knowledge is centralized.

Each exception identifies a symbol and exact literal, not a module-wide exemption.
API defaults and existing record-value schema validators are deliberately stable.
"""
import ast
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]

# Explicit, commented allow-list: none of these entries is a lookup dispatch table.
ALLOW = {
    ('adapt.py', 'FILL_FORMATS', '1'): 'Unchanged adapter side spelling, not a security prefix.',
    ('adapt.py', '_TRUE', '1'): 'Unchanged adapter boolean spelling, not a security prefix.',
    ('equity.py', 'equity_scopes', 'stock'): 'Security class value, not a scope name.',
    ('equity.py', 'board_for_code', 'stock'): 'Security class value, negative evidence only.',
    ('check.py', 'B_SHARE_MARKETS', 'b_share'): 'Security class filter for a data-backed compatibility view.',
    ('check.py', 'scope_conflict', 'b_share'): 'Security class comparison, not scope dispatch.',
    ('check.py', 'canonical_row', 'stock'): 'Preserved absent-scope policy and stamp canonicalization.',
    ('__init__.py', '_SHORT_SALE_US_MARKETS', 'XNYS'): 'Existing record-value schema 1.1 validator, not lookup selection.',
    ('__init__.py', '_SHORT_SALE_US_MARKETS', 'XNAS'): 'Existing record-value schema 1.1 validator.',
    ('__init__.py', '_SHORT_SALE_US_MARKETS', 'XNYS+XNAS'): 'Existing record-value schema 1.1 validator.',
    ('__init__.py', '_ORDER_LIMIT_MARKETS', 'XHKG'): 'Existing record-value schema 1.1 validator.',
    ('__init__.py', '_check_short_sale_price_test', 'XNYS+XNAS'): 'Existing validator signature default.',
    ('__init__.py', '_check_short_sale_price_test', 'XHKG'): 'Existing per-market record-value grammar.',
    ('__init__.py', '_check_order_spread_limit', 'XHKG'): 'Existing validator signature default.',
    ('__init__.py', '_check_order_price_multiple_limit', 'XHKG'): 'Existing validator signature default.',
    ('__init__.py', 'record_at', 'stock'): 'Stable public signature default.',
    ('__init__.py', '_record_at_impl', 'stock'): 'Stable internal signature default.',
    ('__init__.py', 'rule_at', 'stock'): 'Stable public signature default.',
    ('__init__.py', '_rule_at_impl', 'stock'): 'Stable internal signature default.',
    ('__init__.py', 'rules_for', 'stock'): 'Stable public signature default.',
    ('__init__.py', '_rules_for_impl', 'stock'): 'Stable internal signature default.',
    ('__init__.py', '_miss_hint', 'stock'): 'Historical suggestion ordering only; never selects a record.',
    ('cli.py', '_rules_payload_impl', 'stock'): 'Historical see-also suggestion only.',
    ('contract.py', 'resolve', 'stock'): 'Stable public signature default.',
    ('contract.py', '_resolve_impl', 'stock'): 'Stable internal signature default.',
    ('contract.py', '_capabilities_impl', 'stock'): 'Describes the preserved default in the capability envelope.',
    ('mcp_server.py', 'resolve', 'stock'): 'Stable MCP signature default.',
    ('mcp_server.py', 'build_server', 'stock'): 'Stable MCP tool schema default.',
    ('equity.py', '_TRUE', '1'): 'Legacy adapter boolean spelling, not a security prefix.',
    ('contract.py', 'CONTRACT_VERSION', '1'): 'Unchanged decision-contract version, not a security prefix.',
    ('equity.py', '_registry', 'cn'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('equity.py', 'scopes', 'cn'): 'Stable API/CLI default or documented registry vocabulary, not a scope lookup.',
    ('equity.py', 'checkable_scopes', 'cn'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('equity.py', 'equity_scopes', 'cn'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('equity.py', 'context_keys', 'cn'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('equity.py', 'all_context_keys', 'cn'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('equity.py', 'pick_scope', 'cn'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('equity.py', 'SECURITIES_EXCHANGES', 'cn'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('check.py', 'scope_conflict', 'cn'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('check.py', '_check_rows_impl', 'hk'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('check.py', '_check_rows_impl', 'us'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('check.py', '_check_one', 'cn'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('__init__.py', 'scopes', 'cn'): 'Stable API/CLI default or documented registry vocabulary, not a scope lookup.',
    ('__init__.py', '_scopes_impl', 'cn'): 'Stable API/CLI default or documented registry vocabulary, not a scope lookup.',
    ('__init__.py', '_scopes', 'cn'): 'Stable API/CLI default or documented registry vocabulary, not a scope lookup.',
    ('__init__.py', 'known_gaps', 'cn'): 'Stable API/CLI default or documented registry vocabulary, not a scope lookup.',
    ('__init__.py', 'TRACKING_PREFIXES', 'cn'): 'Existing tracking-file inventory; tracking semantics are unchanged in P2.',
    ('__init__.py', 'TRACKING_PREFIXES', 'hk'): 'Existing tracking-file inventory; tracking semantics are unchanged in P2.',
    ('__init__.py', 'TRACKING_PREFIXES', 'us'): 'Existing tracking-file inventory; tracking semantics are unchanged in P2.',
    ('__init__.py', '_securities_scope', 'securities'): 'Closed kind discriminator from the registry grammar, not a market mapping.',
    ('cli.py', '_rules_payload_impl', 'cn'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('cli.py', '_rules_payload_impl', 'hk'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('cli.py', '_rules_payload_impl', 'us'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('cli.py', 'main', 'cn'): 'Stable API/CLI default or documented registry vocabulary, not a scope lookup.',
    ('adapt.py', 'OUT_FIELDS', 'cn'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('contract.py', 'capabilities', 'cn'): 'Stable API/CLI default or documented registry vocabulary, not a scope lookup.',
    ('contract.py', '_capabilities_impl', 'cn'): 'Stable API/CLI default or documented registry vocabulary, not a scope lookup.',
    ('contract.py', 'main', 'cn'): 'Stable API/CLI default or documented registry vocabulary, not a scope lookup.',
    ('mcp_server.py', 'MARKET_PREFIXES', 'cn'): 'Existing MCP public prefix vocabulary; registry lookups validate membership.',
    ('mcp_server.py', 'MARKET_PREFIXES', 'hk'): 'Existing MCP public prefix vocabulary; registry lookups validate membership.',
    ('mcp_server.py', 'MARKET_PREFIXES', 'us'): 'Existing MCP public prefix vocabulary; registry lookups validate membership.',
    ('mcp_server.py', 'list_scopes', 'cn'): 'Stable API/CLI default or documented registry vocabulary, not a scope lookup.',
    ('mcp_server.py', 'build_server', 'cn'): 'Stable API/CLI default or documented registry vocabulary, not a scope lookup.',
    ('read.py', '_context_specs', 'cn'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('read.py', '_read_record', 'cn'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('read.py', '_read_record', 'hk'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
    ('read.py', '_read_record', 'us'): 'Legacy entry-point registry selection; retains the existing mainland-only checker/adapter boundary.',
}


def test_knowledge_literals_are_registry_owned():
    scopes = set()
    for path in (ROOT / 'data').glob('*/scopes.yaml'):
        scopes.update(yaml.safe_load(path.read_text())['scopes'])
    markets = set(yaml.safe_load((ROOT / 'data/markets.yaml').read_text())['markets'])
    prefixes = {r['prefix'] for r in yaml.safe_load((ROOT / 'data/cn/code_allocation.yaml').read_text())['allocation']}
    market_doc = yaml.safe_load((ROOT / 'data/markets.yaml').read_text())
    names_and_kinds = {v[field] for v in market_doc['markets'].values() for field in ('registry', 'kind')}
    seen, bad = set(), []
    for path in (ROOT / 'src/marina_rules_core').glob('*.py'):
        if path.name == 'registry.py':
            continue
        for node in ast.parse(path.read_text()).body:
            symbol = (node.name if isinstance(node, (ast.FunctionDef, ast.ClassDef)) else
                      ','.join(t.id for t in node.targets if isinstance(t, ast.Name)) if isinstance(node, ast.Assign) else '<module>')
            for literal in ast.walk(node):
                if not isinstance(literal, ast.Constant) or not isinstance(literal.value, str):
                    continue
                value = literal.value
                if value in scopes or value in prefixes or value in names_and_kinds or set(value.split('+')) <= markets:
                    key = (path.name, symbol, value)
                    seen.add(key)
                    if key not in ALLOW:
                        bad.append((key, literal.lineno))
    assert not bad, bad
    assert seen == set(ALLOW), 'Remove stale literal exceptions.'
