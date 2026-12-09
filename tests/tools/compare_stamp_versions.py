"""Compare the stamps that several versions of the core give the same inputs, and list every rise.

Each case is a JSON list ``[FILLS.csv, *adapt options]`` on one line of a JSONL file (the options are those of
``marina-rules adapt``; relative paths are resolved from ``--root``, default the current directory). Each version is a ``src`` directory holding
``marina_rules_core``; it runs in its own interpreter process, so versions never share imported modules:

    python tests/tools/compare_stamp_versions.py --cases cases.jsonl \\
        --src older=/path/to/older/src --src newer=src --out result.json

For every case and version the result records the stamp kind of the direct check of FILLS.csv, of the adapted
records (``check_rows(table.to_records())``) and of the adapted file written as CSV and read back, or the error that
refused the file. A version's round-trip outcome is the stronger of the two adapted stamps; an error is no stamp.

A rise is a case whose round-trip outcome under a later ``--src`` is stronger than under any earlier one.
``stamp_gained`` lists the rises from no stamp to a stamp. With ``--allow FILE`` (a JSON object from case key to the
declared exception it falls under) the exit status is 1 when a gained stamp is not listed there.
"""
import argparse
import csv
import io
import json
import os
from pathlib import Path
import subprocess
import sys

RANK = {None: 0, 'declared': 1, 'inferred': 2, 'verified': 3}


def stamp_kind(report):
    stamp = report.get('stamp')
    if not stamp:
        return None
    prefix = stamp.split('@')[0]
    for kind in ('verified', 'inferred', 'declared'):
        if kind in prefix:
            return kind
    raise ValueError(f'unrecognised stamp {stamp!r}')


def _error(exc):
    return type(exc).__name__ + ': ' + str(exc).splitlines()[0][:300] if str(exc) else type(exc).__name__


def run_case(case):
    """One case under the core importable in this process."""
    from marina_rules_core import adapt, check, read
    path, argv = case[0], case[1:]
    out = {}
    try:
        out['direct'] = stamp_kind(check.check_rows(read.read_csv_table(path)))
    except Exception as exc:  # a refused file has no stamp; the reason is kept for the table
        out['direct'] = None
        out['direct_error'] = _error(exc)
    try:
        opts, rest = adapt.split_options(list(argv))
        if rest:
            raise ValueError(f'unexpected arguments {rest!r}')
        table, _ = adapt.adapt_files(path, opts)
    except Exception as exc:
        out['records'] = out['reread'] = None
        out['adapt_error'] = _error(exc)
        return out
    records = table.to_records()
    out['records'] = stamp_kind(check.check_rows(records))
    buf = io.StringIO(newline='')
    writer = csv.DictWriter(buf, fieldnames=adapt.OUT_FIELDS, lineterminator='\n')
    writer.writeheader()
    writer.writerows(records)
    try:
        out['reread'] = stamp_kind(check.check_rows(read.read_csv_table(buf.getvalue().encode())))
    except Exception as exc:
        out['reread'] = None
        out['reread_error'] = _error(exc)
    return out


def worker(cases_path):
    for line in Path(cases_path).read_text(encoding='utf-8').splitlines():
        if line.strip():
            print(json.dumps(run_case(json.loads(line)), ensure_ascii=True), flush=True)


def case_key(case):
    return json.dumps(case, ensure_ascii=True)


def outcome(result):
    return max(RANK[result['records']], RANK[result['reread']])


def compare(cases, results, versions):
    """Rows of the comparison table, with the rises of each later version over any earlier one."""
    rows, rises = [], []
    for index, case in enumerate(cases):
        per = {v: results[v][index] for v in versions}
        row = dict(case=case, results=per)
        for j, later in enumerate(versions):
            for earlier in versions[:j]:
                if outcome(per[later]) > outcome(per[earlier]):
                    rises.append(dict(case=case, earlier=earlier, later=later,
                                      before=outcome(per[earlier]), after=outcome(per[later]),
                                      stamp_gained=outcome(per[earlier]) == 0))
        rows.append(row)
    return rows, rises


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--cases', required=True, type=Path)
    parser.add_argument('--src', action='append', default=[], metavar='LABEL=DIR',
                        help='a version, oldest first; repeat for each version')
    parser.add_argument('--out', type=Path)
    parser.add_argument('--allow', type=Path)
    parser.add_argument('--root', type=Path, default=Path.cwd(), help='directory relative case paths start from')
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker(args.cases)
        return 0
    if len(args.src) < 2:
        parser.error('give at least two --src versions, oldest first')
    cases = [json.loads(line) for line in args.cases.read_text(encoding='utf-8').splitlines() if line.strip()]
    versions, results = [], {}
    for item in args.src:
        label, _, src = item.partition('=')
        versions.append(label)
        env = dict(os.environ, PYTHONPATH=str(Path(src).resolve()), PYTHONDONTWRITEBYTECODE='1')
        done = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), '--worker',
                               '--cases', str(args.cases.resolve())],
                              cwd=args.root, env=env, capture_output=True, text=True)
        if done.returncode:
            sys.stderr.write(done.stderr)
            raise SystemExit(f'version {label} failed')
        results[label] = [json.loads(line) for line in done.stdout.splitlines()]
        if len(results[label]) != len(cases):
            raise SystemExit(f'version {label} answered {len(results[label])} of {len(cases)} cases')
    rows, rises = compare(cases, results, versions)
    gained = [r for r in rises if r['stamp_gained']]
    allowed = json.loads(args.allow.read_text(encoding='utf-8')) if args.allow else {}
    unexplained = [r for r in gained if case_key(r['case']) not in allowed]
    summary = dict(versions=versions, cases=len(cases), rises=len(rises), stamp_gained=len(gained),
                   stamp_gained_unexplained=len(unexplained))
    if args.out:
        args.out.write_text(json.dumps(dict(summary=summary, rises=rises, rows=rows,
                                            explained={case_key(r['case']): allowed[case_key(r['case'])]
                                                       for r in gained if case_key(r['case']) in allowed}),
                                       ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(summary))
    for rise in rises:
        print(('GAINED ' if rise['stamp_gained'] else 'ROSE   ') + rise['earlier'] + ' -> ' + rise['later'] + ' ' +
              case_key(rise['case']))
    return 1 if args.allow is not None and unexplained else 0


if __name__ == '__main__':
    raise SystemExit(main())
