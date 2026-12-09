"""Legacy layout diff mutations: run only in the scratch checkout, restore byte for byte."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

MUTATIONS = [
    ('release metadata: ignore legacy project release', "version = _legacy_release_version(files['pyproject.toml'])", 'version = None'),
    ('release metadata: accept other project names', "fields.get('name') == 'marina-rules'", 'True'),
    ('release metadata: unknown dates become empty intervals', 'spans = None\n                    break', 'spans = []\n                    break'),
    ('release metadata: unknown dates raise instead of annotate', 'unknown = True\n                            break', "raise ValueError('release date unknown')"),
    ('tracking kind: compare newly introduced tracking kind', "if not all(any(kind == 'tracking' for kind, _ in v['documents'].values()) for v in (old, new)):", 'if False:'),
    ('tracking kind: omit removed tracking files', "migration['files_removed'] = removed", "migration['files_removed'] = []"),
    ('scope ownership: file header beats record markets', "if markets:\n        return markets", "if doc.get('market'):\n        return doc['market'].split('+')\n    if markets:\n        return markets"),
    ('scope ownership: use only new record markets', 'for version in versions for r in', 'for version in versions[1:] for r in'),
    ('scope ownership: new and removed scopes rerun all dates', "rerun = kind != 'gaps' and not (kind == 'scope_constraints' and (x is None or y is None))", "rerun = kind != 'gaps'"),
    ('scope ownership: changed existing scopes never rerun', "rerun = kind != 'gaps' and not (kind == 'scope_constraints' and (x is None or y is None))", "rerun = kind not in ('gaps', 'scope_constraints')"),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--checkout', required=True, type=Path)
    parser.add_argument('--basetemp', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    root = args.checkout.resolve()
    if root == Path(__file__).resolve().parents[2]:
        raise ValueError('use the scratch checkout, never the delivery checkout')
    path = root / 'src/marina_rules_core/diff.py'
    original = path.read_bytes()
    command = [sys.executable, '-B', '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
               '--basetemp', str(args.basetemp.resolve()), 'tests/test_diff_legacy_layout.py']
    def run():
        return subprocess.run(command, cwd=root, env=dict(os.environ, PYTHONPATH='src',
                              PYTHONDONTWRITEBYTECODE='1'), capture_output=True, text=True)
    baseline = run()
    args.output.with_name('legacy-layout-mutation-baseline.log').write_text(baseline.stdout + baseline.stderr)
    if baseline.returncode:
        raise RuntimeError('baseline failed: ' + baseline.stdout + baseline.stderr)
    results = []
    for index, (name, old, new) in enumerate(MUTATIONS, 1):
        source = original.decode()
        if source.count(old) != 1:
            raise ValueError('mutation anchor must occur exactly once: ' + name)
        mutant = source.replace(old, new)
        compile(mutant, str(path), 'exec')
        try:
            path.write_text(mutant)
            result = run()
            failures = [s for s in result.stdout.splitlines() if s.startswith('FAILED ')]
            if result.returncode == 1 and failures and '\nERROR ' not in result.stdout:
                status = 'KILLED'
            elif result.returncode == 0:
                status = 'SURVIVED'
            else:
                status = 'INVALID'
            results.append(dict(name=name, status=status, failures=failures, returncode=result.returncode))
            args.output.write_text(json.dumps(results, indent=2) + '\n')
            args.output.with_name(f'legacy-layout-mutation-{index}.log').write_text(result.stdout + result.stderr)
            print(name, status, flush=True)
        finally:
            path.write_bytes(original)
    return 0 if all(row['status'] == 'KILLED' for row in results) else 1


if __name__ == '__main__':
    sys.exit(main())
