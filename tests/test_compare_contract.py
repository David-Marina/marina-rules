"""scripts/compare_contract.py: what it calls compatible, and that it sees a changed answer."""
import importlib.util
import os
import shutil

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
spec = importlib.util.spec_from_file_location("compare_contract", os.path.join(ROOT, "scripts", "compare_contract.py"))
cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)

ARG = ["x", "POSITIONAL_OR_KEYWORD", False, "''"]
OPT = ["y", "POSITIONAL_OR_KEYWORD", True, "None"]


def _side(**change):
    return {**{"code": "1", "data": "d", "schema": {"a": [1]}, "names": {"f": [ARG]}, "answers": {"q": {"v": 1}}}, **change}


def test_additions_are_compatible():
    out = cc.compare(_side(), _side(names={"f": [ARG, OPT], "g": None}))
    assert out == {"incompatible": [], "added": ["f: optional parameter(s) y", "public name g"]}


@pytest.mark.parametrize("change, says", [
    ({"names": {}}, "public name gone: f"),
    ({"names": {"f": [ARG, ["y", "POSITIONAL_OR_KEYWORD", False, "''"]]}}, "signature of f"),
    ({"names": {"f": [OPT]}}, "signature of f"),
    ({"schema": {"a": [1, 2]}}, "schema /a"),
    ({"answers": {"q": {"v": 2}}}, "answer q /v: 1 → 2"),
    ({"answers": {"q": {"v": 1, "w": 0}}}, "answer q /w"),
    ({"answers": {}}, "answer q"),
    ({"data": "e"}, "different data"),
])
def test_anything_else_is_not(change, says):
    out = cc.compare(_side(), _side(**change))
    assert len(out["incompatible"]) == 1 and says in out["incompatible"][0]


def test_code_that_cannot_read_the_data_is_never_called_compatible():
    out = cc.compare({"error": "IncompatibleData: too new"}, _side())
    assert out["incompatible"] and "nothing was compared: IncompatibleData" in out["incompatible"][0]


def test_a_changed_answer_in_real_code_is_seen(tmp_path):
    shutil.copytree(os.path.join(ROOT, "src"), tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
    shutil.copyfile(os.path.join(ROOT, "pyproject.toml"), tmp_path / "pyproject.toml")
    os.symlink(os.path.join(ROOT, "data"), tmp_path / "data")
    new = cc.probe(ROOT)
    assert "error" not in new and len(new["answers"]) > 2000 and new["answers"]["check fills_bad.csv"][0] == 1
    assert cc.compare(cc.probe(str(tmp_path)), new)["incompatible"] == []
    path = tmp_path / "src" / "marina_rules_core" / "_prices.py"
    text = path.read_text(encoding="utf-8")
    assert text.count("ROUND_HALF_UP") >= 1
    path.write_text(text.replace("ROUND_HALF_UP", "ROUND_HALF_DOWN"), encoding="utf-8")
    out = cc.compare(cc.probe(str(tmp_path)), new)
    assert any(x.startswith("answer limit_price") for x in out["incompatible"])


def test_the_checker_reports_compared_are_real():
    got = cc.probe(ROOT)["answers"]
    assert got["check fills_ok.csv"][0] == 0 and any("rules-" in line for line in got["check fills_ok.csv"][1:])
