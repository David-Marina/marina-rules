"""No input may gain a stamp, or a stronger one, over what earlier versions of the core gave it, and no input may
get a round-trip stamp stronger than the direct check of the same file, outside the declared exceptions.

The fixture holds the outcomes of two earlier versions for in-repository inputs (see its note). The current core
runs the same cases in-process and is compared as the latest version with the same judgement the command-line tool
applies across arbitrary versions.
"""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('compare_stamp_versions', ROOT/'tests/tools/compare_stamp_versions.py')
tool = importlib.util.module_from_spec(spec); spec.loader.exec_module(tool)
BASELINE = json.loads((ROOT/'tests/fixtures/stamp_version_baseline.json').read_text())


@pytest.fixture(scope='module')
def current():
    import os
    old = os.getcwd()
    os.chdir(ROOT)
    try:
        return [tool.run_case(case) for case in BASELINE['cases']]
    finally:
        os.chdir(old)


def test_baseline_records_every_case():
    for version in BASELINE['versions']:
        assert len(BASELINE['outcomes'][version]) == len(BASELINE['cases'])
    for case in BASELINE['cases']:
        for arg in case:
            assert not arg.endswith('.csv') or (ROOT/arg).is_file(), arg


def test_judgement_detects_a_gained_stamp():
    # Two hand-written outcomes, independent of any core: none, then inferred.
    none = dict(direct=None, records=None, reread=None)
    inferred = dict(direct=None, records='inferred', reread=None)
    rows, rises = tool.compare([['x.csv']], {'a': [none], 'b': [inferred]}, ['a', 'b'])
    assert rises == [dict(case=['x.csv'], earlier='a', later='b', before=0, after=2, stamp_gained=True)]
    assert tool.compare([['x.csv']], {'a': [inferred], 'b': [none]}, ['a', 'b'])[1] == []


def test_judgement_detects_a_stamp_beyond_the_direct_check_in_every_version():
    # Every version stamps a file the direct check refuses: no version is stronger than another, so there is no rise,
    # but the round trip is stronger than the direct check.
    wrong = dict(direct=None, records='inferred', reread='inferred')
    results = {'a': [wrong], 'b': [wrong]}
    assert tool.compare([['x.csv']], results, ['a', 'b'])[1] == []
    rises, beyond = tool.unexplained([['x.csv']], results, ['a', 'b'], {})
    assert rises == [] and beyond == [dict(case=['x.csv'], version='b', direct=0, round_trip=2)]
    assert tool.unexplained([['x.csv']], results, ['a', 'b'], {tool.case_key(['x.csv']): 'declared conversion'}) == ([], [])
    # As strong as the direct check is not beyond it.
    same = dict(direct='inferred', records='inferred', reread=None)
    assert tool.beyond_direct([['x.csv']], {'b': [same]}, 'b') == []


def test_judgement_counts_a_rise_between_two_stamps():
    declared = dict(direct='declared', records='declared', reread=None)
    inferred = dict(direct='inferred', records='inferred', reread=None)
    rises, beyond = tool.unexplained([['x.csv']], {'a': [declared], 'b': [inferred]}, ['a', 'b'], {})
    assert [(r['before'], r['after'], r['stamp_gained']) for r in rises] == [(1, 2, False)] and beyond == []


def test_command_line_exit_status_follows_both_judgements(tmp_path, monkeypatch):
    cases = tmp_path/'cases.jsonl'; cases.write_text('["x.csv"]\n')
    allow = tmp_path/'allow.json'
    def run(outcomes, allowed=None):
        answers = iter(outcomes)
        monkeypatch.setattr(tool.subprocess, 'run', lambda *a, **k: type('Done', (), dict(
            returncode=0, stdout=json.dumps(next(answers)) + '\n', stderr=''))())
        argv = ['compare', '--cases', str(cases), '--src', 'a=a', '--src', 'b=b']
        if allowed is not None:
            allow.write_text(json.dumps(allowed)); argv += ['--allow', str(allow)]
        monkeypatch.setattr(tool.sys, 'argv', argv)
        return tool.main()
    none = dict(direct=None, records=None, reread=None)
    wrong = dict(direct=None, records='inferred', reread='inferred')
    assert run([none, none]) == 0
    assert run([none, wrong]) == 1                       # gained a stamp, with or without --allow
    assert run([wrong, wrong]) == 1                      # no rise, but beyond the direct check
    assert run([wrong, wrong], {tool.case_key(['x.csv']): 'declared conversion'}) == 0
    assert run([dict(direct='inferred', records='declared', reread=None),
                dict(direct='inferred', records='inferred', reread=None)]) == 1    # declared -> inferred


def test_no_case_gains_a_stamp_over_earlier_versions(current):
    results = dict(BASELINE['outcomes'], current=current)
    rises, _ = tool.unexplained(BASELINE['cases'], results, BASELINE['versions'] + ['current'], BASELINE['allowed'])
    assert rises == []


def test_no_case_stamps_beyond_the_direct_check_outside_the_declared_exceptions(current):
    results = dict(BASELINE['outcomes'], current=current)
    _, beyond = tool.unexplained(BASELINE['cases'], results, BASELINE['versions'] + ['current'], BASELINE['allowed'])
    assert beyond == []


def test_every_allowed_case_is_a_baseline_case_with_a_declared_exception():
    keys = {tool.case_key(case) for case in BASELINE['cases']}
    exceptions = ('declared conversion', 'not read by the format', '--ignore', 'joined table supplies a fact')
    for key, why in BASELINE['allowed'].items():
        assert key in keys and why.startswith(exceptions), (key, why)
