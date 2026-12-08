"""Marina is one implementation under test against conformance/vectors. A failing vector is a bug in Marina
until someone shows the vector's oracle (primary text / arithmetic) was misread — then fix the vector in the same PR."""
import glob, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "conformance"))
from run import run  # noqa: E402


def test_all_vectors_agree():
    n, fails = run()
    assert n >= 80
    assert not fails, "\n".join(f"{f['id']}: expect {f['expect']} got {f['got']} | {f['oracle'][:100]}" for f in fails)


def test_every_vector_has_an_oracle_and_unique_id():
    seen = set()
    for p in glob.glob(os.path.join(os.path.dirname(__file__), "..", "conformance", "vectors", "*.json")):
        for v in json.load(open(p, encoding="utf-8")):
            assert v["id"] not in seen, f"duplicate id {v['id']}"; seen.add(v["id"])
            assert len(v["oracle"].strip()) >= 10, f"{v['id']}: oracle must cite a text or show the arithmetic"
            assert v["expect"], v["id"]


def test_tracking_vectors_follow_the_registry():
    """The tracked-through dates move every week; conformance/tracking_vectors.py rewrites the vectors from them."""
    import tracking_vectors as tv
    with open(tv.PATH, encoding="utf-8") as fh:
        vectors = json.load(fh)
    assert tv.build(vectors) == vectors, "run: python conformance/tracking_vectors.py"


def test_vectors_written_for_a_later_core_are_skipped_not_failed(monkeypatch):
    """code_version_min: a vector that states behaviour of a later marina-rules-core is skipped on an older one
    (the data package ships the vectors and may be read by an older core) and counted on this one."""
    import marina_rules as mr
    import run as runner
    vectors = [v for p in glob.glob(os.path.join(os.path.dirname(__file__), "..", "conformance", "vectors", "*.json"))
               for v in json.load(open(p, encoding="utf-8"))]
    pinned = sorted(v["id"] for v in vectors if "code_version_min" in v)
    assert {"TRK-0006", "TRK-0007", "FEE-CB-DAY1-ZERO", "FEE-CB-COMMISSION-NO-CONTEXT"} <= set(pinned)
    assert all(v["code_version_min"] in {"1.1.0", "1.2.0"} for v in vectors if v["id"] in pinned)
    n, fails = runner.run()
    assert n == len(vectors) and not fails and runner.SKIPPED == []
    monkeypatch.setattr(mr, "__version__", "1.0.0")
    n_old, _ = runner.run()            # only the count is of interest: this code is not 1.0.0
    assert n_old == len(vectors) - len(pinned) and sorted(runner.SKIPPED) == pinned
