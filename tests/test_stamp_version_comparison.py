"""No input may gain a stamp, or a stronger one, over what earlier versions of the core gave it.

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


def test_no_case_gains_a_stamp_over_earlier_versions(current):
    results = dict(BASELINE['outcomes'], current=current)
    _, rises = tool.compare(BASELINE['cases'], results, BASELINE['versions'] + ['current'])
    rises = [r for r in rises if r['later'] == 'current' and tool.case_key(r['case']) not in BASELINE['allowed']]
    assert rises == []
