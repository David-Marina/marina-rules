"""admission parity, internal call boundaries, startup and report compatibility."""
import ast
import inspect
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from decimal import Decimal

import pytest
import marina_rules_core as mr
from marina_rules_core import check, contract, cli, mcp_server, adapt

ROOT = Path(__file__).resolve().parents[1]
VALID = dict(rule='stamp_duty_sell', date='2024-06-14', trade_date='2024-06-14', scope='stock',
             rules=['stamp_duty_sell'], start='2024-06-14', end='2024-06-15',
             prev_close=10, turnover=100, side='sell')
MARKET_FUNCTIONS = [(mr, name) for name in mr.__all__ if inspect.isfunction(getattr(mr, name))
                    and 'market' in inspect.signature(getattr(mr, name)).parameters]
MARKET_FUNCTIONS += [(contract, 'resolve'), (cli, 'fees_payload'), (cli, 'rules_payload')]


def required(fn):
    return {name: VALID[name] for name, p in inspect.signature(fn).parameters.items()
            if p.default is inspect.Parameter.empty and name != 'market'}


@pytest.mark.parametrize('module,name', MARKET_FUNCTIONS, ids=[n for _, n in MARKET_FUNCTIONS])
@pytest.mark.parametrize('market', ['', ' ', '\t'])
def test_N1_every_python_market_rejects_blank(module, name, market):
    fn = getattr(module, name)
    with pytest.raises(ValueError, match='market'):
        fn(**dict(required(fn), market=market))


@pytest.mark.parametrize('module,name', MARKET_FUNCTIONS, ids=[n for _, n in MARKET_FUNCTIONS])
def test_N1_python_nullable_market(module, name):
    fn = getattr(module, name)
    # tracked_scopes requires an actual market; historical nullable coverage stays nullable.
    if name == 'min_tick_band':
        with pytest.raises(module.MarketRequired):
            fn(**dict(required(fn), market=None))
    elif name == 'tracked_scopes':
        with pytest.raises(ValueError, match='market'):
            fn(**dict(required(fn), market=None))
    else:
        args = dict(required(fn), market=None)
        if name == 'limit_price': args['scope'] = 'main_board'
        fn(**args)


CLI_MARKETS = [['query', 'stamp_duty_sell', '2024-06-14', 'stock'],
               ['fees', '100', 'sell', '2024-06-14'], ['rules', 'stock']]


@pytest.mark.parametrize('args', CLI_MARKETS)
@pytest.mark.parametrize('market', [None, '', ' ', '\t'])
def test_N1_all_cli_markets(args, market, capsys):
    code = cli.main(args + ([] if market is None else [market]))
    out = capsys.readouterr()
    assert code == (0 if market is None else 2)
    if market is not None:
        assert not out.out and 'market' in out.err


@pytest.mark.parametrize('market', [None, '', ' ', '\t', 'ABSENT'])
@pytest.mark.parametrize('tool', ['resolve', 'limit_price', 'statutory_fees', 'coverage', 'list_rules'])
def test_N1_all_mcp_markets(tool, market):
    fn = getattr(mcp_server, tool)
    args = required(fn)
    if tool == 'limit_price': args['scope'] = 'main_board'
    if market != 'ABSENT': args['market'] = market
    refuses = market in ('', ' ', '\t') or (tool == 'coverage' and market in (None, 'ABSENT'))
    if refuses:
        with pytest.raises(mcp_server.ToolFailure):
            mcp_server.run_tool(tool, args)
    else:
        mcp_server.run_tool(tool, args)


@pytest.mark.parametrize('key', [' board', 'board ', 'bo ard', 'bo\tard', 'bo\nard', 1])
def test_N6_context_keys_same_gate(key, capsys):
    with pytest.raises(ValueError, match='context key'):
        contract.resolve('price_limit_pct', '2024-06-14', 'main_board', context={key: 'main_board'})
    with pytest.raises(mcp_server.ToolFailure):
        mcp_server.run_tool('resolve', dict(rule='price_limit_pct', trade_date='2024-06-14',
                                          scope='main_board', context={key: 'main_board'}))
    if isinstance(key, str):
        assert cli.main(['query','price_limit_pct','2024-06-14','main_board','--context',key+'=main_board']) == 2
        assert not capsys.readouterr().out


def test_N6_unknown_well_formed_context_unchanged():
    with pytest.raises(ValueError, match='closest known names'):
        contract.resolve('stamp_duty_sell', '2024-06-14', context={'bogus': 1})


@pytest.mark.parametrize('options', [
    ['--side-values','buy=A,buy=B'], ['--map','price=a','--map','price=b'],
    ['--map','price=a,price=b'], ['--map','code=x,price=a,price=b'],
])
@pytest.mark.parametrize('entry', [adapt.main, check.main])
def test_N4_duplicate_adapter_fields_are_usage_errors(options, entry, capsys):
    assert entry([str(ROOT/'examples/fills_ok.csv')] + options) == 2
    out = capsys.readouterr()
    assert not out.out and out.err


def test_N3_whole_report_matches_base_option_types(capsys, monkeypatch):
    fixture = json.loads((ROOT/'tests/fixtures/admission_base_reports.json').read_text())
    digest = json.loads(fixture['reports']['int'])['dataset_sha256']
    monkeypatch.setattr(mr, 'dataset_digest', lambda: digest)
    monkeypatch.setattr(check, 'dataset_digest', lambda: digest)
    from stamp_oracle import expected_report
    from test_stamp_transition import release_inputs
    cases = json.loads((ROOT/'tests/fixtures/stamp_transition_base.json').read_text())
    captured = next(c for c in cases if c['name']=='fixtures/admission_base_reports.json')
    for tag, value in [('int',1),('float',1.0),('decimal',Decimal('1'))]:
        out = check.check_rows(fixture['rows'], band_tolerance_pct=value)
        case = dict(captured, report=json.loads(fixture['reports'][tag]), options={'band_tolerance_pct':1.0})
        assert out == expected_report(case, **release_inputs(case))
        assert type(out['options']['band_tolerance_pct']) is float
        assert mcp_server.check_fills(fixture['rows'], band_tolerance_pct=value) == out
    check.main([str(ROOT/'examples/fills_ok.csv'),'--band-tolerance-pct','1'])
    cli_case = next(c for c in cases if c['name']=='fixtures/stamp_examples/fills_ok.csv')
    cli_case = dict(cli_case, report=json.loads(fixture['reports']['cli_text']), options={'band_tolerance_pct':1.0})
    assert json.loads(capsys.readouterr().out) == expected_report(cli_case, **release_inputs(cli_case))


# Allow ingress calls only, with concrete transport reasons. No computational implementation is exempt.
PUBLIC_WRAPPER_CALLS = {
    ('cli.py', 'main'): 'CLI dispatch admits raw fees through fees_payload once.',
    ('contract.py', 'main'): 'CLI query ingress calls resolve with raw arguments.',
    ('mcp_server.py', 'check_fills'): 'MCP ingress forwards raw options to the checker admission wrapper without pre-reading them.',
}


def test_N2_internal_calls_bypass_public_admission():
    paths = list((ROOT/'src/marina_rules_core').glob('*.py'))
    trees = {p.stem: ast.parse(p.read_text()) for p in paths}
    wrappers = {m: {n.name for n in tree.body if isinstance(n, ast.FunctionDef) and
                   any(isinstance(c,ast.Call) and
                       ((isinstance(c.func,ast.Name) and c.func.id == '_'+n.name+'_impl') or
                        (isinstance(c.func,ast.Attribute) and isinstance(c.func.value,ast.Name) and
                         c.func.value.id == '_mr' and c.func.attr == '_'+n.name+'_impl'))
                       for c in ast.walk(n))}
                for m, tree in trees.items()}
    # Public wrappers re-exported by the package retain the package's call boundary.
    for node in trees['__init__'].body:
        if isinstance(node, ast.ImportFrom) and node.level == 1:
            wrappers['__init__'].update(alias.asname or alias.name for alias in node.names
                                        if alias.name in wrappers.get(node.module, set()))
    failures = []
    for path in paths:
        tree = trees[path.stem]
        bindings = {n:(path.stem,n) for n in wrappers[path.stem]}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                module = node.module or '__init__'
                for alias in node.names:
                    if alias.name in wrappers.get(module,set()):
                        bindings[alias.asname or alias.name] = (module,alias.name)
        for fn in (n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef)):
            if (path.name,fn.name) in PUBLIC_WRAPPER_CALLS: continue
            for node in ast.walk(fn):
                if not isinstance(node,ast.Call): continue
                f=node.func
                if isinstance(f,ast.Name) and f.id in bindings:
                    failures.append((path.name,fn.name,f.id))
                if isinstance(f,ast.Attribute) and isinstance(f.value,ast.Name) and f.value.id in {'mr', '_mr'} and f.attr in wrappers['__init__']:
                    failures.append((path.name,fn.name,f.attr))
    assert not failures
    assert 'signature.bind' not in (ROOT/'src/marina_rules_core/read.py').read_text()


@pytest.fixture
def incompatible_site(tmp_path):
    site=tmp_path/'site';site.mkdir()
    shutil.copytree(ROOT/'src/marina_rules',site/'marina_rules')
    shutil.copytree(ROOT/'src/marina_rules_core',site/'marina_rules_core')
    shutil.copytree(ROOT/'data',site/'marina_rules/data')
    (site/'marina_rules/data/MIN_CODE_VERSION').write_text('99.0.0\n')
    return site


@pytest.mark.parametrize('package',['marina_rules_core','marina_rules'])
@pytest.mark.parametrize('module',['cli','check','contract','mcp_server','diff','adapt'])
@pytest.mark.parametrize('missing',[False,True])
def test_Oa_every_module_main_data_failure(incompatible_site,package,module,missing):
    if missing: shutil.rmtree(incompatible_site/'marina_rules/data')
    result=subprocess.run([sys.executable,'-B','-m',package+'.'+module,'--help'],cwd=incompatible_site,
                          env=dict(os.environ,PYTHONPATH=str(incompatible_site)),text=True,capture_output=True)
    assert result.returncode == 1, result.stderr
    assert not result.stdout and 'Traceback (most recent call last):' in result.stderr
    if missing:
        assert 'DataNotInstalled: ' in result.stderr.splitlines()[-1]
    else:
        message = (f'marina-rules {mr.DATA_VERSION} needs marina-rules-core >= 99.0.0; '
                   f'installed {mr.__version__}. Run: pip install -U marina-rules-core')
        assert result.stderr.splitlines()[-1] == 'marina_rules_core.IncompatibleData: ' + message


@pytest.mark.parametrize('argv0',['-m','marina-rules','marina-check','marina-rules-mcp'])
def test_Oa_plain_import_never_systemexit(incompatible_site,argv0):
    code='import sys; sys.argv[0]='+repr(argv0)+'\ntry:\n import marina_rules\nexcept ImportError:\n print("ImportError")\n'
    result=subprocess.run([sys.executable,'-B','-c',code],cwd=incompatible_site,
                          env=dict(os.environ,PYTHONPATH=str(incompatible_site)),text=True,capture_output=True)
    assert result.returncode == 0 and result.stdout == 'ImportError\n',result.stderr


def test_Oa_genuine_importerror_is_visible(incompatible_site):
    (incompatible_site/'marina_rules_core/__init__.py').write_text('raise ImportError("internal bug")\n')
    result=subprocess.run([sys.executable,'-B','-c','from marina_rules.cli import main; main()'],
                          cwd=incompatible_site,env=dict(os.environ,PYTHONPATH=str(incompatible_site)),
                          text=True,capture_output=True)
    assert result.returncode == 1 and 'Traceback' in result.stderr and 'internal bug' in result.stderr


@pytest.mark.parametrize('bad',[b'1.1.0\r\n', b'garbage', b'\xff'])
def test_Ob_metadata_checks_before_import(tmp_path,bad):
    import importlib.util
    spec=importlib.util.spec_from_file_location('admission_metadata',ROOT/'scripts/check_release_metadata.py')
    metadata=importlib.util.module_from_spec(spec);spec.loader.exec_module(metadata)
    (tmp_path/'data').mkdir();(tmp_path/'data/MIN_CODE_VERSION').write_bytes(bad)
    metadata.ROOT=str(tmp_path)
    assert metadata._MIN_CODE_PATTERN == mr._MIN_CODE_PATTERN
    assert metadata.main([])==1
    script=tmp_path/'scripts/check_release_metadata.py'
    script.parent.mkdir();shutil.copyfile(ROOT/'scripts/check_release_metadata.py',script)
    result=subprocess.run([sys.executable,'-B',str(script)],cwd=tmp_path,
                          env=dict(os.environ,PYTHONPATH=str(tmp_path)),text=True,capture_output=True)
    assert result.returncode==1 and result.stdout.startswith('::error::') and not result.stderr


def test_Od_no_arguments_exact_base_help(capsys):
    expected=(ROOT/'tests/fixtures/cli_no_arguments.txt').read_text()
    assert cli.main([])==0
    out=capsys.readouterr()
    assert out.out == expected.replace('``', '') and not out.err


def test_N4_comma_in_a_column_name_keeps_base_mapping():
    options, _ = adapt.split_options(['--map', 'price=price, raw'])
    assert options['map'] == {'price': 'price, raw'}


@pytest.mark.parametrize('context', [[], 0, '', False])
def test_N6_nonmapping_context_refused(context):
    with pytest.raises(ValueError, match='context'):
        contract.resolve('stamp_duty_sell', '2024-06-14', context=context)


@pytest.mark.parametrize("args", [["--top-codes", ""], ["--top-codes="], ["--top-codes= "]])
def test_empty_top_codes_is_a_usage_error(args, capsys):
    """An empty --top-codes is a usage error (status 2), not a traceback with status 1."""
    from marina_rules_core import check
    fills = str(Path(__file__).resolve().parent / "fixtures" / "documented" / "fills.csv")
    assert check.main([fills] + args) == 2
    out, err = capsys.readouterr()
    assert out == "" and "top_codes" in err
