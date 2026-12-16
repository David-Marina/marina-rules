"""diff_rules — what changed between two Marina versions, and whether a backtest must be re-run.

    python -m marina_rules.diff 2026.10.26.4 2026.10.26.5 [--json] [--rule price_limit_pct] [--scope st_main]

A version is a git ref (tag / commit) of this repository or a directory containing ``data/``.
Records are compared by id; ids that disappeared but match an old record on
(market, scope, rule, value, unit, dates, contracts, verification, publication) are reported as renames rather than remove+add.

Every change carries a ``kind`` that answers the only question a backtester has:

  regime_change    a new interval was appended for an existing (market, scope, rule) — the rule
                   itself changed on ``effective_from``. Re-run anything that touches that interval.
  correction       an existing record's value / dates were edited, or history was re-cut — Marina
                   was wrong about the past. Re-run everything that touched the affected interval
                   under the OLD version; those results were computed with a wrong rule.
  coverage_added   a (market, scope, rule) that did not exist before. Nothing to re-run unless you
                   were substituting something for the missing rule — in which case, everything.
  rename           same fact and scope, new id. Update code, not results.
  removed          record gone with no match. Treat as correction until explained.
  bookkeeping      retained summary key for compatibility; queries reject overlaps, so closing a record
                   onto an existing successor is a correction of the overlap.
  metadata         notes / sources / recorded_at only. Publication and verification have their own kinds.

``layers`` says which layers were compared (records, registry, tracking, core_behaviour) and
``needs_review`` lists those that were not, or not completely: the code's own behaviour never is.

Both versions are pinned by their dataset digest (same function as ``citation()``); keep both in
the report. Marina does not compute P&L impact; that is the caller's job and the point of the
``affected_interval``.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys

import yaml

# Record identity / evidence are reported in changes, not part of the behavioural answer.
VALUE_FIELDS = ("market", "scope", "rule", "value", "unit", "effective_from", "effective_to", "contracts")
META_FIELDS = ("verification", "notes", "published_at", "recorded_at", "sources")


def _norm(v):
    from . import _iso_dates
    return _iso_dates(v)


def _git(ref, repo, *args):
    tried = os.path.abspath(os.fspath(repo) if repo is not None else os.getcwd())
    remedy = (f"{ref!r} was not an existing directory either; tried repository {tried}. "
              "Use --repo PATH (Python: repo=PATH), or pass two data directories")
    try:
        result = subprocess.run(["git", "-C", tried, *args], capture_output=True)
    except OSError as exc:
        raise ValueError(f"{remedy}: {exc}") from exc
    if result.returncode:
        raise ValueError(f"{remedy}: {result.stderr.decode('utf-8', errors='replace').strip()}")
    return result.stdout


def _files_from_git(ref, repo=None):
    from . import _is_digest_path, TRACKING_FILE
    root = _git(ref, repo, "rev-parse", "--show-toplevel").decode().strip()
    commit = _git(ref, root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
    paths = _git(ref, root, "ls-tree", "-r", "--name-only", commit, "data/", "pyproject.toml").decode().splitlines()
    return {p[5:] if p.startswith('data/') else p: _git(ref, root, "show", f"{commit}:{p}")
            for p in paths if _is_digest_path(p) or os.path.basename(p) == TRACKING_FILE
            or p in ("data/VERSION", "data/SCHEMA", "data/MIN_CODE_VERSION", "pyproject.toml")}


def _files_from_dir(path):
    # The digest's file iterator is the source of the comparison inventory.
    from . import _iter_files, TRACKING_FILE
    data = os.path.join(path, "data") if os.path.isdir(os.path.join(path, "data")) else path
    paths = set(_iter_files(data))
    paths.update(os.path.join(root, TRACKING_FILE) for root, _, names in os.walk(data) if TRACKING_FILE in names)
    paths.update(os.path.join(data, name) for name in ("VERSION", "SCHEMA", "MIN_CODE_VERSION") if os.path.isfile(os.path.join(data, name)))
    try:
        return {os.path.relpath(p, data): open(p, "rb").read() for p in sorted(paths)}
    except OSError as exc:
        raise ValueError(f"cannot read input {path}: {exc}") from exc


# These historical file grammars are documented in docs/history/CHANGELOG-through-2026.11.02.md.
DOCUMENTS = {
    "scopes.yaml": ("scope_constraints", "scopes", dict, {"schema", "market", "scopes", "context_keys", "adapter_output_fields"}),
    "known_gaps.yaml": ("gaps", "gaps", list, {"schema", "gaps"}),
    "markets.yaml": ("exchanges", "markets", dict, {"schema", "markets", "selection"}),
    "rules.yaml": ("rule_registry", "rules", dict, {"schema", "rules"}),
    "code_allocation.yaml": ("code_allocation", "allocation", list, {"schema", "allocation"}),
    "tracking.yaml": ("tracking", "tracking", list, {"schema", "tracking"}),
}


def _document(rel, content):
    from . import _RECORD_SCHEMAS, registry
    try:
        doc = _norm(yaml.load(content, Loader=registry.UniqueKeyLoader))
    except (yaml.YAMLError, UnicodeError, ValueError, TypeError) as exc:
        raise ValueError(f"{rel}: cannot read YAML: {exc}") from exc
    if not isinstance(doc, dict):
        raise ValueError(f"{rel}: expected a known YAML mapping")
    name = os.path.basename(rel)
    if name in DOCUMENTS:
        kind, field, typ, allowed = DOCUMENTS[name]
        if not isinstance(doc.get(field), typ) or set(doc) - allowed:
            raise ValueError(f"{rel}: invalid {kind} file or unknown fields")
        if kind == "tracking":
            schemas = (1,)
        elif kind in ("exchanges", "rule_registry", "code_allocation"):
            schemas = (1.3,)
        elif kind in ("scope_constraints", "gaps"):
            schemas = _RECORD_SCHEMAS
        else:
            raise ValueError(f"{rel}: unhandled document kind {kind}")
    elif "records" in doc:
        kind, schemas = "records", _RECORD_SCHEMAS
        if not isinstance(doc["records"], list) or set(doc) - {"schema", "market", "asset_class", "records"}:
            raise ValueError(f"{rel}: invalid records file or unknown fields")
    else:
        raise ValueError(f"{rel}: no comparison rule for this file kind")
    if isinstance(doc.get("schema"), bool) or doc.get("schema") not in schemas:
        raise ValueError(f"{rel}: unsupported or missing schema {doc.get('schema')!r}")
    if kind == "scope_constraints" and doc["schema"] != 1.3:
        if set(doc) - {"schema", "market", "scopes"}:
            raise ValueError(f"{rel}: context keys and adapter fields require schema 1.3")
        for scope_name, spec in doc["scopes"].items():
            if not isinstance(spec, dict) or set(spec) - {"description", "requires", "asserts", "rule_asserts", "excludes"}:
                raise ValueError(f"{rel}: unknown historical scope grammar for {scope_name}")
    if doc["schema"] == 1.3 and name in registry.DOCUMENT_SCHEMAS:
        registry.check_top_keys(rel, doc)
    if kind == "tracking":
        from . import _TRACKING_KEYS, _strict_date
        for i, entry in enumerate(doc['tracking']):
            where = f'{rel}: entry #{i}'
            if not isinstance(entry, dict) or set(entry) - _TRACKING_KEYS or not {
                    'market', 'tracked_through', 'basis', 'updated'} <= set(entry):
                raise ValueError(f'{where}: needs market, tracked_through, basis, updated (optional scopes) and no other key')
            for field in ('market', 'basis'):
                if not isinstance(entry[field], str) or not entry[field].strip():
                    raise ValueError(f'{where}: {field} must be a non-empty string')
            for field in ('tracked_through', 'updated'):
                entry[field] = _strict_date(entry[field], f'{where}: {field}')
            if entry['tracked_through'] > entry['updated']:
                raise ValueError(f'{where}: tracked_through is after updated')
            scopes = entry.get('scopes')
            if scopes is not None and (not isinstance(scopes, list) or not scopes or
                    any(not isinstance(v, str) or not v for v in scopes)):
                raise ValueError(f'{where}: scopes must be a non-empty list of scope names')
    elif kind == "gaps":
        for row in doc['gaps']:
            if not isinstance(row, dict) or not isinstance(row.get('gap_id'), str) or not row['gap_id']:
                raise ValueError(f'{rel}: gap entry needs gap_id')
            for field, value in (row.get('interval') or {}).items():
                if value is not None:
                    from . import _strict_date
                    _strict_date(value, f'{rel}: interval.{field}')
    return kind, doc


def _legacy_release_version(content):
    """Read the two flat string fields of the published pre-split project metadata.

    Keep this reader Python 3.9 compatible, without requiring a TOML dependency.
    Other sections (in particular tool metadata) are never release evidence.
    """
    project, fields = False, {}
    for line in content.decode('utf-8').splitlines():
        if line.lstrip().startswith('['):
            project = re.fullmatch(r'\s*\[project\]\s*(?:#.*)?', line) is not None
        elif project:
            match = re.fullmatch(r'''\s*(name|version)\s*=\s*(["'])([^"'\\]*)\2\s*(?:#.*)?''', line)
            if match:
                fields[match[1]] = match[3]
    return fields.get('version') if fields.get('name') == 'marina-rules' else None


def _release_date_from_version(version):
    """Admit release metadata from either supported layout through one reader."""
    from datetime import date
    from . import _version_key
    return date(*_version_key(version)[:3]).isoformat()


def load_version(ref, *, repo=None):
    from . import TRACKING_FILE
    ref = os.fspath(ref)
    is_directory = os.path.isdir(ref)
    files = _files_from_dir(ref) if is_directory else _files_from_git(ref, repo)
    h, tracking_hash = hashlib.sha256(), hashlib.sha256()
    recs, documents, schemas = {}, {}, set()
    release_date, manifest, min_code_version = None, None, None
    if not is_directory and 'VERSION' not in files and 'pyproject.toml' in files:
        version = _legacy_release_version(files['pyproject.toml'])
        if version is not None:
            try:
                release_date = _release_date_from_version(version)
            except ValueError as exc:
                raise ValueError(f'pyproject.toml: {exc}') from exc
    for rel, content in sorted(files.items()):
        if rel == 'pyproject.toml':
            continue  # Release evidence only: never part of documents or either digest.
        if rel == "VERSION":
            try:
                release_date = _release_date_from_version(content.decode('ascii').strip())
            except ValueError as exc:
                raise ValueError(f'VERSION: {exc}') from exc
            continue
        if rel == "SCHEMA":
            from . import _RECORD_SCHEMAS
            try:
                manifest = content.decode('ascii').strip()
            except UnicodeError as exc:
                raise ValueError(f'SCHEMA: {exc}') from exc
            if manifest not in {str(v) for v in _RECORD_SCHEMAS}:
                raise ValueError(f'SCHEMA: unsupported manifest {manifest!r}')
            continue
        if rel == "MIN_CODE_VERSION":
            min_code_version = content.decode("ascii", errors="replace").strip()
            if not re.fullmatch(r"\d+\.\d+\.\d+", min_code_version):
                raise ValueError(f"MIN_CODE_VERSION: not X.Y.Z: {min_code_version!r}")
            continue  # compatibility metadata: in neither digest
        digest = tracking_hash if os.path.basename(rel) == TRACKING_FILE else h
        digest.update(rel.encode()); digest.update(content)
        kind, doc = _document(rel, content)
        schemas.add(doc["schema"])
        if kind != "records":
            documents[rel] = (kind, doc)
            continue
        for r in doc["records"]:
            if not isinstance(r, dict):
                raise ValueError(f"{rel}: record must be a mapping")
            required = {"id", "scope", "rule", "value", "effective_from", "verification"}
            allowed = set(VALUE_FIELDS + META_FIELDS) | {"id"}
            if required - set(r) or set(r) - allowed:
                raise ValueError(f"{rel}: missing or unknown record fields: {sorted((required-set(r)) | (set(r)-allowed))}")
            if not isinstance(r["id"], str) or not r["id"]:
                raise ValueError(f"{rel}: invalid record id")
            if r.get("unit") is not None and not isinstance(r["unit"], str):
                raise ValueError(f"{rel}: invalid unit")
            if r.get("contracts") is not None:
                from . import _check_contracts
                if doc["schema"] != 1.2:
                    raise ValueError(f"{rel}: contracts need schema 1.2")
                _check_contracts(r["contracts"], r["scope"], rel)
            if r["id"] in recs:
                raise ValueError(f"{rel}: duplicate record id {r['id']}")
            rec = {k: r.get(k) for k in VALUE_FIELDS + META_FIELDS}
            rec["market"] = r.get("market", doc.get("market"))
            for field in ("market", "scope", "rule"):
                if not isinstance(rec[field], str) or not rec[field]:
                    raise ValueError(f"{rel}: invalid {field}")
            from datetime import date
            for field in ("effective_from", "effective_to", "published_at", "recorded_at"):
                v = rec[field]
                try:
                    if v is not None:
                        if date.fromisoformat(v).isoformat() != v: raise ValueError(v)
                    elif field == "effective_from": raise ValueError("missing start")
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"{rel}: invalid {field}: {v!r}") from exc
            if rec["effective_to"] is not None and rec["effective_to"] <= rec["effective_from"]:
                raise ValueError(f"{rel}: empty or reversed interval")
            if not isinstance(rec["verification"], str) or rec["verification"] not in ("verified", "single-source", "unverified"):
                raise ValueError(f"{rel}: unknown verification {rec['verification']!r}")
            try:
                json.dumps(rec, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{rel}: record is not finite JSON data: {exc}") from exc
            sources = r.get("sources", [])
            if not isinstance(sources, list) or any(not isinstance(x, dict) or not isinstance(x.get("url"), str) for x in sources):
                raise ValueError(f"{rel}: invalid sources")
            rec["sources"] = tuple(sorted(x["url"] for x in sources))
            if rec["notes"] is not None and not isinstance(rec["notes"], str):
                raise ValueError(f"{rel}: invalid notes")
            rec["notes"] = (rec["notes"] or "").strip()
            rec["file"] = rel
            recs[r["id"]] = rec
    tracking_paths = {path for path, (kind, _) in documents.items() if kind == 'tracking'}
    if tracking_paths:
        required_tracking = {os.path.join(os.path.dirname(path), TRACKING_FILE)
                             for path, (kind, _) in documents.items() if kind == 'scope_constraints'}
        required_tracking.update(prefix + '/' + TRACKING_FILE
                                 for kind, doc in documents.values() if kind == 'exchanges'
                                 for prefix in {row['registry'] for row in doc['markets'].values()})
        missing = required_tracking - tracking_paths
        if missing:
            raise ValueError(f'{sorted(missing)[0]}: unreadable registry (required tracking file missing)')
    if not recs:
        raise ValueError(f"no rule records found under {ref}")
    return {"ref": ref, "digest": h.hexdigest(), "tracking_digest": tracking_hash.hexdigest(),
            "records": recs, "documents": documents, "release_date": release_date,
            "min_code_version": min_code_version,
            "schema": manifest if manifest is not None else str(max(schemas))}


def _answer_at_verification(rows, day):
    hits = [r for r in rows if r["effective_from"] <= day and
            (r["effective_to"] is None or day < r["effective_to"])]
    if not hits:
        return ("missing",)
    if any(r["contracts"] is not None for r in hits):
        # Selector changes can alter answers for any contract; compare every declared branch.
        return ("contracts", sorted(json.dumps({k:r[k] for k in
                ("value", "unit", "verification", "contracts", "published_at")}, sort_keys=True) for r in hits))
    if len(hits) > 1:
        return ("conflict",)
    if len(hits) == 1:
        r = hits[0]
        return ("answer", r["value"], r["unit"], r["verification"], r["published_at"])
    raise AssertionError("unclassified answer")


def _answer(rows, day):
    # Query callers can opt out of unverified records; compare both admission policies.
    return (_answer_at_verification(rows, day),
            _answer_at_verification([r for r in rows if r["verification"] != "unverified"], day))


def _reruns(old, new, rule, scope):
    out = []
    keys = sorted({_key(r) for r in list(old.values()) + list(new.values())})
    for key in keys:
        if (rule and rule != key[2]) or (scope is not None and not scope.matches(key)):
            continue
        a, b = ([r for r in version.values() if _key(r) == key] for version in (old, new))
        points = sorted({r[f] for r in a+b for f in ("effective_from", "effective_to") if r[f] is not None})
        for i, start in enumerate(points):
            end = points[i+1] if i+1 < len(points) else None
            if _answer(a, start) == _answer(b, start):
                continue
            if out and tuple(out[-1]["key"]) == key and out[-1]["to"] == start:
                out[-1]["to"] = end
            else:
                out.append({"key": list(key), "from": start, "to": end})
    return out


def _declared_scopes(version, prefix=None):
    """Query scopes include aliases/routing scopes that store no records of their own."""
    for path, (kind, doc) in version["documents"].items():
        if kind != "scope_constraints" or (prefix is not None and not path.startswith(prefix + '/')):
            continue
        for name, spec in doc["scopes"].items():
            if "markets" in spec:
                markets = spec["markets"]
            elif doc.get("market"):
                markets = doc["market"].split('+')
            else:
                markets = sorted({m for r in version["records"].values()
                                  if prefix is None or r["file"].startswith(prefix + '/')
                                  for m in r["market"].split('+')})
            for market in markets:
                yield market, name


def _sort_key(key):
    return tuple(v or "" for v in key)


def _next_day(day):
    from datetime import date, timedelta
    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()


def _merge_intervals(items):
    result = []
    for item in sorted(items, key=lambda x: (_sort_key(x['key']), x['from'] or '')):
        if result and result[-1]['key'] == item['key'] and (
                result[-1]['to'] is None or item['from'] is None or item['from'] <= result[-1]['to']):
            end = result[-1]['to']
            result[-1]['to'] = None if end is None or item['to'] is None else max(end, item['to'])
        else:
            result.append(dict(item))
    return result


def _tracking_map(version):
    result = {}
    for path, (kind, doc) in version['documents'].items():
        if kind != 'tracking':
            continue
        prefix = path.split('/')[0] if '/' in path else None
        names = {s for _, s in _declared_scopes(version, prefix)} | {r['scope'] for r in version['records'].values()}
        for entry in doc['tracking']:
            if not isinstance(entry, dict) or not {'market', 'tracked_through'} <= set(entry):
                raise ValueError(f'{path}: invalid tracking entry')
            scopes = [None]
            if entry.get('scopes') is not None:
                scopes = set()
                for pattern in entry['scopes']:
                    hits = {s for s in names if s.startswith(pattern[:-1])} if pattern.endswith('*') else {pattern}
                    if not hits:
                        raise ValueError(f'{path}: unmatched tracking scope {pattern}')
                    scopes.update(hits)
            for market in entry['market'].split('+'):
                for scope in scopes:
                    key = (market, scope)
                    if key in result:
                        raise ValueError(f'{path}: duplicate tracking entry {key}')
                    result[key] = entry
    return result


def _tracking_spans(old, new, maps, market, name, scope):
    rows = [r for v in (old, new) for r in v['records'].values()
            if market in r['market'].split('+') and (name is None or r['scope'] == name)
            and (scope is None or scope.matches(_key(r)))]
    points = {r[f] for r in rows for f in ('effective_from', 'effective_to') if r[f]}
    points.update(_next_day(e['tracked_through']) for entries in maps for e in entries.values())
    points.update(_next_day(v['release_date']) for v in (old, new) if v['release_date'])
    spans = []
    points = sorted(points)
    for i, start in enumerate(points):
        end = points[i+1] if i+1 < len(points) else None
        changed = False
        for r in rows:
            if not (r['effective_from'] <= start and (r['effective_to'] is None or start < r['effective_to'])):
                continue
            states = []
            for v, entries in zip((old, new), maps):
                entry = entries.get((market, r['scope']), entries.get((market, None)))
                if entry is not None:
                    states.append('tracked' if start > entry['tracked_through'] else None)
                elif r['effective_to'] is None:
                    states.append('untracked')
                elif v['release_date'] is not None:
                    states.append('untracked' if start > v['release_date'] else None)
                else:
                    return None
            changed |= states[0] != states[1]
        if changed:
            if spans and spans[-1]['to'] == start:
                spans[-1]['to'] = end
            else:
                spans.append({'from': start, 'to': end})
    return spans


def _subtract_spans(spans, removed):
    result = []
    for span in spans:
        pieces = [span]
        for cut in removed:
            remaining = []
            for piece in pieces:
                lo, hi = piece['from'], piece['to']
                if (hi is not None and hi <= cut['from']) or (cut['to'] is not None and cut['to'] <= lo):
                    remaining.append(piece)
                    continue
                if lo < cut['from']:
                    remaining.append({'from': lo, 'to': cut['from']})
                if cut['to'] is not None and (hi is None or cut['to'] < hi):
                    remaining.append({'from': cut['to'], 'to': hi})
            pieces = remaining
        result.extend(pieces)
    return result


def _tracking_changes(old, new, scope):
    if not all(any(kind == 'tracking' for kind, _ in v['documents'].values()) for v in (old, new)):
        return []  # Arrival/removal of the registry kind is a schema migration.
    maps = [_tracking_map(v) for v in (old, new)]
    out = []
    entry_keys = set(maps[0]) | set(maps[1])
    release_keys = set()
    if old['release_date'] != new['release_date']:
        release_keys = {(market, r['scope']) for v in (old, new) for r in v['records'].values()
                        if r['effective_to'] is not None for market in r['market'].split('+')
                        if (market, r['scope']) not in maps[1] and (market, None) not in maps[1]}
    release_spans = {key: _tracking_spans(old, new, [maps[1], maps[1]], *key, scope)
                     for key in release_keys}
    # Attribute only actual changes: a tracking edit can cancel a release-only effect.
    for key, spans in release_spans.items():
        actual = _tracking_spans(old, new, maps, *key, scope)
        if spans is not None and actual is not None:
            release_spans[key] = _subtract_spans(spans, _subtract_spans(spans, actual))
    candidates = [(key, 'tracking_entry') for key in sorted(entry_keys, key=_sort_key)]
    candidates += [(key, 'release_date') for key in sorted(release_keys, key=_sort_key)]
    for key, cause in candidates:
        market, name = key
        if scope is not None and name is not None and not scope.matches((market, name, None)):
            continue
        before, after = (m.get(key) for m in maps)
        if cause == 'tracking_entry' and before == after:
            continue
        if cause == 'release_date':
            before = after = maps[1].get(key, maps[1].get((market, None)))
        a, b = (e['tracked_through'] if e else None for e in (before, after))
        if cause == 'release_date':
            spans = release_spans[key]
        elif a is not None and b is not None:
            spans = [{'from': _next_day(min(a, b)), 'to': _next_day(max(a, b))}] if a != b else []
        else:
            spans = _tracking_spans(old, new, maps, market, name, scope)
        if cause == 'tracking_entry' and spans is not None and release_spans.get(key) is not None:
            spans = _subtract_spans(spans, release_spans[key])
        if spans == []:
            continue
        out.append(dict(market=market, scope=name, cause=cause,
                        **{'from': spans[0]['from'] if spans else None, 'to': spans[-1]['to'] if spans else None},
                        old_tracked_through=a, new_tracked_through=b, intervals=spans))
        if spans is None:
            out[-1]['note'] = 'release date unknown for one input; affected dates of closed records cannot be bounded'
    return out


def _entry_map(doc, kind):
    if doc is None:
        return {}
    if kind in ('scope_constraints', 'exchanges', 'rule_registry'):
        field = {'scope_constraints': 'scopes', 'exchanges': 'markets', 'rule_registry': 'rules'}[kind]
        return doc[field]
    if kind in ('gaps', 'code_allocation'):
        field = {'gaps': 'gaps', 'code_allocation': 'allocation'}[kind]
        result = {}
        for row in doc[field]:
            # Allocation has no id. Match by its declared selector and dates;
            # changed selectors/dates are a removal plus an addition.
            key = row['gap_id'] if kind == 'gaps' else json.dumps(
                [row[k] for k in ('prefix', 'from', 'to')], separators=(',', ':'))
            if key in result:
                raise ValueError(f'duplicate {kind} entry {key}')
            result[key] = row
        return result
    raise ValueError(f'no entry comparison for {kind}')


def _scope_markets(versions, name, spec, doc):
    if 'markets' in spec:
        return spec['markets']
    markets = sorted({m for version in versions for r in version['records'].values()
                      if r['scope'] == name for m in r['market'].split('+')})
    if markets:
        return markets
    return doc['market'].split('+') if doc.get('market') else []


def _constraint_span(before, after):
    """Only changed dated assertions can bound a constraint-only edit.

    Changes to routing, required context or any undated assertion apply on all
    dates. An empty list is an explicit absence of that assertion.
    """
    if before is None or after is None:
        return None
    if {k:v for k,v in before.items() if k != 'asserts'} != {k:v for k,v in after.items() if k != 'asserts'}:
        return None
    a, b = before.get('asserts', {}), after.get('asserts', {})
    spans = []
    for name in set(a) | set(b):
        if a.get(name) == b.get(name):
            continue
        for spec in (a.get(name, []), b.get(name, [])):
            clauses = spec if isinstance(spec, list) else [spec]
            for clause in clauses:
                if not isinstance(clause, dict) or not (clause.get('from') or clause.get('to')):
                    return None
                spans.append({'from': clause.get('from'), 'to': clause.get('to')})
    if not spans:
        return None
    return {'from': None if any(iv['from'] is None for iv in spans) else min(iv['from'] for iv in spans),
            'to': None if any(iv['to'] is None for iv in spans) else max(iv['to'] for iv in spans)}


def _document_changes(old, new, rule, scope):
    changes, all_dates, intervals = [], [], []
    added = sorted(path for path in new['documents'] if path not in old['documents']
                   and new['documents'][path][0] not in {k for k, _ in old['documents'].values()})
    removed = sorted(path for path, (kind, _) in old['documents'].items() if kind == 'tracking'
                     and not any(k == 'tracking' for k, _ in new['documents'].values()))
    migration = None
    if added or removed:
        migration = dict(from_schema=old['schema'], to_schema=new['schema'], files_added=added,
                         registry_answers_compared=False,
                         message='the comparison of registry files starts with the newer version; record-level changes are complete')
        if removed:
            migration['files_removed'] = removed
            migration['message'] = ('tracking registry kind removed; entry-level tracking comparison is unavailable; '
                                    'record-level changes are complete')

    def emit(path, kind, identity, a, b, keys, span=None, rerun=True):
        keys = sorted(set(keys), key=_sort_key)
        keys = [k for k in keys if rule is None or k[2] in (None, rule)]
        if scope is not None:
            keys = sorted({target for k in keys for target in scope.document_keys(
                (k[0], k[1], rule if k[2] is None and rule is not None else k[2]))}, key=_sort_key)
        if not keys:
            return
        for key in keys:
            key = (key[0], key[1],
                   rule if rule is not None and key[2] is None else key[2])
            iv = span or {'from': None, 'to': None}
            reason = ('gap annotation changed; values and refusal status are unchanged' if kind == 'gaps' else
                      'entry change does not affect queries available in the old version' if not rerun else
                      'entry changed; re-run its dated interval' if span else
                      'entry changed; re-run every date of this market/scope/rule')
            changes.append(dict(change_type='modified' if a is not None and b is not None else 'added' if b is not None else 'removed',
                                kind=kind, record_id=path+'#'+identity, key=key, affected_interval=iv,
                                old=a, new=b, reason=reason))
            if rerun:
                if span:
                    intervals.append(dict(key=list(key), **span))
                else:
                    all_dates.append(dict(market=key[0], scope=key[1], rule=key[2], file=path, reason=reason))

    for path in sorted(set(old['documents']) | set(new['documents'])):
        before, after = old['documents'].get(path), new['documents'].get(path)
        if before == after:
            continue
        kind = after[0] if after is not None else before[0]
        if kind == 'tracking':
            continue
        if path in added:
            continue
        a, b = (item[1] if item else None for item in (before, after))
        scope_upgrade = kind == 'scope_constraints' and a and b and a['schema'] != b['schema']
        entries = [_entry_map(d, kind) for d in (a, b)]
        for identity in sorted(set(entries[0]) | set(entries[1])):
            x, y = (e.get(identity) for e in entries)
            original_rows = x, y
            if scope_upgrade and x is not None and y is not None:
                legacy_fields = {'requires', 'asserts', 'rule_asserts', 'excludes'}
                x, y = ({k: v for k, v in row.items() if k in legacy_fields} for row in (x, y))
            if x == y:
                continue
            keys, spans = set(), []
            for version, doc, row in ((old, a, original_rows[0]), (new, b, original_rows[1])):
                if row is None:
                    continue
                if kind == 'scope_constraints':
                    keys.update((m, identity, None) for m in _scope_markets((old, new), identity, row, doc))
                elif kind == 'gaps':
                    keys.add((row.get('market'), row.get('scope'), row.get('rule')))
                    spans.append(dict({'from': None, 'to': None}, **(row.get('interval') or {})))
                elif kind == 'exchanges':
                    keys.add((identity, None, None))
                    if row.get('opened'):
                        spans.append({'from': row['opened'], 'to': None})
                elif kind == 'rule_registry':
                    # The rule registry is global; name the changed rule once.
                    keys.add((None, None, identity))
                elif kind == 'code_allocation':
                    keys.add((row['exchange'], row['board'], None))
                    spans.append({k: row[k] for k in ('from', 'to')})
                else:
                    raise ValueError(f'no comparison rule for {kind}')
            span = None
            if spans and any(s['from'] or s['to'] for s in spans):
                span = spans[0]
                for other in spans[1:]:
                    span = {'from': None if span['from'] is None or other['from'] is None else min(span['from'], other['from']),
                            'to': None if span['to'] is None or other['to'] is None else max(span['to'], other['to'])}
            if kind == 'scope_constraints':
                span = _constraint_span(x, y)
            # When only opened moves, the affected dates are between the two
            # openings, not every date after the first opening.
            if kind == 'exchanges' and x is not None and y is not None:
                if {k:v for k,v in x.items() if k != 'opened'} == {k:v for k,v in y.items() if k != 'opened'}:
                    span = {'from': min(x['opened'], y['opened']) if x.get('opened') and y.get('opened') else None,
                            'to': max(x.get('opened') or '', y.get('opened') or '') or None}
                else:
                    span = None
            rerun = kind != 'gaps' and not (kind == 'scope_constraints' and (x is None or y is None))
            if kind == 'scope_constraints' and x is not None and y is not None:
                old_names = {name for k, doc in old['documents'].values()
                             if k == 'scope_constraints' for name in doc['scopes']}
                only_new_exclusions = (
                    {k: v for k, v in x.items() if k != 'excludes'} ==
                    {k: v for k, v in y.items() if k != 'excludes'}
                    and set(x.get('excludes', ())) <= set(y.get('excludes', ()))
                    and not (set(y.get('excludes', ())) - set(x.get('excludes', ()))) & old_names)
                if only_new_exclusions:
                    rerun = False
            emit(path, kind, identity, x, y, keys, span, rerun=rerun)
        if kind == 'scope_constraints':
            for field in ('context_keys', 'adapter_output_fields'):
                if scope_upgrade and (field not in a or field not in b):
                    continue
                x, y = (doc.get(field, {} if field == 'context_keys' else []) if doc else {} for doc in (a,b))
                if field == 'adapter_output_fields':
                    x, y = ({k: True for k in v} for v in (x, y))
                for name in sorted(set(x) | set(y)):
                    if x.get(name) == y.get(name):
                        continue
                    # Context definitions apply whenever callers supply that key,
                    # even if a scope does not require it: name the registry's
                    # markets, with null scope meaning all scopes there.
                    keys = {(m, None, None) for v,d in ((old,a),(new,b)) if d
                            for n,spec in d['scopes'].items() for m in _scope_markets((old,new),n,spec,d)}
                    emit(path, 'context_keys', field+'.'+name, x.get(name), y.get(name), keys)
        elif kind == 'exchanges':
            x, y = (doc.get('selection', {}) if doc else {} for doc in (a,b))
            for name in sorted(set(x) | set(y)):
                if x.get(name) != y.get(name):
                    emit(path, kind, 'selection.'+name, x.get(name), y.get(name), [(None,None,None)])
        elif kind in ('gaps', 'code_allocation', 'rule_registry'):
            pass
        else:
            raise ValueError(f'unclassified document {kind}')
    return changes, _aggregate_all_dates(all_dates), intervals, migration


def _aggregate_all_dates(all_dates):
    # Dedupe by target, collect provenance, then let a null rule subsume all
    # per-rule entries of precisely the same market/scope.
    grouped = {}
    for item in all_dates:
        key = (item['market'], item['scope'], item['rule'])
        grouped.setdefault(key, []).append(item)
    result = []
    for key in sorted(grouped, key=_sort_key):
        if key[2] is not None and (key[0], key[1], None) in grouped:
            continue
        sources = list(grouped[key])
        if key[2] is None:
            sources.extend(i for k, values in grouped.items() if k[:2] == key[:2] and k[2] is not None for i in values)
        item = dict(sources[0])
        item['file'] = ', '.join(sorted({i['file'] for i in sources}))
        result.append(item)
    return result


# ----------------------------------------------------------------------------------------------- diff
def _key(r): return (r["market"], r["scope"], r["rule"])


def _interval(r): return {"from": r["effective_from"], "to": r["effective_to"]}


def _union(a, b):
    lo = min(x for x in (a["from"], b["from"]) if x) if (a["from"] or b["from"]) else None
    tos = [a["to"], b["to"]]
    hi = None if any(t is None for t in tos) else max(tos)
    return {"from": lo, "to": hi}


class _ScopeFilter:
    def __init__(self, requested):
        self.requested = requested
        self.targets = set()
        self.market_rules = set()
        self.markets = set()

    def matches(self, key):
        market, name, rule = key
        return any((market is None or m in market.split('+')) and (name is None or name == s)
                   and (rule is None or rule == r) for m, s, r in self.targets)

    def document_keys(self, key):
        market, name, rule = key
        # Query constraints and diagnostics still belong to the requested scope.
        if name == self.requested:
            return [key] if market is None or self.markets.intersection(market.split('+')) else []
        if name is not None:
            return [key] if self.matches(key) else []
        return [(m, self.requested, rule) for m in sorted(self.markets)
                if (market is None or m in market.split('+'))
                and (rule is None or (m, rule) in self.market_rules)]


def _expand_scope_filter(old, new, requested, rule=None):
    if requested is None:
        return None, None
    selected, expanded, notes = _ScopeFilter(requested), {}, {}
    for side, version in (('from', old), ('to', new)):
        declared = False
        rules = {r['rule'] for r in version['records'].values()}
        prefixes = {m: row['registry'] for kind, doc in version['documents'].values()
                    if kind == 'exchanges' for m, row in doc['markets'].items()}
        for kind, doc in version['documents'].values():
            if kind == 'rule_registry':
                rules.update(doc['rules'])
        market_rules = {(m, r['rule']) for r in version['records'].values() for m in r['market'].split('+')}
        selected.market_rules.update(market_rules)
        found = False
        for path, (kind, doc) in version['documents'].items():
            if kind != 'scope_constraints' or requested not in doc['scopes']:
                continue
            found = True
            spec = doc['scopes'][requested]
            markets = _scope_markets((old, new), requested, spec, doc)
            selected.markets.update(markets)
            declared |= any(f in spec for f in ('lookup', 'price_lookup', 'lookup_candidates', 'statutory_transfer_lookup'))
            for mic in markets:
                prefix = prefixes.get(mic, path.split('/')[0] if '/' in path else None)
                for name in sorted(rules):
                    if rule is not None and name != rule:
                        continue
                    lookup = spec.get('lookup', {})
                    entry = lookup.get(name, lookup.get('default', 'self'))
                    if isinstance(entry, dict):
                        entry = entry.get('by_market', {}).get(mic,
                            entry.get('by_registry', {}).get(prefix, entry['scope']))
                    targets = set(spec.get('lookup_candidates', {}).get(mic, [entry]))
                    orders = [spec.get('price_lookup', {}).get(name)]
                    if name == 'transfer_fee_each_side':
                        orders.append(spec.get('statutory_transfer_lookup'))
                    for order in orders:
                        if order is not None:
                            overrides = {frozenset(k.split('+')): v for k, v in order.get('by_market', {}).items()}
                            targets.update(overrides.get(frozenset([mic]), order['order']))
                    # Product lookup is one hop: targets are stored scopes, not new queries.
                    targets = {requested if target == 'self' else target for target in targets}
                    selected.targets.update((mic, target, name) for target in targets)
                    routed = targets - {requested}
                    if routed:
                        expanded.setdefault(name, set()).update(routed)
        if not found:
            for r in version['records'].values():
                if r['scope'] == requested:
                    for mic in r['market'].split('+'):
                        selected.markets.add(mic)
                        if rule is None or r['rule'] == rule:
                            selected.targets.add((mic, requested, r['rule']))
        if not declared:
            notes[side] = 'this version declares no routing; literal scope only'
    output = dict(requested=requested, expanded={r: sorted(scopes) for r, scopes in sorted(expanded.items())})
    if notes:
        output['notes'] = notes
    return output, selected


def _layers(old, new, tracking) -> dict:
    """What this comparison covered, layer by layer: {"status": "compared"} or {"status": "needs_review", "reason"}.
    An empty list of changes says nothing about a layer that needs review."""
    kinds = [{kind for kind, _ in side["documents"].values()} for side in (old, new)]
    alone = {path: kind for a, b in ((old, kinds[1]), (new, kinds[0]))
             for path, (kind, _) in a["documents"].items() if kind not in b}
    out = {"records": {"status": "compared"}}
    for layer in ("registry", "tracking"):
        files = sorted(path for path, kind in alone.items() if (kind == "tracking") == (layer == "tracking"))
        if files:
            out[layer] = {"status": "needs_review", "reason": "only one of the two versions has " + ", ".join(files)
                          + "; answers that depend on them were not compared"}
        elif layer == "tracking" and any(x["intervals"] is None for x in tracking):
            out[layer] = {"status": "needs_review", "reason": "the release date of one version is unknown, so the dates "
                          "of some tracking changes cannot be bounded"}
        else:
            out[layer] = {"status": "compared"}
    out["core_behaviour"] = {
        "status": "needs_review",
        "reason": "marina-rules-core is a separate package and is not compared here; if the core you run changed too, "
                  "read its CHANGELOG entries between the two versions",
        "min_code_version": {"from": old["min_code_version"], "to": new["min_code_version"]}}
    return out


def diff_rules(from_version: str, to_version: str, rule: str | None = None, scope: str | None = None, *, repo: str | None = None) -> dict:
    old, new = load_version(from_version, repo=repo), load_version(to_version, repo=repo)
    O, N = old["records"], new["records"]
    changes: list[dict] = []

    # renames: old id gone, new id present with identical fact
    gone = [i for i in O if i not in N]
    fresh = [i for i in N if i not in O]
    renamed: dict[str, str] = {}
    for oi in gone:
        o = O[oi]
        cands = [ni for ni in fresh if ni not in renamed.values()
                 and all(N[ni][k] == o[k] for k in VALUE_FIELDS + ("verification", "published_at"))]
        if len(cands) == 1:
            renamed[oi] = cands[0]
    for oi, ni in renamed.items():
        o, n = O[oi], N[ni]
        ch = {"change_type": "renamed", "kind": "rename", "record_id": ni, "old_id": oi, "key": _key(n),
              "affected_interval": _interval(n), "old": None, "new": None,
              "reason": "same market, scope and answer; id renamed"}
        changes.append(ch)

    # modified
    for i in O:
        if i not in N:
            continue
        o, n = O[i], N[i]
        vdiff = {k: (o[k], n[k]) for k in VALUE_FIELDS if o[k] != n[k]}
        mdiff = {k: (o[k], n[k]) for k in META_FIELDS if o[k] != n[k]}
        if not vdiff and not mdiff:
            continue
        if o["scope"] != n["scope"] or o["market"] != n["market"]:
            for rec, action in ((o, "removed"), (n, "added")):
                changes.append({"change_type": action, "kind": "removed" if action == "removed" else "coverage_added",
                                "record_id": i, "key": _key(rec), "affected_interval": _interval(rec),
                                "old": rec if action == "removed" else None, "new": rec if action == "added" else None,
                                "reason": "record moved to another market or scope"})
            continue
        if vdiff:
            kind = "correction"
            if set(vdiff) == {"effective_to"} and n["effective_to"] and o["effective_to"] is None:
                succ = [j for j in N if _key(N[j]) == _key(n) and N[j]["effective_from"] == n["effective_to"]]
                if succ:
                    # Queries refuse overlapping records; closing one removes that conflict.
                    kind = "correction" if any(j in O for j in succ) else "regime_change"
            changes.append({"change_type": "modified", "kind": kind, "record_id": i, "key": _key(n),
                            "affected_interval": _union(_interval(o), _interval(n)),
                            "old": {k: v[0] for k, v in vdiff.items()}, "new": {k: v[1] for k, v in vdiff.items()},
                            "reason": _reason(o, n, vdiff), "sources_added": sorted(set(n["sources"]) - set(o["sources"]))})
        else:
            changes.append({"change_type": "modified", "kind": "publication" if "published_at" in mdiff else "verification" if "verification" in mdiff else "metadata", "record_id": i, "key": _key(n),
                            "affected_interval": _interval(n),
                            "old": {k: (v[0] if k != "sources" else len(v[0])) for k, v in mdiff.items()},
                            "new": {k: (v[1] if k != "sources" else len(v[1])) for k, v in mdiff.items()},
                            "reason": ", ".join(sorted(mdiff)),
                            "verification_downgraded": _rank(n["verification"]) > _rank(o["verification"])})

    # moved: old id gone, new id present, same key family and value, different dates = a correction of dates
    moved: dict[str, str] = {}
    for oi in gone:
        if oi in renamed:
            continue
        o = O[oi]
        cands = [ni for ni in fresh if ni not in renamed.values() and ni not in moved.values()
                 and _same_family(o, N[ni]) and all(N[ni][k] == o[k] for k in ("value", "unit", "contracts", "verification", "published_at"))]
        if len(cands) == 1:
            moved[oi] = cands[0]
    for oi, ni in moved.items():
        o, n = O[oi], N[ni]
        changes.append({"change_type": "modified", "kind": "correction", "record_id": ni, "old_id": oi, "key": _key(n),
                        "affected_interval": _union(_interval(o), _interval(n)),
                        "old": {"effective_from": o["effective_from"], "effective_to": o["effective_to"]},
                        "new": {"effective_from": n["effective_from"], "effective_to": n["effective_to"]},
                        "reason": f"dates moved: [{o['effective_from']}, {o['effective_to']}) → [{n['effective_from']}, {n['effective_to']})",
                        "sources_added": sorted(set(n["sources"]) - set(o["sources"]))})

    # added
    for i in fresh:
        if i in renamed.values() or i in moved.values():
            continue
        n = N[i]; k = _key(n)
        prior = [r for r in O.values() if _same_family(r, n)]
        if not prior:
            kind, why = "coverage_added", "no record of this (market, scope, rule) in the old version"
        elif all(p["effective_from"] < n["effective_from"] and (p["effective_to"] is None or p["effective_to"] <= n["effective_from"])
                 for p in prior):
            kind, why = "regime_change", "new interval appended after all existing ones for this key"
        else:
            kind, why = "correction", "new interval inside or before existing history for this key (history re-cut)"
        changes.append({"change_type": "added", "kind": kind, "record_id": i, "key": k, "affected_interval": _interval(n),
                        "old": None, "new": {"value": n["value"], "effective_from": n["effective_from"], "effective_to": n["effective_to"]},
                        "reason": why, "verification": n["verification"], "sources": len(n["sources"])})

    # removed
    for i in gone:
        if i in renamed or i in moved:
            continue
        o = O[i]
        succ = [c["record_id"] for c in changes if c["change_type"] == "added" and c["kind"] == "correction"
                and _same_family(o, N[c["record_id"]])]
        changes.append({"change_type": "removed", "kind": "correction" if succ else "removed", "record_id": i, "key": _key(o),
                        "affected_interval": _interval(o), "old": {"value": o["value"]}, "new": None,
                        "reason": ("superseded by " + ", ".join(succ)) if succ else "no matching record in the new version"})

    known_rules = {r["rule"] for r in list(O.values()) + list(N.values())}
    known_scopes = {r["scope"] for r in list(O.values()) + list(N.values())}
    for version in (old, new):
        known_scopes.update(name for _, name in _declared_scopes(version))
        for kind, doc in version["documents"].values():
            if kind == "rule_registry":
                known_rules.update(doc["rules"])
    if rule is not None and rule not in known_rules:
        raise ValueError(f"unknown rule filter {rule!r}")
    if scope is not None and scope not in known_scopes:
        raise ValueError(f"unknown scope filter {scope!r}")
    scope_filter, scope = _expand_scope_filter(old, new, scope, rule)
    if rule:
        changes = [c for c in changes if c["key"][2] == rule]
    if scope:
        changes = [c for c in changes if scope.matches(c["key"])]
    order = {"correction": 0, "regime_change": 1, "removed": 2, "coverage_added": 3, "rename": 4, "bookkeeping": 5, "metadata": 6}
    order.update({k: len(order) + i for i, k in enumerate(("publication", "verification", "scope_constraints", "gaps", "exchanges", "rule_registry", "code_allocation", "tracking", "context_keys"))})
    doc_changes, all_dates, doc_intervals, migration = _document_changes(old, new, rule, scope)
    tracking = _tracking_changes(old, new, scope)
    layers = _layers(old, new, tracking)
    changes.extend(doc_changes)
    changes.sort(key=lambda c: (order[c["kind"]], c["affected_interval"]["from"] or "", c["record_id"]))
    return {"from": {"version": from_version, "dataset_sha256": old["digest"], "records": len(O)},
            "to": {"version": to_version, "dataset_sha256": new["digest"], "records": len(N)},
            "summary": dict({k: sum(1 for c in changes if c["kind"] == k) for k in order}, tracking_changes=len(tracking)),
            "rerun_intervals": _merge_intervals(_reruns(O, N, rule, scope) + doc_intervals),
            "release_date": {"from": old["release_date"], "to": new["release_date"]},
            "scope_filter": scope_filter,
            "tracking_changes": tracking, "schema_migration": migration,
            "rerun_all_dates": all_dates,
            "layers": layers, "needs_review": [k for k, v in layers.items() if v["status"] == "needs_review"],
            "publication_policy": "published_at is compared for all as_of cutoffs; a changed cutoff re-runs the answering trade-date interval, including when one cutoff is unknown",
            "tracking_sha256": {"from": old["tracking_digest"], "to": new["tracking_digest"]},
            "changes": changes}


def _same_family(o, n) -> bool:
    return _key(o) == _key(n)


def _rank(v):
    ranks = {"verified": 0, "single-source": 1, "unverified": 2}
    if v in ranks:
        return ranks[v]
    raise ValueError(f"unknown verification {v!r}")


def _reason(o, n, vdiff):
    bits = [f"{k}: {v[0]!r} → {v[1]!r}" for k, v in vdiff.items()]
    if n["notes"] != o["notes"]:
        bits.append("notes updated")
    return "; ".join(bits)


# ----------------------------------------------------------------------------------------------- cli
from .cli import argument_parser, CLIInputError, CLIHelp


def _text_value(value):
    if value is None:
        return '-'
    if isinstance(value, dict):
        return '{' + ', '.join(f'{k}: {_text_value(v)}' for k, v in sorted(value.items())) + '}'
    if isinstance(value, (list, tuple)):
        return '[' + ', '.join(_text_value(v) for v in value) + ']'
    return str(value)


def _changed_text(old, new, prefix=''):
    if isinstance(old, dict) and isinstance(new, dict):
        return '; '.join(_changed_text(old.get(k), new.get(k), prefix + k + '.')
                         for k in sorted(set(old) | set(new)) if old.get(k) != new.get(k))
    return f"{prefix.rstrip('.') + ': ' if prefix else ''}{_text_value(old)} → {_text_value(new)}"


def main(argv=None) -> int:
    try:
        return _main_impl(argv)
    except CLIInputError as exc:
        print(f'marina_rules.diff: {exc}', file=sys.stderr)
        return 2
    except CLIHelp:
        return 0


def _main_impl(argv=None) -> int:
    parser = argument_parser("python -m marina_rules.diff")
    parser.add_argument("old")
    parser.add_argument("new")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--rule")
    parser.add_argument("--scope", help="query scope; includes storage scopes declared by either version routing (legacy versions use the literal scope)")
    parser.add_argument("--repo")
    ns = parser.parse_args(sys.argv[1:] if argv is None else argv)
    as_json, rule, scope = ns.json, ns.rule, ns.scope
    try:
        d = diff_rules(ns.old, ns.new, rule=rule, scope=scope, repo=ns.repo)
    except ValueError as e:
        print(f"marina_rules.diff: {e}\nGive two git tags (run it in a clone of the repository; an installed package has "
              "no history), use --repo PATH, or pass two data directories.", file=sys.stderr)
        return 2
    if as_json:
        print(json.dumps(d, ensure_ascii=False, indent=1, allow_nan=False)); return 0
    print(f"marina-rules {d['from']['version']} ({d['from']['records']} records, sha256:{d['from']['dataset_sha256'][:16]})")
    print(f"        →    {d['to']['version']} ({d['to']['records']} records, sha256:{d['to']['dataset_sha256'][:16]})")
    print(f"release_date: {d['release_date']['from'] or 'unknown'} → {d['release_date']['to'] or 'unknown'}")
    if d['scope_filter'] is not None:
        print('scope_filter:', json.dumps(d['scope_filter'], ensure_ascii=False))
    print("summary:", "  ".join(f"{k}={v}" for k, v in d["summary"].items() if v) or 'no changes')
    grouped = {}
    for change in d['changes']:
        rest = {k: v for k, v in change.items() if k != 'key'}
        identity = json.dumps([rest, change['key'][1:]], sort_keys=True, ensure_ascii=False)
        group = grouped.setdefault(identity, (change, set()))
        group[1].add(change['key'][0] or 'all')
    for change, markets in grouped.values():
        iv = change['affected_interval']
        key = '/'.join(('+'.join(sorted(markets)), change['key'][1] or 'all', change['key'][2] or 'all'))
        span = f"[{iv['from'] or '-'}, {iv['to'] or '∞'})"
        description = change['reason'] if change['kind'] == 'metadata' else _changed_text(change.get('old'), change.get('new'))
        print(f"  {change['kind']} {key} {change['record_id']} {span} {description}")
    if d['schema_migration']:
        print('schema migration:', json.dumps(d['schema_migration'], ensure_ascii=False))
        print('registry files introduced by this migration are not compared; answers that depend on them may differ, see the changelog of the newer version')
    for item in d['tracking_changes']:
        print(f"  tracking: {item['market'] or 'all'}/{item['scope'] or 'all'} "
              f"{item['old_tracked_through'] or '-'} → {item['new_tracked_through'] or '-'}; "
              f"cause: {item['cause']}; changed intervals: {_text_value(item['intervals'])}"
              + (f"; {item['note']}" if 'note' in item else ''))
    if d['rerun_intervals']:
        print('re-run anything that touched:')
        for item in d['rerun_intervals']:
            print(f"  {'/'.join(v or 'all' for v in item['key'])} [{item['from'] or '-'}, {item['to'] or '∞'})")
    for item in d['rerun_all_dates']:
        print(f"  re-run every date: {item['market'] or 'all'}/{item['scope'] or 'all'}/{item['rule'] or 'all'} ({item['file']})")
    for name in d['needs_review']:
        layer = d['layers'][name]
        needs = layer.get('min_code_version')
        print(f"not compared, needs review: {name}: {layer['reason']}"
              + (f" (the data needs core {needs['from'] or 'unknown'} → {needs['to'] or 'unknown'} or later)" if needs else ''))
    return 0


if __name__ == "__main__":
    sys.exit(main())
