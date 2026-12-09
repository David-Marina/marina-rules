"""Compare the stamps that several versions of the core give the same inputs, and list every rise.

Each case is a JSON list ``[FILLS.csv, *adapt options]`` on one line of a JSONL file (the options are those of
``marina-rules adapt``; relative paths are resolved from ``--root``, default the current directory). Each version is a ``src`` directory holding
``marina_rules_core``; it runs in its own interpreter process, so versions never share imported modules:

    python tests/tools/compare_stamp_versions.py --cases cases.jsonl \\
        --src older=/path/to/older/src --src newer=src --out result.json

For every case and version the result records the stamp kind of the direct check of FILLS.csv, of the adapted
records (``check_rows(table.to_records())``) and of the adapted file written as CSV and read back, or the error that
refused the file. A version's round-trip outcome is the stronger of the two adapted stamps; an error is no stamp.

Two judgements are made, and both decide the exit status:

* A rise is a case whose round-trip outcome under a later ``--src`` is stronger than under any earlier one
  (``stamp_gained`` marks the rises from no stamp to a stamp; a rise from one stamp to a stronger one counts too).
* Beyond direct: a case whose round-trip outcome under the last ``--src`` is stronger than that version's own direct
  check of the same file. This does not depend on earlier versions, so a stamp that every version gave wrongly is
  still reported.

``--allow FILE`` is a JSON object from case key to an entry ``{"exceptions": [...], "highest": KIND, "reason": TEXT}``:
the declared exceptions the case falls under (one or more of ``EXCEPTIONS``: a format's declared conversion, a
column the format does not read, ``--ignore``, a fact a joined table supplies), the strongest round-trip stamp kind
those exceptions were seen to give (``declared``, ``inferred`` or ``verified``) and what happens in the case. An
entry explains a rise or a beyond-direct case of the last version only up to ``highest``: a stronger round-trip
stamp is reported as unexplained. The exit status is 1 when a rise of the last version, or a beyond-direct case of
the last version, is not explained there.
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
EXCEPTIONS = ('declared conversion', 'not read by the format', '--ignore', 'joined table supplies a fact')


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


def beyond_direct(cases, results, version):
    """Cases whose round-trip outcome under ``version`` is stronger than its own direct check of the same file."""
    out = []
    for case, result in zip(cases, results[version]):
        if outcome(result) > RANK[result['direct']]:
            out.append(dict(case=case, version=version, direct=RANK[result['direct']], round_trip=outcome(result)))
    return out


def allowed_highest(entry):
    """The rank up to which an ``--allow`` entry explains a case; ValueError for an entry that is not well formed."""
    if not isinstance(entry, dict) or set(entry) != {'exceptions', 'highest', 'reason'}:
        raise ValueError(f'an allowed entry has exactly exceptions, highest and reason: {entry!r}')
    kinds = entry['exceptions']
    if (not isinstance(kinds, list) or not kinds or any(k not in EXCEPTIONS for k in kinds)
            or len(set(kinds)) != len(kinds)):
        raise ValueError(f'exceptions must be a list of distinct names from {EXCEPTIONS}: {kinds!r}')
    if entry['highest'] not in ('declared', 'inferred', 'verified'):
        raise ValueError(f"highest must be 'declared', 'inferred' or 'verified': {entry['highest']!r}")
    if not isinstance(entry['reason'], str) or not entry['reason'].strip():
        raise ValueError('reason must be a non-empty string')
    return RANK[entry['highest']]


def _explained(case, round_trip, allowed):
    key = case_key(case)
    return key in allowed and round_trip <= allowed_highest(allowed[key])


def unexplained(cases, results, versions, allowed):
    """The rises and beyond-direct cases of the last version that ``allowed`` does not explain: not listed, or
    listed with a lower ``highest`` than the round-trip stamp the last version gives."""
    for entry in allowed.values():
        allowed_highest(entry)
    _, rises = compare(cases, results, versions)
    last = versions[-1]
    return ([r for r in rises if r['later'] == last and not _explained(r['case'], r['after'], allowed)],
            [r for r in beyond_direct(cases, results, last) if not _explained(r['case'], r['round_trip'], allowed)])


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
    allowed = json.loads(args.allow.read_text(encoding='utf-8')) if args.allow else {}
    try:
        for entry in allowed.values():
            allowed_highest(entry)
    except (AttributeError, ValueError) as exc:
        parser.error(f'--allow: {exc}')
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
    beyond = beyond_direct(cases, results, versions[-1])
    bad_rises, bad_beyond = unexplained(cases, results, versions, allowed)
    summary = dict(versions=versions, cases=len(cases), rises=len(rises), stamp_gained=len(gained),
                   rises_of_last_unexplained=len(bad_rises), beyond_direct=len(beyond),
                   beyond_direct_unexplained=len(bad_beyond))
    if args.out:
        listed = {case_key(r['case']) for r in rises + beyond} & set(allowed)
        args.out.write_text(json.dumps(dict(summary=summary, rises=rises, beyond_direct=beyond, rows=rows,
                                            explained={key: allowed[key] for key in sorted(listed)}),
                                       ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(json.dumps(summary))
    def note(case, round_trip):
        entry = allowed.get(case_key(case))
        if entry is None:
            return ''
        said = ', '.join(entry['exceptions']) + ', up to ' + entry['highest']
        return ('  (' + said + ')' if round_trip <= RANK[entry['highest']] else
                '  (ABOVE THE ALLOWED HIGHEST: ' + said + ')')
    for rise in rises:
        print(('GAINED ' if rise['stamp_gained'] else 'ROSE   ') + rise['earlier'] + ' -> ' + rise['later'] + ' ' +
              case_key(rise['case']) + (note(rise['case'], rise['after']) if rise['later'] == versions[-1] else ''))
    for case in beyond:
        print('BEYOND ' + case['version'] + ' ' + case_key(case['case']) + note(case['case'], case['round_trip']))
    return 1 if bad_rises or bad_beyond else 0


if __name__ == '__main__':
    raise SystemExit(main())
