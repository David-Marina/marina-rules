"""Does the code here answer as the last released code did, on the same data? Run before a release of the code.

    python scripts/compare_contract.py core-v1.2.0 [--json]

Takes the code of the given tag from git, and compares it with the code in this checkout, each in its own process and
both reading this checkout's data/:

  schema     the JSON Schema of a decision (texts of descriptions apart)
  signatures every public name (marina_rules.__all__ and marina_rules.contract's functions) and its parameters
  answers    the complete answer or refusal (exception type and fields, not the message) to every query of the
             conformance vectors, with and without a market, and to fee, coverage and tracking questions for each scope,
             and the checker's report on the two example fill logs (not the adapters, the MCP server or diff)

Only additions are compatible: a new public name, and a new optional parameter after the existing ones. Anything else
is printed and the exit code is 1: decide whether it is a correction the CHANGELOG must explain or needs a new major
version, before the release. If the old code cannot read the data, nothing can be compared and the exit code is 1 too.
Exit 2: usage.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

# Runs under the old and the new code alike: it may use only names both have.
PROBE = r'''
import glob, inspect, json, sys, warnings
warnings.simplefilter("ignore")
import marina_rules as mr
from marina_rules import contract
root = sys.argv[1]

def plain(x):
    if isinstance(x, dict): return {str(k): plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)): return [plain(v) for v in x]
    if isinstance(x, (str, int, float, bool)) or x is None: return x
    if hasattr(x, "__dataclass_fields__"): return {k: plain(getattr(x, k)) for k in x.__dataclass_fields__}
    return repr(x)

def ask(fn, *a, **k):
    try:
        got = plain(fn(*a, **k))
    except Exception as exc:
        keep = ("reason_code", "missing_markets", "answered_markets", "values")
        return {"raises": [c.__name__ for c in type(exc).__mro__ if c not in (object, BaseException, Exception)],
                **{f: plain(getattr(exc, f)) for f in keep if hasattr(exc, f)}}
    if isinstance(got, dict):
        for k in ("reason", "citation"):      # wording, and the line that names the two versions being compared
            got.pop(k, None)
    return got

def schema(x):
    if isinstance(x, dict): return {k: schema(v) for k, v in x.items() if k != "description" or not isinstance(v, str)}
    if isinstance(x, list): return [schema(v) for v in x]
    return x

names = {}
for owner, mod, every in (("marina_rules", mr, mr.__all__),
                          ("marina_rules.contract", contract, ["resolve", "capabilities", "contract_schema"])):
    for n in every:
        v = getattr(mod, n)
        names[owner + "." + n] = None
        if inspect.isfunction(inspect.unwrap(v)) if callable(v) else False:
            names[owner + "." + n] = [[p.name, str(p.kind), p.default is not p.empty, repr(p.default)]
                                      for p in inspect.signature(v).parameters.values()]
answers = {}
def add(label, fn, *a, **k):
    answers[label + json.dumps([a, k], sort_keys=True, ensure_ascii=False, default=repr)] = ask(fn, *a, **k)

for path in sorted(glob.glob(root + "/conformance/vectors/*.json")):
    for vec in json.load(open(path, encoding="utf-8")):
        q = vec["query"]
        opt = {k: q[k] for k in ("as_of", "require_tracked") if k in q}
        for market in {q.get("market"), None}:
            if "prev_close" in q:
                add("limit_price", mr.limit_price, q["prev_close"], q["scope"], q["trade_date"], market, **opt)
            else:
                add("resolve", contract.resolve, q["rule"], q["trade_date"], q["scope"], market, q.get("context"),
                    q.get("min_verification", "single-source"), **opt)
                add("record_at", mr.record_at, q["rule"], q["trade_date"], q["scope"], market)
for side in ("buy", "sell"):
    for day in ("1995-06-01", "2008-09-19", "2012-06-01", "2015-08-01", "2023-08-28", "2026-12-01"):
        for market in ("XSHG", "XSHE", "BJSE", "XSHG+XSHE", None):
            add("fees", mr.statutory_fee_components, 86420, side, day, market)
            add("floor", mr.statutory_fee_floor, 86420, side, day, market)
for prefix in ("cn", "hk", "us"):
    add("scopes", mr.scopes, prefix)
    add("tracking", mr.tracking_registry, prefix)
    for scope in mr.scopes(prefix):
        rules = ask(mr.rules_for, scope)
        answers["rules_for " + scope] = rules
        seen = sorted({(r.market, r.rule) for r in mr.records() if r.scope == scope})
        for market, rule in seen:
            add("coverage", mr.coverage, market, scope, [rule], "2015-01-01", "2027-01-01")
            add("tracked", mr.tracked_through, market, scope)
# the checker's whole report on the example logs, stamp included: both sides under one code version, which a stamp names
import contextlib, io
from marina_rules import check
check.__version__ = "0.0.0"
for name in ("fills_ok.csv", "fills_bad.csv"):
    for options in ([], ["--no-tick"], ["--assume-seasoned"]):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = check.main([root + "/examples/" + name] + options)
        text = out.getvalue().replace("marina-rules-core@" + mr.__version__, "marina-rules-core@0.0.0")
        answers["check " + " ".join([name] + options)] = [code] + text.splitlines()
print(json.dumps({"code": mr.__version__, "data": mr.VERSION, "schema": schema(contract.contract_schema()),
                  "names": names, "answers": answers}))
'''


def export_code(ref: str, where: str) -> None:
    got = subprocess.run(["git", "-C", ROOT, "archive", ref, "src", "pyproject.toml"], capture_output=True)
    if got.returncode:
        raise SystemExit(f"cannot read {ref}: {got.stderr.decode(errors='replace').strip()}")
    with tarfile.open(fileobj=io.BytesIO(got.stdout)) as tar:
        for member in tar.getmembers():
            if member.isfile():
                path = os.path.join(where, *member.name.split("/"))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as fh:
                    fh.write(tar.extractfile(member).read())


def probe(code_root: str) -> dict:
    env = dict(os.environ, PYTHONPATH=os.path.join(code_root, "src"), PYTHONDONTWRITEBYTECODE="1")
    got = subprocess.run([sys.executable, "-c", PROBE, ROOT], capture_output=True, text=True, env=env, cwd=code_root)
    if got.returncode:
        return {"error": (got.stderr.strip().splitlines() or ["no output"])[-1]}
    return json.loads(got.stdout)


def _walk(a, b, path=""):
    """(path, old, new) of every difference between two JSON values."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                yield f"{path}/{k}", a.get(k, "<absent>"), b.get(k, "<absent>")
            else:
                yield from _walk(a[k], b[k], f"{path}/{k}")
    elif a != b:
        yield path, a, b


def compare(old: dict, new: dict) -> dict:
    """{'incompatible': [...], 'added': [...]} of two probe results."""
    bad, added = [], []
    for side, got in (("old", old), ("new", new)):
        if "error" in got:
            bad.append(f"the {side} code does not run on this data, nothing was compared: {got['error']}")
    if bad:
        return {"incompatible": bad, "added": added}
    if old["data"] != new["data"]:
        bad.append(f"the two sides read different data: {old['data']} and {new['data']}")
    bad += [f"schema {p or '/'}: {json.dumps(a)} → {json.dumps(b)}" for p, a, b in _walk(old["schema"], new["schema"])]
    for name, before in old["names"].items():
        if name not in new["names"]:
            bad.append(f"public name gone: {name}")
            continue
        after = new["names"][name]
        if before == after:
            continue
        extra = after[len(before):] if before is not None and after is not None else None
        if extra and after[:len(before)] == before and all(p[2] for p in extra):
            added.append(f"{name}: optional parameter(s) {', '.join(p[0] for p in extra)}")
        else:
            bad.append(f"signature of {name}: {before} → {after}")
    added += [f"public name {n}" for n in new["names"] if n not in old["names"]]
    for q in sorted(set(old["answers"]) | set(new["answers"])):
        for p, a, b in _walk(old["answers"].get(q, "<not asked>"), new["answers"].get(q, "<not asked>")):
            bad.append(f"answer {q} {p or '/'}: {json.dumps(a, ensure_ascii=False)} → {json.dumps(b, ensure_ascii=False)}")
    return {"incompatible": bad, "added": added}


def main(argv: list) -> int:
    as_json = "--json" in argv
    refs = [a for a in argv if a != "--json"]
    if len(refs) != 1 or refs[0].startswith("-"):
        print(__doc__.strip())
        return 0 if refs in (["-h"], ["--help"]) else 2
    with tempfile.TemporaryDirectory(prefix="marina-contract-") as tmp:
        export_code(refs[0], tmp)
        os.symlink(os.path.join(ROOT, "data"), os.path.join(tmp, "data"))
        old = probe(tmp)
    new = probe(ROOT)
    out = compare(old, new)
    out["old"], out["new"] = ({k: side.get(k) for k in ("code", "data")} for side in (old, new))
    out["answers_compared"] = len(old.get("answers", ()))
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print(f"{refs[0]} (code {old.get('code')}) against this checkout (code {new.get('code')}), data {new.get('data')}: "
              f"{out['answers_compared']} answers, schema and public names")
        for text in out["added"]:
            print("  added:", text)
        for text in out["incompatible"][:50]:
            print("  DIFFERS:", text[:400])
        if len(out["incompatible"]) > 50:
            print(f"  … {len(out['incompatible']) - 50} more (--json lists all)")
        print("compatible" if not out["incompatible"] else
              f"{len(out['incompatible'])} difference(s): decide before the release whether each is a correction the "
              "CHANGELOG explains or needs a new major version")
    return 1 if out["incompatible"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
