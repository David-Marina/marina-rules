"""Runtime mutations; no source files are changed. Run from repo/ with -B.

Each child executes ONLY test_stamp_transition.py. A kill requires an assertion
failure, not an import error or crash. The transition fixture needs a checkout
of the previous release (capture_stamp_transition.py --base-dir). This runner
writes only to the explicitly supplied --output-dir, including its basetemp.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output-dir', type=Path, required=True)
parser.add_argument('--case', type=int)
args = parser.parse_args()
SCRATCH = args.output_dir.resolve()
SCRATCH.mkdir(parents=True, exist_ok=True)
MUTATIONS = [
    ('code-basis-verified', 'check', "'code': 'as_inferred'", "'code': 'verified'"),
    ('list-date-verified', 'check', "'list_date': 'as_inferred'", "'list_date': 'verified'"),
    ('declared-promoted', 'check', "return 'as_declared'", "return 'verified'"),
    ('missing-scope-verified', 'check', "or not r.get('scope')", ""),
    ('missing-market-verified', 'check', "or not isinstance(\n            read.market_selection(r.get('market')), markets.One)", ""),
    ('adapted-stamped', 'check', "if table.provenance == 'adapted':", "if False:"),
    ('refused-counted', 'check', "rows_by_basis = dict.fromkeys(STAMP_PREFIXES, 0)", "rows_by_basis = dict.fromkeys(STAMP_PREFIXES, 1)"),
    ('drop-basis-column', 'read', "header = tuple(k for k in known if k in table.header)", "header = tuple(k for k in known if k in table.header and k != 'listing_day_index')"),
    ('drop-unknown-columns', 'read', "set(table.header) - set(known)", "set()"),
    ('ignore-unknown-values', 'read', "return row.raw_unknown[name]", "return ''"),
    ('drop-time', 'read', "return row.trade_time", "return row.trade_time[:10]"),
    ('omit-options', 'check', "f'options={canonical_options}\\nkind={stamp_kind}\\n'", "f'options={{}}\\nkind={stamp_kind}\\n'"),
    ('wrong-core', 'check', "core={core_version}\\ndata=", "core=0.0.0\\ndata="),
    ('wrong-digest', 'check', "digest={digest}\\n'", "digest=omitted\\n'"),
    ('near-miss-ignored', 'check', "for name, known in table.ambiguous_columns:", "for name, known in () :"),
    ('relaxed-stamped', 'check', "relaxations = options.relaxing(n_dec)", "relaxations = []"),
    ('wrong-unread-reason', 'check', "UNREAD_CELLS: at least one cell could not be read.", "FINDINGS: at least one check refused the log."),
]


def child(index):
    from marina_rules_core import check, read
    name, target, before, after = MUTATIONS[index]
    module = {'check': check, 'read': read}[target]
    source = Path(module.__file__).read_text()
    if before not in source:
        raise RuntimeError('mutation anchor missing: ' + name)
    if name == 'adapted-stamped':
        # Reach the direct-input decision; an assertion crash would not count.
        source = source.replace("elif table.provenance == 'direct':", "elif table.provenance in ('direct', 'adapted'):")
    exec(compile(source.replace(before, after, 1), module.__file__, 'exec'), module.__dict__)
    import pytest
    return pytest.main(['-q', '-p', 'no:cacheprovider', '--basetemp', str(SCRATCH/'pytest-final'),
                        'tests/test_stamp_transition.py', '-x'])


def main():
    if args.case is not None:
        return child(args.case)
    results = []
    for i, (name, target, before, after) in enumerate(MUTATIONS):
        proc = subprocess.run([sys.executable, '-B', __file__, '--output-dir', str(SCRATCH), '--case', str(i)], cwd=str(ROOT),
                              env=dict(os.environ, PYTHONPATH='src'), capture_output=True, text=True)
        output = proc.stdout + proc.stderr
        (SCRATCH/('mutation-'+name+'.log')).write_text(output)
        killed = proc.returncode == 1 and 'AssertionError' in output and 'failed' in output
        result = dict(name=name, target=target, before=before, after=after,
                      status='killed' if killed else 'survived' if proc.returncode == 0 else 'invalid',
                      exit_code=proc.returncode, last_line=output.strip().splitlines()[-1])
        results.append(result)
        print(name, result['status'], result['last_line'], flush=True)
        (SCRATCH/'mutations.json').write_text(json.dumps(results, indent=2)+'\n')
    return 0 if all(r['status']=='killed' for r in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
