"""Rule Decision Contract — one stable, language-neutral answer shape for "what rule applied?".

    resolve(rule, trade_date, scope, market=None, context=None, min_verification="single-source", as_of=None)

Returns a plain dict (JSON-serialisable, schema in ``contract_schema()``) whose ``status`` is one of

  DETERMINED        every selected exchange agrees; context was supplied and evidence meets the bar
  MISSING_CONTEXT   the scope requires context the caller did not supply (st_status, listing_day_index…)
  OUT_OF_COVERAGE   no record in force for (market, scope, rule, date); known_gap_ids says whether we knew
  MARKET_REQUIRED   exchanges disagree; name one exchange
  CONFLICT          more than one record in force within one exchange — a dataset error, never resolved by guessing
  UNVERIFIED        a record exists but its verification level is below ``min_verification``
  NOT_YET_PUBLISHED ``as_of`` given: the record in force on trade_date was published after ``as_of``
                    (record_id names it; never answered with the predecessor)
  UNKNOWN_PUBLICATION ``as_of`` given: the record in force has no ``published_at`` — unknown, not absent
  BEYOND_TRACKING   only with ``require_tracked=True``: the answer would be for a date after the market's
                    ``tracked_through`` (or from an open-ended record of an untracked market) — a carry-forward, refused

Only DETERMINED carries a ``result``. Every status carries ``ruleset_version`` / ``ruleset_hash`` (the
marina-rules version, i.e. the dataset version, and the dataset digest) and a ``reason`` in plain words.

Every decision also carries ``tracking`` = ``{tracked_through, beyond}`` (docs/SCHEMA.md "Tracking registry"):
the last date up to which the official sources for the market were checked for rule changes, and whether
``trade_date`` lies after any selected exchange's date (both null when all are untracked), and ``warnings``, a list of codes. A DETERMINED
answer for a date after ``tracked_through`` carries ``CARRY_FORWARD_BEYOND_TRACKED`` - from an open-ended record
(``effective_to`` null) and, since marina-rules-core 1.1.0, from a record with an end date too: an end announced for a
date nobody has checked yet is an announcement, not a finding (a closed record answering a date on or before
``tracked_through`` is never flagged). On an untracked market an answer from an open-ended record carries
``CARRY_FORWARD_UNTRACKED``. The value is then the last checked rule carried forward, not a finding.
``require_tracked=True`` turns both into status BEYOND_TRACKING.

The Python exceptions (KeyError, MarketRequired, RuleConflict, ValueError) remain for the in-process API; this module is the boundary
other languages, agents and logs should see.

``context`` is the caller's knowledge about the security on that date, keyed by the names in
``data/<market>/scopes.yaml`` ``requires`` (``board``, ``st_status``, ``listing_day_index``,
``issue_regime``, ``fund_constituents``, ``fund_type``, ``underlying_t0`` …). Marina never infers these; it checks that they were supplied
and that they are consistent with the scope (e.g. ``st_status=True`` with scope ``main_board`` is a
contradiction and is reported as MISSING_CONTEXT with the mismatch named).

Futures: ``context["contract"]`` is the exchange contract code (``'au2606'``). It is needed only where the records in
force differ by contract (a ``contracts`` selector, docs/SCHEMA.md); there, leaving it out is MISSING_CONTEXT with
``missing_context: ["contract"]``. Supplying it for a rule that does not differ by contract is harmless.
"""
from __future__ import annotations

from .read import require, read_argument, read_rounding_decimals, argument_text

import json
import numbers
from functools import lru_cache
from typing import Any

from . import (DATA_VERSION, _rules_for_impl as rules_for, similar_names, _markets_recorded_impl as markets_recorded, ContractRequired, RuleConflict, Record, NotYetPublished, PublicationUnknown, _check_as_of, _check_date,
               dataset_digest, _gaps_for_impl as gaps_for, _lookup_scope_impl as lookup_scope, _market_prefix_for_impl as market_prefix_for, _record_at_impl as record_at, records, _scopes_impl as scopes, _tracked_through_impl as tracked_through,
               tracking_registry, _tracking_state_impl as tracking_state)
from . import registry, markets, read

VERSION = DATA_VERSION   # kept: marina_rules.contract.VERSION existed (an import) up to 2026.11.16

CONTRACT_VERSION = "2"
STATUSES = ["DETERMINED", "MISSING_CONTEXT", "OUT_OF_COVERAGE", "MARKET_REQUIRED", "CONFLICT", "UNVERIFIED", "NOT_YET_PUBLISHED",
            "UNKNOWN_PUBLICATION", "BEYOND_TRACKING"]
# Warning codes in ``warnings`` (additive; a DETERMINED answer that is a carry-forward: a date after tracked_through,
# or an open-ended record of an untracked market).
WARNING_BEYOND = "CARRY_FORWARD_BEYOND_TRACKED"
WARNING_UNTRACKED = "CARRY_FORWARD_UNTRACKED"
WARNINGS = [WARNING_BEYOND, WARNING_UNTRACKED]
_LEVEL = {"verified": 0, "single-source": 1, "unverified": 2}

_QUALIFIERS = ("from", "to", "unless", "when", "required")
_OPS = ("eq", "in", "not_in", "min", "max")


def _supplied(ctx: dict, k: str) -> bool:
    """A key counts as supplied only with a non-null value (``{"board": None}`` is missing, not a value)."""
    return ctx.get(k) is not None


def _applies(entry: dict, ctx: dict, date: str) -> bool:
    """Does a constraint entry apply on ``date`` given the context (from/to/unless/when qualifiers)?"""
    if "from" in entry and date < str(entry["from"]):
        return False
    if "to" in entry and date >= str(entry["to"]):
        return False
    if any(ctx.get(k) == v for k, v in (entry.get("unless") or {}).items()):
        return False
    if any(ctx.get(k) != v for k, v in (entry.get("when") or {}).items()):
        return False
    return True


def _holds(entry: dict, v) -> bool:
    """Does value ``v`` satisfy the comparison operators of one constraint entry?"""
    unknown = set(entry) - set(_OPS) - set(_QUALIFIERS)
    if unknown:
        raise ValueError(f"scopes.yaml: unknown constraint operator(s) {sorted(unknown)}")
    if "eq" in entry and v != entry["eq"]:
        return False
    if "in" in entry and v not in entry["in"]:
        return False
    if "not_in" in entry and v in entry["not_in"]:
        return False
    if "min" in entry or "max" in entry:
        if not isinstance(v, int) or isinstance(v, bool):
            return False
        if "min" in entry and v < entry["min"]:
            return False
        if "max" in entry and v > entry["max"]:
            return False
    return True


def _describe(entry: dict) -> str:
    bits = []
    for op in _OPS:
        if op in entry:
            bits.append({"eq": "= ", "in": "in ", "not_in": "not in ", "min": "≥ ", "max": "≤ "}[op] + repr(entry[op]))
    if "from" in entry: bits.append(f"from {entry['from']}")
    if "to" in entry: bits.append(f"before {entry['to']}")
    if "unless" in entry: bits.append(f"unless {entry['unless']}")
    if "when" in entry: bits.append(f"when {entry['when']}")
    return " ".join(bits)


# Keys and their type predicates come from the context declarations.
EVENT_CONTEXT_KEYS = registry.EventKeys()

def _event_valid(key, value):
    return registry.context_valid(key, value)


def _event_wanted(key):
    return registry.context_key(key).spec['wanted']


def plain_event_context(ctx: dict) -> dict:
    """``ctx`` with the three event / reform values as plain Python values: a numpy integer or boolean (a DataFrame
    cell) is the int or bool it stands for. Strings are left alone: on the API path a value is typed, and ``"false"``
    or ``"1"`` is reported, not guessed. Other keys are untouched."""
    if not any(k in ctx for k in EVENT_CONTEXT_KEYS):
        return ctx
    out = dict(ctx)
    for k in EVENT_CONTEXT_KEYS:
        v = out.get(k)
        if isinstance(v, bool) or type(v).__name__ == "bool_":
            out[k] = bool(v)
        elif isinstance(v, numbers.Integral):
            out[k] = int(v)
    return out


def event_context_problems(ctx: dict) -> dict:
    """{key: what is wrong} for event / reform context that cannot be used as given: a value of the wrong type, or
    one of ``listing_event`` / ``event_day_index`` without the other (an event without its day, or a day of no
    event, says nothing a scope could be chosen by)."""
    bad = {k: f"must be {_event_wanted(k)}" for k in EVENT_CONTEXT_KEYS
           if ctx.get(k) is not None and not _event_valid(k, ctx[k])}
    has_event, has_day = ctx.get("listing_event") is not None, ctx.get("event_day_index") is not None
    if has_event != has_day:
        have, lack = ("listing_event", "event_day_index") if has_event else ("event_day_index", "listing_event")
        bad.setdefault(have, f"given without {lack}: give both or neither")
    return bad


def special_scope_facts(ctx: dict) -> dict:
    """{context key: the scope to use} for explicit facts that only a scope asserting that key may answer for: day 1
    of a resumed listing or a relisting, and a stock that has not completed the share reform. An absent cell never
    implies a fact; day 2 and later of an event are ordinary days."""
    return registry.selected_facts(ctx)


def check_context(asserts: dict, ctx: dict, date: str) -> tuple[list, list]:
    """Evaluate a declarative constraint map (data/<market>/scopes.yaml ``asserts``) against supplied context.

    Returns (missing, conflicts). A scalar constraint means equality. A dict is one entry; a list is several, all of
    which must hold where they apply. ``required: true`` makes an applicable entry's key missing when absent;
    otherwise an absent (or null) key is not checked here — the scope's ``requires`` list decides what is missing.
    """
    missing, conflicts = [], []
    ctx = plain_event_context(ctx)
    for k, spec in asserts.items():
        entries = spec if isinstance(spec, list) else [spec if isinstance(spec, dict) else {"eq": spec}]
        for e in entries:
            if not _applies(e, ctx, date):
                continue
            if not _supplied(ctx, k):
                if e.get("required") and k not in missing:
                    missing.append(k)
                continue
            if k in EVENT_CONTEXT_KEYS and not _event_valid(k, ctx[k]):
                continue    # reported once below, whether or not the scope asserts the key
            if not _holds(e, ctx[k]):
                conflicts.append({"key": k, "supplied": ctx[k], "scope_asserts": _describe(e) if isinstance(spec, (dict, list)) else spec})
    return missing, conflicts


def event_conflicts(scope_asserts: dict, ctx: dict) -> list:
    """Conflicts between the event / reform facts the caller states and the scope asked about (``scope_asserts``: the
    scope's own ``asserts`` map). These facts bind every scope, not only the ones that assert them: an ordinary scope
    must not answer for a day the context itself calls a relisting day, or for a stock it calls unreformed. Also the
    values that cannot be used as given (``event_context_problems``)."""
    ctx = plain_event_context(ctx)
    out = [{"key": k, "supplied": ctx[k], "scope_asserts": why} for k, why in event_context_problems(ctx).items()]
    out += [{"key": k, "supplied": ctx[k], "scope_asserts": f"not asserted by this scope: use {needed}"}
            for k, needed in special_scope_facts(ctx).items() if k not in scope_asserts and k not in {c["key"] for c in out}]
    return out


def _base(rule, date, scope, market) -> dict:
    return {"contract_version": CONTRACT_VERSION, "status": None, "rule": rule, "trade_date": date,
            "market": market, "scope": scope, "result": None, "record_id": None,
            "required_context": [], "missing_context": [], "context_conflicts": [],
            "known_gap_ids": [], "evidence_refs": [], "verification": None,
            "ruleset_version": DATA_VERSION, "ruleset_hash": dataset_digest(), "reason": "",
            "tracking": {"tracked_through": None, "beyond": None}, "warnings": [], "alternatives": {}}


def _evidence(rec: Record) -> list[dict]:
    refs = []
    for source in rec.sources:
        ref = {key: source.get(key) for key in ('url','publisher','date','kind','content_sha256')}
        if not rec.record_ids or ref not in refs:
            refs.append(ref)
    return refs


@lru_cache(maxsize=None)
def _by_id() -> dict:
    return {r.id: r for r in records()}


def resolve(rule: str, trade_date: str, scope: str = "stock", market: str | None = None,
            context: dict | None = None, min_verification: str = "single-source",
            market_prefix: str | None = None, *, as_of: str | None = None, require_tracked: bool = False) -> dict:
    """See module docstring. Never raises for data reasons; raises only on programmer error (bad args).

    The scope's registry supplies its scope metadata and known gaps. An omitted market
    ranges over the exchanges declared by that scope, including HK and US scopes.

    ``as_of`` (ISO date): answer only from rules officially published on or before it. The output then carries
    an ``as_of`` key; without it there is no ``as_of`` key and the answer is the same.

    ``tracking`` / ``warnings`` are always present (module docstring). ``require_tracked=True`` (keyword-only):
    a carry-forward answer is refused with status BEYOND_TRACKING (``record_id`` and evidence kept, ``result`` null)."""
    trade_date = require(read_argument(trade_date, 'trade_date', optional=False))
    market = require(read_argument(market, 'market', optional=True))
    market_prefix = require(read_argument(market_prefix, 'market_prefix', optional=True))
    as_of = require(read_argument(as_of, 'as_of', optional=True))
    require_tracked = require(read_argument(require_tracked, 'require_tracked', optional=False))
    context = require(read_argument(context, 'context', optional=True))
    rule = argument_text(rule)
    scope = argument_text(scope)
    return _resolve_impl(rule, trade_date, scope, market, context, min_verification, market_prefix, as_of=as_of, require_tracked=require_tracked)


_ANSWER_STATUSES = {
    markets.NotForScope: 'OUT_OF_COVERAGE', markets.ExchangeNotOpen: 'OUT_OF_COVERAGE',
    markets.Missing: 'OUT_OF_COVERAGE', registry.RegistryGap: 'OUT_OF_COVERAGE',
    registry.RecordLookupGap: 'OUT_OF_COVERAGE',
    markets.MarketRequired: 'MARKET_REQUIRED', RuleConflict: 'CONFLICT',
    ContractRequired: 'MISSING_CONTEXT', NotYetPublished: 'NOT_YET_PUBLISHED',
    PublicationUnknown: 'UNKNOWN_PUBLICATION', KeyError: 'OUT_OF_COVERAGE',
}


def _answer_status(answer):
    if isinstance(answer, markets.RuleAnswer):
        return 'DETERMINED'
    if type(answer) in _ANSWER_STATUSES:
        return _ANSWER_STATUSES[type(answer)]
    raise TypeError(f'unclassified market answer: {type(answer).__name__}')


def _resolve_impl(rule: str, trade_date: str, scope: str = "stock", market: str | None = None,
            context: dict | None = None, min_verification: str = "single-source",
            market_prefix: str | None = None, *, as_of: str | None = None, require_tracked: bool = False) -> dict:
    """Implementation of resolve for already-read arguments."""
    answer = None
    answer_status = None
    if scope in registry.scope_names():
        try:
            answer = markets.answer_for(rule, scope, trade_date, read.market_selection(market),
                                       as_of=as_of, contract=(context or {}).get('contract'))
        except tuple(_ANSWER_STATUSES) as exc:
            answer = exc
        answer_status = _answer_status(answer)
    out = _resolve(rule, trade_date, scope, market, context, min_verification, market_prefix, as_of,
                   answer, answer_status)
    ids = [out["record_id"]] if out["record_id"] else out.get("record_ids", [])
    recs = [_by_id()[rid] for rid in ids]
    rec = recs[0] if recs else None
    if isinstance(answer, registry.RegistryGap) and rule not in registry.rule_names():
        # An unknown rule is already refused by the decision boundary. It has
        # no tracking declaration; do not query its nonexistent storage scope.
        dates = (None,)
        trk = markets.merge_tracking(dates, date=trade_date)
    elif scope in registry.scope_names():
        dates = markets.tracking_dates(rule, scope, trade_date, read.market_selection(market))
        trk = markets.merge_tracking(dates, date=trade_date)
    else:
        dates = ()
        trk = markets.merge_tracking((tracked_through(market, scope),), date=trade_date)
    out["tracking"] = trk
    # a carry-forward: any record answering a date after tracked_through (an end date announced for later is still an
    # announcement nobody has checked since), and an untracked open-ended record or a closed record answering after release
    untracked_open = markets.has_untracked_answer(answer, trade_date)
    if out["status"] == "DETERMINED" and rec is not None and (trk["beyond"] is True or untracked_open):
        untracked = trk["tracked_through"] is None
        out["warnings"] = ([WARNING_BEYOND] if trk["beyond"] is True else []) + ([WARNING_UNTRACKED] if untracked_open else [])
        if require_tracked:
            out["status"] = "BEYOND_TRACKING"; out["result"] = None
            out["reason"] = (f"{rec.id} {_end_words(rec)} and {out['trade_date']} is beyond what was checked: "
                             + (_untracked_words(sorted(answer.by_exchange)) if untracked else
                                f"the sources were checked only through {trk['tracked_through']}")
                             + "; the value would be a carry-forward, not a finding (require_tracked)")
    return out


def _untracked_words(mics: list[str]) -> str:
    if len(mics) == 1:
        return f"exchange {mics[0]} is not tracked"
    return f"exchanges {', '.join(mics)} are not all tracked"


def _end_words(rec) -> str:
    return "is open-ended" if rec.effective_to is None else f"ends on {rec.effective_to}, a date not yet checked,"


def _resolve(rule, trade_date, scope, market, context, min_verification, market_prefix, as_of, answer, answer_status) -> dict:
    if min_verification not in _LEVEL:
        raise ValueError(f"min_verification must be one of {sorted(_LEVEL)}")
    market_prefix = registry.scope(scope).registry if scope in registry.scope_names() else (market_prefix or registry.selection("unspecified_registry"))
    out = _base(rule, trade_date, scope, market)
    if as_of is not None:
        out["as_of"] = as_of
    ctx = dict(context or {})
    reg = _scopes(market_prefix).get(scope)
    if reg is None:
        # The decision API refuses unknown scopes in its documented no-result envelope.
        # This is its single translation boundary (conformance DSC-0007 / CTX-0006).
        out["status"] = "OUT_OF_COVERAGE"
        d = out["trade_date"]
        kg = _gaps_for(market, scope, rule, d, d + "\x00", market_prefix)  # point query: [d, d]
        out["known_gap_ids"] = sorted({g["gap_id"] for g in kg})
        out["reason"] = f"scope {scope!r} is not in the registry" + (f"; known gap(s) {out['known_gap_ids']}" if kg else "; no known gap matches — a blind spot")
        close = similar_names(scope, _scopes(market_prefix))
        if close:
            out["alternatives"] = {"similar_scopes": close}
            out["reason"] += f"; closest scope name(s): {', '.join(close)}"
        return out

    # 1) context: required keys present (non-null), and not contradicting the scope's declared constraints.
    #    Instrument-family rules and China fees do not need the scope's status context: asking
    #    for listing_day_index to answer a fee would be a false demand.
    #    Supplied keys are always checked against the scope's ``asserts`` — a contradiction is never ignored.
    if rule in registry.rule_names():
        required = registry.required_context(rule, scope, market_prefix)
    else:
        required = list(reg["requires"])  # Unknown rule retains its historical diagnostic.
    rule_spec = (reg.get("rule_asserts") or {}).get(rule) or {}
    out["required_context"] = required
    contract = ctx.get("contract")
    # Table row 1 is independent of whether the caller also supplied context.
    if isinstance(answer, (markets.NotForScope, markets.ExchangeNotOpen)):
        e = answer
        out["status"] = answer_status
        out["reason_code"] = e.reason_code
        out["reason"] = e.args[0]
        if isinstance(e, markets.NotForScope):
            out["alternatives"] = {"markets": list(e.scope_markets)}
        kg = _gaps_for(market, scope, rule, trade_date, trade_date + "\x00", market_prefix, contract=contract)
        out["known_gap_ids"] = sorted({g["gap_id"] for g in kg})
        return out
    d = out["trade_date"]
    missing = [k for k in required if not _supplied(ctx, k)]
    m1, conflicts = check_context(reg.get("asserts") or {}, ctx, d)
    if rule.startswith("price_limit"):   # a fee, a tick or a session does not depend on these facts
        conflicts = conflicts + event_conflicts(reg.get("asserts") or {}, ctx)
    m2, c2 = check_context(rule_spec.get("asserts") or {}, ctx, d)
    conflicts += c2
    missing += [k for k in m1 + m2 if k not in missing]
    # A rule the dataset does not hold for this scope / market cannot be answered whatever context is supplied:
    # fall through to the lookup, which reports OUT_OF_COVERAGE with what does exist, instead of asking for context.
    if (missing or conflicts) and rule in rules_for(scope, market):
        out["status"] = "MISSING_CONTEXT"; out["missing_context"] = missing; out["context_conflicts"] = conflicts
        bits = []
        if missing:
            bits.append(f"scope {scope!r} requires {missing} — Marina holds rules, not a security's history; supply it")
        if conflicts:
            bits.append("supplied context contradicts the scope: " + "; ".join(f"{c['key']}={c['supplied']!r} but {scope} asserts {c['scope_asserts']!r}" for c in conflicts))
        out["reason"] = ". ".join(bits)
        return out

    # 2) lookup. Use the shared family mapping for ticks and China member fees/holding/sessions.
    #    Context above is always checked against the asked scope, not the family record's scope.
    try:
        if isinstance(answer, Exception):
            raise answer
        rec = answer.record
    except ContractRequired as e:
        out["status"] = answer_status; out["missing_context"] = ["contract"]
        out["required_context"] = required + ["contract"]
        out["reason"] = (f"{rule} under {scope!r} differs by futures contract on {out['trade_date']} "
                         f"({', '.join(r.id for r in e.records if r.contracts is not None)}); supply context.contract, "
                         "e.g. the exchange code 'au2606'")
        return out
    except NotYetPublished as e:
        r = e.record
        out["status"] = answer_status; out["record_id"] = r.id; out["verification"] = r.verification
        out["evidence_refs"] = _evidence(r)
        out["reason"] = (f"{r.id} is in force on {out['trade_date']} but was published {r.published_at}, after as_of "
                         f"{as_of}: the answer was not knowable at as_of (Marina does not substitute the predecessor rule)")
        return out
    except PublicationUnknown as e:
        r = e.record
        out["status"] = answer_status; out["record_id"] = r.id; out["verification"] = r.verification
        out["evidence_refs"] = _evidence(r)
        out["reason"] = (f"{r.id} is in force on {out['trade_date']} but its publication date was not located "
                         f"(published_at: null): whether it was public on as_of {as_of} is unknown")
        return out
    except markets.MarketRequired as e:
        out["status"] = answer_status
        out["market_values"] = e.values
        out["reason"] = str(e)
        return out
    except RuleConflict as e:
        out["status"] = answer_status; out["reason"] = f"{e} — dataset error; open an issue, do not pick one"
        return out
    except (KeyError, registry.RegistryGap) as e:
        out["status"] = answer_status
        d = out["trade_date"]
        kg = list(e.gaps) if isinstance(e, markets.Missing) else _gaps_for(market, scope, rule, d, d + "\x00", market_prefix, contract=contract)
        out["known_gap_ids"] = sorted({g["gap_id"] for g in kg})
        msg = e.args[0] if e.args and isinstance(e.args[0], str) else str(e).strip("'")
        if isinstance(e, registry.RegistryGap):
            from . import _miss_hint
            msg += _miss_hint(rule, scope, market, trade_date)
        out["reason"] = msg + (f"; known gap(s) {out['known_gap_ids']}: " + " | ".join(g["reason"] for g in kg) if kg else "; no known gap matches — a blind spot")
        if isinstance(e, markets.Missing):
            out["reason"] = out["reason"].replace("; " + e.action, "")
            out["reason_code"] = e.reason_code
            out["missing_markets"] = list(e.missing_markets)
            out["answered_markets"] = list(e.answered_markets)
            out["reason"] += "; " + e.action
        have = rules_for(scope, market)
        alt = {"scope_rules": sorted(have)}
        if rule in have:
            alt["rule_intervals"] = have[rule]
        else:
            alt["similar_rules"] = similar_names(rule, have)
        on = markets_recorded(scope) if market else []
        if on and not set(market.split("+")) <= set(on):
            alt["markets"] = on
        out["alternatives"] = alt
        return out

    # 3) evidence bar
    if len(answer.records) > 1:
        out["record_ids"] = [r.id for r in answer.records]
    out["record_id"] = rec.id; out["verification"] = rec.verification; out["evidence_refs"] = _evidence(rec)
    if rec.contracts is not None and "contract" not in out["required_context"]:
        out["required_context"] = required + ["contract"]
    if _LEVEL[rec.verification] > _LEVEL[min_verification]:
        out["status"] = "UNVERIFIED"
        out["reason"] = f"record {rec.id} is {rec.verification!r}; caller requires at least {min_verification!r}"
        return out
    out["status"] = "DETERMINED"
    out["result"] = {"value": rec.value, "effective_from": rec.effective_from, "effective_to": rec.effective_to,
                     "published_at": rec.published_at, "unit": getattr(rec, "unit", None)}
    if rec.contracts is not None:
        out["result"]["contracts"] = rec.contracts
    out["reason"] = f"{rec.id or out['record_ids']} in force [{rec.effective_from}, {rec.effective_to or '∞'}), {rec.verification}, {len(rec.sources)} source(s)"
    return out


def contract_schema() -> dict:
    """JSON Schema (draft 2020-12) of the dict returned by resolve(). Stable within contract_version."""
    status = list(STATUSES)
    nullable = lambda t: {"type": [t, "null"]}
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://github.com/David-Marina/marina-rules/contract/v2",
        "title": "Marina Rule Decision",
        "type": "object", "additionalProperties": False,
        "required": ["contract_version", "status", "rule", "trade_date", "scope", "result", "record_id",
                     "required_context", "missing_context", "context_conflicts", "known_gap_ids",
                     "evidence_refs", "verification", "ruleset_version", "ruleset_hash", "reason"],
        "properties": {
            "contract_version": {"const": CONTRACT_VERSION},
            "status": {"enum": status},
            "rule": {"type": "string"}, "trade_date": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
            "market": nullable("string"), "scope": {"type": "string"},
            "as_of": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
            "result": {"type": ["object", "null"], "properties": {
                "value": {}, "effective_from": {"type": "string"}, "effective_to": nullable("string"),
                "published_at": nullable("string"), "unit": nullable("string"),
                "contracts": {"type": "object", "description": "present only when the record covers part of the "
                              "product's contracts (docs/SCHEMA.md, Contract selectors)"}}},
            "tracking": {"type": "object", "additionalProperties": False, "required": ["tracked_through", "beyond"],
                         "description": "Per-exchange storage-scope tracking: the earliest date when all exchanges "
                                        "are tracked; beyond is true if any known date is exceeded, and null when "
                                        "otherwise not wholly tracked (docs/SCHEMA.md, Tracking registry).",
                         "properties": {"tracked_through": {"type": ["string", "null"], "pattern": r"^\d{4}-\d{2}-\d{2}$"},
                                        "beyond": {"type": ["boolean", "null"]}}},
            "warnings": {"type": "array", "items": {"enum": list(WARNINGS)},
                         "description": "carry-forward warnings on a DETERMINED answer for a date after tracked_through, or from an open-ended record of an untracked market"},
            "alternatives": {"type": "object", "additionalProperties": False,
                             "description": "what can be asked instead, on OUT_OF_COVERAGE only (empty otherwise): the "
                                            "rule names the scope has, names close to the one asked, the intervals the "
                                            "asked rule does have, scope names close to an unknown scope, or the market codes "
                                            "the scope is recorded on when it is not recorded on the one asked. A "
                                            "similar name is a different rule: read its definition before using it",
                             "properties": {"scope_rules": {"type": "array", "items": {"type": "string"}},
                                            "similar_rules": {"type": "array", "items": {"type": "string"}},
                                            "rule_intervals": {"type": "array", "items": {"type": "array"}},
                                            "similar_scopes": {"type": "array", "items": {"type": "string"}},
                                            "markets": {"type": "array", "items": {"type": "string"}}}},
            "record_id": nullable("string"),
            "record_ids": {"type":"array", "items":{"type":"string"}, "uniqueItems":True},
            "reason_code": {"enum":["NOT_FOR_SCOPE", "EXCHANGE_NOT_OPEN", "MISSING_EXCHANGE"]},
            "missing_markets": {"type":"array", "items":{"type":"string"}, "uniqueItems":True},
            "answered_markets": {"type":"array", "items":{"type":"string"}, "uniqueItems":True},
            "market_values": {"type":"object", "additionalProperties":{"type":"object"}},
            "required_context": {"type": "array", "items": {"type": "string"}},
            "missing_context": {"type": "array", "items": {"type": "string"}},
            "context_conflicts": {"type": "array", "items": {"type": "object"}},
            "known_gap_ids": {"type": "array", "items": {"type": "string", "pattern": r"^G-([A-Z]{2}-)?\d{4}$"}},
            "evidence_refs": {"type": "array", "items": {"type": "object", "properties": {
                "url": {"type": "string"}, "publisher": nullable("string"), "date": nullable("string"),
                "kind": {"enum": ["official", "secondary", None]}, "content_sha256": nullable("string")}}},
            "verification": {"enum": ["verified", "single-source", "unverified", None]},
            "ruleset_version": {"type": "string"}, "ruleset_hash": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
            "reason": {"type": "string"},
        },
    }


def _tick_map() -> dict:
    return registry.tick_map()


def capabilities(market_prefix: str = "cn") -> dict:
    """Machine-readable capability sheet: what can be asked, for which markets/scopes/dates, what context
    each scope needs, what the answer looks like, and what is known to be missing. Generated from the
    data, never hand-maintained; publish it next to each release."""
    market_prefix = require(read_argument(market_prefix, 'market_prefix', optional=False))
    return _capabilities_impl(market_prefix)


def _capabilities_impl(market_prefix: str = "cn") -> dict:
    """Implementation of capabilities for already-read arguments."""
    from . import records as _records, known_gaps as _gaps
    recs = [r for r in _records() if r.file.startswith(market_prefix + "/")]
    rules: dict[str, dict] = {}
    for r in recs:
        e = rules.setdefault(r.rule, {"scopes": set(), "markets": set(), "earliest": r.effective_from, "latest_open": False,
                                      "verification": {}})
        e["scopes"].add(r.scope); e["markets"].update(r.market.split("+"))
        e["earliest"] = min(e["earliest"], r.effective_from); e["latest_open"] |= r.effective_to is None
        e["verification"][r.verification] = e["verification"].get(r.verification, 0) + 1
        if r.contracts is not None:
            e.setdefault("contract_keyed", set()).add(r.scope)
    reg = _scopes(market_prefix)
    return {
        "capabilities_version": CONTRACT_VERSION, "ruleset_version": DATA_VERSION, "ruleset_hash": dataset_digest(),
        "entrypoints": {
            "python": {"resolve": "marina_rules.contract.resolve(rule, trade_date, scope, market, context, min_verification, "
                                  "as_of=None, require_tracked=False)",
                       "coverage": "marina_rules.coverage(market, scope, rules, start, end, as_of=None, contract=None, "
                                   "require_tracked=False)",
                       "tracked_through": "marina_rules.tracked_through(market, scope=None)",
                       "rules_for": "marina_rules.rules_for(scope, market=None) — rule names a scope has, with intervals",
                       "statutory_fee_floor": "marina_rules.statutory_fee_floor(turnover, side, date, market=None); "
                                              "statutory_fee_components(...) for the per-rule amounts and record ids",
                       "skill_text": "marina_rules.skill_text() — the usage notes shipped with the package",
                       "cli": "marina-rules | python -m marina_rules: query, rules, scopes, fees, check, adapt, mcp, capabilities, "
                              "schema, skill, version",
                       "limit_price": "marina_rules.limit_price(prev_close, scope, date, market, as_of=None)",
                       "diff": "python -m marina_rules.diff <from_tag> <to_tag>",
                       "check": "python -m marina_rules.check fills.csv",
                       "adapt": "marina-rules adapt trades.csv --format NAME [--bars FILE --bars-format NAME] — an "
                                "engine's trade export as checker rows; marina_rules.adapt.adapt_rows(...) in process"},
            "statuses": list(STATUSES),
            "market_reason_codes": ["NOT_FOR_SCOPE", "EXCHANGE_NOT_OPEN", "MISSING_EXCHANGE"],
            "missing_exchange": "missing_markets and answered_markets are sorted exchange lists; no answered values are exposed",

            "as_of": "optional ISO date on record_at/rule_at/coverage/resolve/limit_price/tick_size: answer only from "
                     "rules with published_at <= as_of; published later → NOT_YET_PUBLISHED, published_at null → "
                     "UNKNOWN_PUBLICATION; never falls back to an older record",
            "decision_schema": "python -m marina_rules.contract --schema",
            "tracking": "every decision carries tracking {tracked_through, beyond}; a DETERMINED answer for a date "
                        "after tracked_through warns CARRY_FORWARD_BEYOND_TRACKED (open-ended record of an untracked market: "
                        "CARRY_FORWARD_UNTRACKED) — a carry-forward, not a finding; require_tracked=True refuses it as "
                        "BEYOND_TRACKING (record_at / rule_at raise BeyondTracking)",
        },
        "preflight": ["pass dates as ISO 'YYYY-MM-DD' strings or date / datetime objects; any other spelling "
                      "(20200102, 2020/1/2, an int) raises ValueError — it is refused, never guessed",
                      "coverage() over the whole window before any computation",
                      "supply every key in scope.requires per security per day; Marina never infers them",
                      "stop on any status other than DETERMINED; cite known_gap_ids when present",
                      "on OUT_OF_COVERAGE read alternatives: the scope may hold the rule under another name "
                      "(scope_rules, similar_rules) or on another market code (markets) — a different name is a different "
                      "rule, check its definition",
                      "when tracking.beyond is true or warnings is not empty, say the answer is carried forward beyond "
                      "the date the sources were checked, or pass require_tracked=True",
                      "put citation() into every result"],
        "rules": {k: {"scopes": sorted(v["scopes"]), "markets": sorted(v["markets"]), "earliest_effective_from": v["earliest"],
                      "has_open_interval": v["latest_open"], "records_by_verification": v["verification"],
                      **({"contract_keyed_scopes": sorted(v["contract_keyed"])} if v.get("contract_keyed") else {})}
                  for k, v in sorted(rules.items())},
        "scopes": {k: {"description": v["description"], "requires": list(v["requires"]), "excludes": list(v["excludes"]),
                       "asserts": v.get("asserts") or {}, "rule_asserts": v.get("rule_asserts") or {}}
                   for k, v in sorted(reg.items())},
        "context_constraints": {"grammar": "data/<market>/scopes.yaml header: scalar = equality; {eq|in|not_in|min|max} with "
                                           "qualifiers from/to (trade-date window), unless/when (context condition), required; "
                                           "a list = every applicable entry must hold; null value = not supplied",
                                "on_violation": "MISSING_CONTEXT with context_conflicts / missing_context"},
        **({"contract_selectors": {
            "context_key": "contract — the exchange contract code, e.g. au2606; needed where rules[*].contract_keyed_scopes "
                           "lists the scope (otherwise MISSING_CONTEXT with missing_context ['contract'])",
            "grammar": "record/gap field contracts: {any|none: [clause]}; clause keys (AND): code {in|not_in}, "
                       "delivery_month {in|not_in}, months_to_delivery {min|max|in} = delivery month index minus trade "
                       "month index; docs/SCHEMA.md 'Contract selectors'"}}
           if any(r.contracts is not None for r in recs) else {}),
        "tick_families": {"rule": "tick_size", "map": dict(sorted(_tick_map().items())), "default": "stock",
                          "default_applies_to": "mainland securities scopes only (records on XSHG / XSHE / BJSE); a "
                                                "futures, Hong Kong or US scope has no tick family"},
        "context_vocabulary": sorted({c for v in reg.values() for c in v["requires"]}
                                     | ({"contract"} if any(r.contracts is not None for r in recs) else set())),
        "known_gaps": [{**{k: g[k] for k in ("gap_id", "market", "scope", "rule", "interval", "severity", "status")},
                        **({"contracts": g["contracts"]} if g.get("contracts") is not None else {})} for g in _gaps(market_prefix)],
        "tracking": {"entries": tracking_registry(market_prefix),
                     "untracked_markets": sorted(m for m in {x for r in recs for x in r.market.split("+")}
                                                 if tracked_through(m) is None),
                     "meaning": 'After tracked_through, every answering record is a carry-forward, including a closed record. On an untracked market or scope, open-ended answers remain flagged on every date; closed answers are also flagged after the data/VERSION release day. require_tracked refuses those carry-forwards.'},
        "not_in_scope": ["market data", "security master", "point-in-time ST / listing histories", "matching, slippage, strategy"],
    }


from . import _gaps_for, _scopes
from .cli import argument_parser, cli_errors, cli_value, CLIInputError


@cli_errors
def main(argv=None) -> int:
    import sys
    from .read import read_cli_context
    a = list(sys.argv[1:] if argv is None else argv)
    parser = argument_parser("marina-rules query")
    if a and a[0] == "--schema":
        parser.add_argument("--schema", action="store_true")
        parser.parse_args(a)
        print(json.dumps(contract_schema(), indent=1, allow_nan=False))
        return 0
    if a and a[0].split("=", 1)[0] == "--capabilities":
        parser.add_argument("--capabilities", nargs="?", const="cn")
        ns = parser.parse_args(a)
        from .read import require, read_argument
        prefix = cli_value(require, read_argument(ns.capabilities, "market_prefix"))
        print(json.dumps(_capabilities_impl(prefix), ensure_ascii=False, indent=1, allow_nan=False))
        return 0
    for name in ("rule", "date", "scope"):
        parser.add_argument(name)
    parser.add_argument("market", nargs="?")
    parser.add_argument("--context", default=None)
    parser.add_argument("--min", default="single-source", dest="minimum")
    parser.add_argument("--as-of")
    parser.add_argument("--require-tracked", action="store_true")
    ns = parser.parse_args(a)
    ctx = None if ns.context is None else cli_value(read_cli_context, ns.context)
    d = cli_value(resolve, ns.rule, ns.date, ns.scope, ns.market, ctx, ns.minimum,
                as_of=ns.as_of, require_tracked=ns.require_tracked)
    print(json.dumps(d, ensure_ascii=False, indent=1, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
