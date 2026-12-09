"""Discover and run finite offline entry-point examples from both READMEs, SKILL and docs.

User CSV filenames are instantiated from committed fixtures. Angle-bracket templates,
old git histories, installations and the long-running MCP transport are explicitly
inventoried, not executed. No shell, git, network or outside-repo input is used.
"""
import re
import json
import shlex
from pathlib import Path

import pytest
from marina_rules import cli, check, contract, diff, mcp_server

ROOT = Path(__file__).resolve().parents[1]
FILES = [ROOT / name for name in ('README.md', 'README.zh-CN.md', 'SKILL.md')]
FILES += sorted((ROOT / 'docs').rglob('*.md'))
PREFIX = re.compile(r'^(?:marina-rules(?:-mcp)?(?:\s|$)|marina-check(?:\s|$)|python(?:3)?\s+-m\s+marina_rules(?:\.|\s|$))')


def examples():
    found = set()
    for path in FILES:
        text = path.read_text()
        # Backslash continuations in shell fences; inline examples elsewhere in prose.
        text = re.sub(r'\\\n\s*', ' ', text)
        candidates = re.findall(r'`([^`\n]+)`', text)
        for block in re.findall(r'```(?:bash|sh|shell)\n(.*?)```', text, re.S):
            candidates += block.splitlines()
        for candidate in candidates:
            candidate = candidate.strip()
            if PREFIX.match(candidate):
                found.add((str(path.relative_to(ROOT)), candidate))
    return sorted(found)


def materialize(example, tmp_path):
    if any(x in example for x in ('<', '…', '$(', 'origin/main', '2026.10.26.7')):
        return None, 'template, historical git revision, or installed old-data example'
    # Documentation uses square brackets to show optional flags, not literal argv.
    example = re.sub(r'\[[^\]]*\]', '', example)
    args = shlex.split(example, comments=True)
    if args[:2] in (['python', '-m'], ['python3', '-m']):
        module, args = args[2], args[3:]
        functions = {'marina_rules': cli.main, 'marina_rules.contract': contract.main,
                     'marina_rules.check': check.main, 'marina_rules.diff': diff.main,
                     'marina_rules.mcp_server': mcp_server.main}
        fn = functions[module]
    elif args[0] == 'marina-rules':
        fn, args = cli.main, args[1:]
    elif args[0] == 'marina-check':
        fn, args = check.main, args[1:]
    elif args[0] == 'marina-rules-mcp':
        fn, args = mcp_server.main, args[1:]
    else:
        raise AssertionError(example)
    if fn is mcp_server.main or (fn is cli.main and args == ['mcp']):
        return None, 'long-running MCP stdio service (SDK/real client not exercised)'
    if fn is cli.main and args == ['adapt']:
        # Prose describes the command family; the finite actual examples give --list-formats or a file.
        return None, 'command-family mention without an input file'
    encoding = args[args.index('--encoding') + 1] if '--encoding' in args else 'utf-8'
    for i, token in enumerate(args):
        if token == 'FILE':
            token = 'fills.csv'
        if token.endswith('.csv'):
            if i and args[i - 1] in ('-o', '--output'):
                args[i] = str(tmp_path / ('output-' + Path(token).name))
                continue
            fixture = ROOT / 'tests/fixtures/documented' / token
            if token == 'file.csv':
                fixture = ROOT / 'tests/fixtures/documented/fills.csv'
            assert fixture.is_file(), (example, token)
            # Materialize transport examples and protect committed fixtures from output paths.
            source = tmp_path / ('input-' + fixture.name)
            source.write_bytes(fixture.read_text(encoding='utf-8-sig').encode(encoding))
            args[i] = str(source)
    return (fn, args), None


@pytest.mark.parametrize('source,example', examples())
def test_documented_offline_command(source, example, capsys, tmp_path):
    command, reason = materialize(example, tmp_path)
    if command is None:
        pytest.skip(reason)
    fn, args = command
    result = fn(args)
    output = capsys.readouterr()
    if fn is cli.main and not args:
        assert result == 0 and output.out  # Documented bare invocation displays the subcommands.
    elif fn in (check.main, contract.main) and not args:
        assert result == 2 and output.err  # Historical prose names an entry point without a runnable input.
    elif fn is cli.main and args[:1] == ['adapt'] and '-o' in args:
        assert result == 0, (source, example, output)
        path = Path(args[args.index('-o') + 1])
        assert path.is_relative_to(tmp_path) if hasattr(path, 'is_relative_to') else str(path).startswith(str(tmp_path))
        assert path.read_text().startswith('date,code,side,price,')
        report = json.loads(output.err)
        assert report['rows'] > 0 and report['source_transport']
        assert not output.out
    else:
        assert result == 0, (source, example, output)
        assert output.out
        assert not output.err


def test_documented_commands_are_discovered_from_every_current_guide():
    sources = {source for source, example in examples()}
    assert {'README.md', 'README.zh-CN.md', 'SKILL.md', 'docs/SCHEMA.md'} <= sources
    assert len(examples()) >= 30
