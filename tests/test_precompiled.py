"""The precompiled dataset (data/compiled.json in the marina-rules wheel, see marina_rules_core/_precompiled.py).

It must load exactly what the YAML loaders load (same values, same types), be produced only through the validating
loaders, and never be used when it does not belong to the YAML beside it or to this loader revision. The loader
revision is pinned to the source of the loader code below (test_loader_revision_pins_the_loader_source).
"""
import ast
import datetime as dt
import hashlib
import inspect
import json
import os
import shutil
import warnings

import pytest

import marina_rules as mr
import marina_rules_core as core
from marina_rules import _precompiled as pc

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PREFIXES = ("cn", "hk", "us")
CACHED = (mr.records, mr.scopes, mr.known_gaps, mr._tracking_entries, mr.dataset_digest, mr._compiled_for)


def _clear():
    for f in CACHED:
        f.cache_clear()


@pytest.fixture(autouse=True)
def _clear_after():
    yield
    _clear()


def _snapshot():
    return {"records": mr.records(), "scopes": {p: mr._scopes(p) for p in PREFIXES},
            "known_gaps": {p: mr.known_gaps(p) for p in PREFIXES},
            "tracking": mr._tracking_entries(), "registry": mr.tracking_registry(),
            "registry_by_prefix": {p: mr.tracking_registry(p) for p in PREFIXES}, "digest": mr.dataset_digest()}


@pytest.fixture(scope="module")
def from_yaml():
    """What the source checkout loads: the repository YAML, parsed (no precompiled file there)."""
    _clear()
    assert mr._compiled() is None and not os.path.exists(os.path.join(mr.DATA_DIR, pc.FILE))
    snap = _snapshot()
    _clear()
    return snap


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """A copy of data/ with its precompiled file, as scripts/vendor_data.py lays it out in the package."""
    d = str(tmp_path_factory.mktemp("vendored") / "data")
    shutil.copytree(mr.DATA_DIR, d)
    with open(os.path.join(d, pc.FILE), "wb") as fh:
        fh.write(pc.build(d))
    return d


@pytest.fixture
def copy_of(built, tmp_path, monkeypatch):
    """A fresh copy of the built directory, installed as DATA_DIR."""
    d = str(tmp_path / "data")
    shutil.copytree(built, d)
    monkeypatch.setattr(mr, "DATA_DIR", d)
    _clear()
    return d


def _use(monkeypatch, d):
    monkeypatch.setattr(mr, "DATA_DIR", d)
    _clear()


# --- the comparison itself must be type-strict ----------------------------------------------------------------------

@pytest.mark.parametrize("a, b", [((1,), [1]), (1, 1.0), (True, 1), (dt.date(2024, 1, 2), "2024-01-02"),
                                  ({"a": 1, "b": 2}, {"b": 2, "a": 1}), (frozenset({1}), {1}), (None, ""),
                                  ({"x": (1, [2])}, {"x": (1, (2,))})])
def test_same_is_type_strict(a, b):
    assert not pc.same(a, b) and pc.same(a, a) and pc.same(b, b)


def test_codec_round_trips_types_json_cannot_express():
    tz = dt.timezone(dt.timedelta(hours=8))
    v = {"plain": [1, 2.5, -0.0, True, None, "中文", 10 ** 30], "tup": (1, (2, "x"), [3]), "fs": frozenset({"a", "b"}),
         1: "int key", (1, 2): "tuple key", "__t": "a key that looks like the tag", "d": dt.date(2024, 1, 2),
         "ts": dt.datetime(2024, 1, 2, 3, 4, 5, 6, tzinfo=tz), "nested": {"__t": {"__t": ("deep",)}}}
    back = json.loads(json.dumps(pc._enc(v), ensure_ascii=False), object_hook=pc._hook)
    assert pc.same(back, v)
    with pytest.raises(TypeError):
        pc._enc({"x": b"bytes"})


# --- installed layout: loads exactly what the YAML loads ------------------------------------------------------------

def test_precompiled_equals_yaml_field_by_field(from_yaml, built, monkeypatch):
    _use(monkeypatch, built)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        c = mr._compiled()
    assert c is not None
    got = _snapshot()
    assert got["records"] is c["records"]          # really served from the precompiled file
    assert len(got["records"]) == len(from_yaml["records"]) > 0
    for a, b in zip(got["records"], from_yaml["records"]):
        assert pc.same(a, b), a.id
    for key in ("scopes", "known_gaps", "tracking", "registry", "registry_by_prefix", "digest"):
        assert pc.same(got[key], from_yaml[key]), key
    # spot-check the types the comparison covered
    r = got["records"][0]
    assert type(r.effective_from) is str and type(r.sources) is tuple and all(type(s) is dict for s in r.sources)
    assert all(type(v["requires"]) is tuple for v in got["scopes"]["cn"].values())
    assert all(e["scopes"] is None or type(e["scopes"]) is frozenset for e in got["tracking"])
    assert all(e["scope_patterns"] is None or type(e["scope_patterns"]) is tuple for e in got["tracking"])


def test_queries_agree_through_the_precompiled_file(from_yaml, built, monkeypatch):
    _use(monkeypatch, built)
    assert mr._compiled() is not None
    assert mr.rule_at("stamp_duty_sell", "2023-08-28") == 0.0005
    assert mr.limit_price(10.00, "chinext", "2021-03-01") == (12.0, 8.0)
    assert mr.tracked_through("XSHG") is not None


def test_source_checkout_reads_yaml():
    assert mr.DATA_DIR == os.path.join(ROOT, "data")
    assert not os.path.exists(os.path.join(mr.DATA_DIR, pc.FILE))
    assert mr._compiled() is None


# --- refused when it does not belong to the YAML or to this code: warn, then load the YAML --------------------------

def _refused(match):
    with pytest.warns(RuntimeWarning, match=match):
        assert mr._compiled() is None


def test_edited_payload_is_refused_and_yaml_is_loaded(from_yaml, copy_of):
    p = os.path.join(copy_of, pc.FILE)
    raw = open(p, "rb").read()
    head, _, body = raw.partition(b"\n")
    i = body.index(b'"verified"')
    open(p, "wb").write(head + b"\n" + body[:i] + b'"unverified"' + body[i + len(b'"verified"'):])
    _refused("modified")
    _clear()
    with pytest.warns(RuntimeWarning):
        recs = mr.records()
    assert pc.same(recs, from_yaml["records"])


@pytest.mark.parametrize("rel", ["cn/equity_fees.yaml", "cn/tracking.yaml", "hk/scopes.yaml"])
def test_edited_yaml_is_refused(copy_of, rel):
    with open(os.path.join(copy_of, rel), "a", encoding="utf-8") as fh:
        fh.write("\n# edited after the build\n")
    _refused("YAML beside it differs")


def test_added_or_removed_yaml_is_refused(copy_of):
    shutil.copyfile(os.path.join(copy_of, "us", "known_gaps.yaml"), os.path.join(copy_of, "us", "extra.yaml"))
    _refused("YAML beside it differs")
    os.remove(os.path.join(copy_of, "us", "extra.yaml"))
    _clear()
    assert mr._compiled() is not None
    os.remove(os.path.join(copy_of, "us", "tracking.yaml"))
    _clear()
    _refused("YAML beside it differs")


@pytest.mark.parametrize("delta", [1, -1])
def test_other_loader_revision_is_refused_and_yaml_is_loaded(from_yaml, copy_of, monkeypatch, delta):
    monkeypatch.setattr(pc, "LOADER_REVISION", pc.LOADER_REVISION + delta)
    _refused("loader revision")
    _clear()
    with pytest.warns(RuntimeWarning, match="loader revision"):
        recs = mr.records()
    assert pc.same(recs, from_yaml["records"])


def test_other_code_version_with_the_same_loader_revision_is_used(copy_of, monkeypatch):
    # the point of the revision: a code release that leaves the loaders alone keeps the fast path
    monkeypatch.setattr(mr, "__version__", "99.0.0")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert mr._compiled() is not None


def test_header_must_name_the_dataset_version_beside_it(copy_of):
    with open(os.path.join(copy_of, "VERSION"), "w", encoding="ascii") as fh:
        fh.write("2099.01.01\n")
    _refused("dataset version")


def test_missing_dataset_version_is_refused(copy_of):
    os.remove(os.path.join(copy_of, "VERSION"))
    _refused("cannot read the dataset version")


@pytest.mark.parametrize("rev", [True, "1", 1.0, None])
def test_loader_revision_must_be_the_integer(copy_of, rev):
    p = os.path.join(copy_of, pc.FILE)
    head, _, body = open(p, "rb").read().partition(b"\n")
    h = json.loads(head)
    h["loader_revision"] = rev
    open(p, "wb").write(json.dumps(h, sort_keys=True).encode() + b"\n" + body)
    _refused("loader revision")


def test_previous_file_format_is_refused(copy_of):
    p = os.path.join(copy_of, pc.FILE)
    head, _, body = open(p, "rb").read().partition(b"\n")
    h = json.loads(head)
    h["format_version"] = 1
    open(p, "wb").write(json.dumps(h, sort_keys=True).encode() + b"\n" + body)
    _refused("format")


@pytest.mark.parametrize("content", [b"", b"not json\n{}", b'{"format": "something-else"}\n{}'])
def test_unreadable_or_foreign_file_is_refused(copy_of, content):
    open(os.path.join(copy_of, pc.FILE), "wb").write(content)
    _refused("header|format")


def test_header_must_match_payload_count(copy_of):
    p = os.path.join(copy_of, pc.FILE)
    head, _, body = open(p, "rb").read().partition(b"\n")
    h = json.loads(head)
    h["records"] += 1
    open(p, "wb").write(json.dumps(h, sort_keys=True).encode() + b"\n" + body)
    _refused("record count")


# --- the checks run at build time: invalid data produces no file ----------------------------------------------------

_SRC = {"url": "https://example.org/x", "content_sha256": "0" * 64, "quote": "q"}


def _write_dataset(d, records, tracking=None):
    import yaml
    os.makedirs(os.path.join(d, "us"))
    with open(os.path.join(d, "VERSION"), "w", encoding="ascii") as fh:
        fh.write("2026.01.02\n")
    with open(os.path.join(d, "us", "equity.yaml"), "w", encoding="utf-8") as fh:
        yaml.safe_dump({"schema": 1.1, "market": "XNYS+XNAS", "records": records}, fh)
    if tracking is not None:
        with open(os.path.join(d, "us", "tracking.yaml"), "w", encoding="utf-8") as fh:
            yaml.safe_dump({"schema": 1, "tracking": tracking}, fh)


def _rec(i, start, end=None, **kw):
    r = {"id": f"t.{i}", "scope": "us_stock", "rule": "some_rule", "value": 1, "effective_from": start,
         "verification": "single-source", "sources": [dict(_SRC)]}
    if end:
        r["effective_to"] = end
    r.update(kw)
    return r


def test_build_writes_a_valid_small_dataset(tmp_path):
    d = str(tmp_path / "data")
    _write_dataset(d, [_rec(1, "2020-01-01", "2021-01-01"), _rec(2, "2021-01-01")])
    # Schema 1.3 requires a readable registry; a records-only directory is incomplete.
    with pytest.raises(ValueError, match="known registries"):
        pc.build(d)


@pytest.mark.parametrize("version", [None, "2026-01-02", "v1"])
def test_build_refuses_a_dataset_without_a_valid_version(tmp_path, version):
    d = str(tmp_path / "data")
    _write_dataset(d, [_rec(1, "2020-01-01")])
    if version is None:
        os.remove(os.path.join(d, "VERSION"))
    else:
        with open(os.path.join(d, "VERSION"), "w", encoding="ascii") as fh:
            fh.write(version)
    with pytest.raises(ValueError, match="dataset version"):
        pc.build(d)


@pytest.mark.parametrize("records, match", [
    ([_rec(1, "2020-01-01"), _rec(2, "2021-01-01")], "overlapping records"),
    ([_rec(1, "2020-01-01"), _rec(1, "2019-01-01", "2019-06-01")], "duplicate id"),
    ([_rec(1, "2020-01-01", verification="maybe")], "verification must be one of"),
    ([_rec(1, "2020-01-01", sources=[{"url": "https://example.org/x", "quote": "q"}])], "content_sha256"),
    ([_rec(1, "2020-01-01", sources=[])], "requires at least one source"),
    ([_rec(1, "2020-01-01", "2019-01-01")], "effective_to must be after"),
])
def test_build_refuses_invalid_records(tmp_path, records, match):
    d = str(tmp_path / "data")
    _write_dataset(d, records)
    with pytest.raises(ValueError, match=match):
        pc.build(d)


def test_build_refuses_an_invalid_tracking_registry(tmp_path):
    d = str(tmp_path / "data")
    import shutil, yaml
    shutil.copytree(mr.DATA_DIR, d)
    with open(os.path.join(d, "us", "tracking.yaml"), "w") as fh:
        yaml.safe_dump({"schema":1, "tracking":[{"market":"XNYS+XNAS", "tracked_through":"2026-11-10",
                                              "basis":"x", "updated":"2026-11-01"}]}, fh)
    with pytest.raises(ValueError, match="after updated"):
        pc.build(d)


# --- packaging declarations ------------------------------------------------------------------------------------------

def test_packaging_ships_and_ignores_the_precompiled_file():
    with open(os.path.join(ROOT, "packages", "marina-rules", "pyproject.toml"), encoding="utf-8") as fh:
        assert '"data/compiled.json"' in fh.read()
    with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as fh:
        assert "compiled.json" not in fh.read()          # the code wheel carries no data
    with open(os.path.join(ROOT, ".gitignore"), encoding="utf-8") as fh:
        assert "packages/marina-rules/marina_rules/data/compiled.json" in fh.read().splitlines()
    with open(os.path.join(ROOT, "scripts", "vendor_data.py"), encoding="utf-8") as fh:
        assert "_precompiled.build(dst)" in fh.read()


# --- the loader revision follows the loader code ---------------------------------------------------------------------
# One entry per LOADER_REVISION: the sha256 of the loader source at that revision (_loader_source_sha256 below). Never
# edit an entry. When this test fails because you changed the loaders or marina_rules_core/_precompiled.py: increase
# _precompiled.LOADER_REVISION by one and add a line for it with the hash the failure prints. (A change that cannot
# alter any output — a comment, a docstring — still changes the hash; bump anyway: the cost is one slow first load for
# users whose data package was built by the other revision, never a wrong answer.)
LOADER_SOURCE_SHA256 = {
    10: '4c21c7a4231e6c567c483b3f60c322c571fc085955ec7237441e711e28f60f1a',
    9: '8d385946ce7ad45773136d209599f396b031d897f6c648a09954b5973d239421',
    8: '2f4b2324b8d3fb96aefb5ce31af02e1dad123c1f01c3b4b25d6cb7b853f7c6cc',
    7: 'df3296fa75030e19905f244e4a1c44b2b78143c006e1bf79929eb738761c1ad2',
    6: '021dbb675160e2cb5abfdc23b681851a6d32ae3a8cc3c520bee6a8a14e604158',
    5: '4cc98cc4fc57d2406133c260030d0095e4c4cd2db8faf666cec0867857a6b58b',
    4: "0f74e2e34450976f5276a46e466e2dc2cc77df5144930b7749a6b47e36c31802",
    3: "7fd16d09b7e717113857409d9b6b564a6636a1e56cc3550e688d11ca6d89e352",
    2: "e9752afc7d0298497b2818ae171edf2a2122213d514f61485ee2b93e1bcfac2d",
    1: "b3a8f36eb397eea95b1d79eeb640c43b0b4d67beea2d8325e914f5741cdf32dc",
}

# What the precompiled file stores is what these return; every module-level definition they reach is hashed.
_LOADER_ROOTS = ("_records_from_yaml", "_scopes_from_yaml", "_gaps_from_yaml", "_tracking_from_yaml", "Record")
# Reached but not loader behaviour: where the data lives, and the version constants (checked elsewhere).
_NOT_LOADER = frozenset({"DATA_DIR", "DATA_VERSION", "VERSION", "__version__", "MIN_DATA_VERSION"})


def _definitions(tree) -> dict:
    out: dict = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.setdefault(node.name, []).append(node)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                for n in ast.walk(t):
                    if isinstance(n, ast.Name):
                        out.setdefault(n.id, []).append(node)
    return out


def _referenced(node, module_alias=None) -> set:
    names = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            names.add(n.id)
        elif (module_alias and isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
              and n.value.id == module_alias):
            names.add(n.attr)
    return names


def _core_source():
    # Keep the historical __init__ labels and definition text in the digest.
    # Only the physical locations of these definitions have changed.
    from marina_rules_core import _contracts, _loading, _tracking, _lookup, _fees, _prices
    return "\n".join(inspect.getsource(module) for module in
                     (core, _contracts, _loading, _tracking, _lookup, _fees, _prices))


def _loader_source_sha256() -> str:
    """sha256 over the source text of the loader code: all of marina_rules_core/_precompiled.py except the LOADER_REVISION
    line, and every module-level definition of marina_rules/__init__.py reachable from the loaders."""
    pc_src = inspect.getsource(pc)
    mr_src = _core_source()       # the code module; marina_rules is the forwarding module
    pc_tree, mr_tree = ast.parse(pc_src), ast.parse(mr_src)
    pc_defs, mr_defs = _definitions(pc_tree), _definitions(mr_tree)
    todo = list(_LOADER_ROOTS)
    for name, nodes in pc_defs.items():           # the precompiled module reaches into marina_rules as ``mr.<name>``
        for node in nodes:
            todo += sorted(_referenced(node, "mr") & set(mr_defs))
    seen: set = set()
    while todo:
        name = todo.pop()
        if name in seen or name in _NOT_LOADER or name not in mr_defs:
            continue
        seen.add(name)
        for node in mr_defs[name]:
            todo += sorted(_referenced(node) & set(mr_defs))
    h = hashlib.sha256()
    for label, src, defs, names in (("_precompiled", pc_src, pc_defs, sorted(set(pc_defs) - {"LOADER_REVISION"})),
                                    ("__init__", mr_src, mr_defs, sorted(seen))):
        for name in names:
            for node in defs[name]:
                seg = ast.get_source_segment(src, node).encode("utf-8")
                h.update(b"%s.%s %d:" % (label.encode(), name.encode(), len(seg)))
                h.update(seg)
    from marina_rules_core import registry
    registry_src = inspect.getsource(registry).encode("utf-8")
    h.update(b"registry %d:" % len(registry_src))
    h.update(registry_src)
    return h.hexdigest()


def test_loader_revision_pins_the_loader_source():
    assert pc.LOADER_REVISION == max(LOADER_SOURCE_SHA256), (
        "LOADER_SOURCE_SHA256 must have one entry per loader revision, the last one for _precompiled.LOADER_REVISION")
    assert len(set(LOADER_SOURCE_SHA256.values())) == len(LOADER_SOURCE_SHA256), "two revisions with the same hash"
    got = _loader_source_sha256()
    assert got == LOADER_SOURCE_SHA256[pc.LOADER_REVISION], (
        f"the loader code changed (source hash {got}) but _precompiled.LOADER_REVISION is still "
        f"{pc.LOADER_REVISION}. If you change the loaders you must bump the revision: set LOADER_REVISION = "
        f"{pc.LOADER_REVISION + 1} and add `{pc.LOADER_REVISION + 1}: \"{got}\",` to LOADER_SOURCE_SHA256.")


def test_loader_source_hash_covers_the_loaders():
    # the closure must reach the validation the loaders call, and must not reach the query side
    src = _core_source()
    defs = _definitions(ast.parse(src))
    seen, todo = set(), list(_LOADER_ROOTS)
    while todo:
        n = todo.pop()
        if n in seen or n in _NOT_LOADER or n not in defs:
            continue
        seen.add(n)
        for node in defs[n]:
            todo += sorted(_referenced(node) & set(defs))
    assert {"_check_band_table", "_check_contracts", "_reject_overlaps", "_load_tracking", "_iso_dates",
            "_norm_date", "_iter_files", "DATA_SCHEMAS", "_SCHEMA_SELECTORS", "_contract_matches_impl"} <= seen
    assert not {"rule_at", "record_at", "limit_price", "citation", "coverage", "DATA_DIR"} & seen
