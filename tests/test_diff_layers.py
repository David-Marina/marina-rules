"""diff says which layers it compared; a layer it did not compare is never silent."""
import json
import os
import shutil

import pytest

from marina_rules import diff

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


@pytest.fixture
def pair(tmp_path):
    for name in ("old", "new"):
        shutil.copytree(os.path.join(ROOT, "data"), tmp_path / name,
                        ignore=lambda d, names: [n for n in names if n in ("samples", "compiled.json")])
    return tmp_path / "old", tmp_path / "new"


def _status(result):
    return {k: v["status"] for k, v in result["layers"].items()}


def test_equal_data_leaves_only_the_code_to_review(pair, capsys):
    d = diff.diff_rules(*pair)
    assert d["changes"] == [] and d["needs_review"] == ["core_behaviour"]
    assert _status(d) == {"records": "compared", "registry": "compared", "tracking": "compared",
                          "core_behaviour": "needs_review"}
    need = (pair[0] / "MIN_CODE_VERSION").read_text().strip()
    assert d["layers"]["core_behaviour"]["min_code_version"] == {"from": need, "to": need}
    assert diff.main([str(p) for p in pair]) == 0
    out = capsys.readouterr().out
    assert "no changes" in out and "not compared, needs review: core_behaviour" in out
    assert diff.main([str(p) for p in pair] + ["--json"]) == 0
    assert json.loads(capsys.readouterr().out)["needs_review"] == ["core_behaviour"]


def test_a_changed_or_missing_code_minimum_is_shown_and_is_in_no_digest(pair):
    before = diff.diff_rules(*pair)
    (pair[0] / "MIN_CODE_VERSION").unlink()
    (pair[1] / "MIN_CODE_VERSION").write_text("9.8.7\n")
    d = diff.diff_rules(*pair)
    assert d["layers"]["core_behaviour"]["min_code_version"] == {"from": None, "to": "9.8.7"}
    assert (d["from"], d["to"], d["changes"]) == (before["from"], before["to"], [])


def test_a_malformed_code_minimum_is_refused(pair):
    (pair[1] / "MIN_CODE_VERSION").write_text("soon\n")
    with pytest.raises(ValueError, match="MIN_CODE_VERSION: not X.Y.Z: 'soon'"):
        diff.diff_rules(*pair)


@pytest.mark.parametrize("side", [0, 1])
def test_a_registry_file_one_side_lacks_needs_review(pair, side):
    (pair[side] / "cn" / "code_allocation.yaml").unlink()
    d = diff.diff_rules(*pair)
    assert d["needs_review"] == ["registry", "core_behaviour"]
    assert "code_allocation.yaml" in d["layers"]["registry"]["reason"]


@pytest.mark.parametrize("side", [0, 1])
def test_tracking_files_one_side_lacks_need_review(pair, side):
    for p in list(pair[side].rglob("tracking.yaml")):
        p.unlink()
    d = diff.diff_rules(*pair)
    assert d["needs_review"] == ["tracking", "core_behaviour"]
    assert "tracking.yaml" in d["layers"]["tracking"]["reason"]


def test_an_unknown_release_date_needs_review_when_it_leaves_dates_open(pair):
    """CFFEX is untracked: without a release date the dates of its closed records cannot be bounded."""
    (pair[0] / "VERSION").unlink()
    d = diff.diff_rules(*pair)
    assert any(x["intervals"] is None for x in d["tracking_changes"])
    assert d["needs_review"] == ["tracking", "core_behaviour"]
