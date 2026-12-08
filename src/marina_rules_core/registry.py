"""Dataset knowledge, loaded once and indexed; no market facts are inferred here.

Allocation conventions are negative evidence only. They must never upgrade a stamp.
Legacy entry-point spelling differences are declared as alias acceptance profiles.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from collections.abc import Mapping, Set
import difflib
import re
import datetime
from bisect import bisect_right
from itertools import combinations
import yaml


class RegistryGap(ValueError):
    """The registry does not declare this fact; callers must not guess it."""


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({k: _freeze(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(v) for v in value)
    return value


@dataclass(frozen=True)
class MarketInfo:
    mic: str
    registry: str
    kind: str
    aliases: tuple
    opened: str = None
    opened_record: str = None


@dataclass(frozen=True)
class ScopeInfo:
    name: str
    registry: str
    markets: tuple
    security_class: object
    requires: tuple
    asserts: Mapping
    excludes: tuple
    lookup: Mapping
    selected_by: Mapping
    spec: Mapping


@dataclass(frozen=True)
class CodeInfo:
    exchange: object
    security_class: object
    board: object
    basis: str


@dataclass(frozen=True)
class KeyInfo:
    name: str
    type: str
    values: tuple
    minimum: object
    maximum: object
    spec: Mapping


@dataclass(frozen=True)
class RuleInfo:
    name: str
    context: object
    group: str
    context_by_registry: Mapping


# File locations are layout, not market-selection policy. Keep them in one table.
FILES = {'markets': 'markets.yaml', 'rules': 'cn/rules.yaml',
         'allocation': 'cn/code_allocation.yaml', 'scopes': '{registry}/scopes.yaml'}


def _object(properties, required=None):
    return dict(type='object', properties=properties,
                required=list(properties) if required is None else required, additionalProperties=False)


def _array(items): return dict(type='array', items=items)
def _map(items): return dict(type='object', additionalProperties=items)


_STRING = {'type': 'string', 'minLength': 1}
_STRINGS = _array(_STRING)
_BOOL = {'type': 'boolean'}
_INT = {'type': 'integer'}
_DATE = {'type': 'string', 'format': 'date'}
_SCALAR = {'type': ['string', 'boolean', 'integer']}
_CLASS = {'enum': [None, 'stock', 'b_share', 'fund', 'bond', 'fund_or_bond', 'convertible', 'reits', 'futures']}
_ORDER = _object({'order': dict(_STRINGS, minItems=1), 'by_market': _map(dict(_STRINGS, minItems=1))})
_LOOKUP = {'oneOf': [_STRING, _object({'scope': _STRING, 'by_market': _map(_STRING), 'by_registry': _map(_STRING)})]}
_CONDITION = _object({'eq': _SCALAR, 'in': _array(_SCALAR), 'not_in': _array(_SCALAR),
                      'min': _INT, 'max': _INT, 'from': _DATE, 'to': _DATE,
                      'when': _map(_SCALAR), 'unless': _map(_SCALAR), 'required': _BOOL}, [])
_ASSERTION = {'oneOf': [_SCALAR, _CONDITION, _array(_CONDITION)]}
_CONTEXT = _object({'type': {'enum': ['bool', 'int', 'enum', 'str']}, 'values': _STRINGS,
                    'min': _INT, 'max': _INT, 'event': _BOOL, 'wanted': _STRING,
                    'adapter_min': _INT, 'adapter_validate': _BOOL,
                    'adapter_type': {'enum': ['bool', 'int', 'str']}}, ['type'])
_SCOPE = _object({
    'description': _STRING, 'requires': _STRINGS, 'excludes': _STRINGS,
    'asserts': _map(_ASSERTION),
    'rule_asserts': _map(_object({'requires': _STRINGS, 'asserts': _map(_ASSERTION)}, [])),
    'markets': _STRINGS, 'security_class': _CLASS,
    'lookup': dict(_map(_LOOKUP), required=['default']),
    'lookup_candidates': _map(dict(_STRINGS, minItems=1)),
    'price_lookup': _map(_ORDER), 'selected_by': _map(_SCALAR),
    'substitute': _map(_object({'value': {'type': 'number'}, 'gap': _STRING,
                               'boundary': {'const': 'first_record'}})),
    'statutory_transfer_lookup': _ORDER, 'expose_tick_family': _BOOL,
}, ['description', 'requires', 'markets', 'security_class', 'lookup', 'price_lookup'])
# This grammar drives both runtime validation and the published JSON Schema.
DOCUMENT_SCHEMAS = {
    'markets.yaml': _object({'schema': {'const': 1.3},
        'markets': _map(_object({'registry': _STRING, 'kind': {'enum': ['securities', 'futures']},
            'record': _STRING, 'basis': {'const': 'convention'},
            'opened': _DATE, 'opened_record': _STRING,
            'aliases': _array(_object({'token': _STRING,
                'accepted_by': _array({'enum': ['board_suffix', 'board_prefix', 'code_exchange', 'adapter']})}))},
            ['registry', 'kind', 'record', 'basis', 'aliases'])),
        'selection': _object({k: _STRING for k in ('unspecified_registry', 'unknown_registry', 'mixed_registry',
                                                  'statutory_fee_market', 'default_scope')})}),
    'code_allocation.yaml': _object({'schema': {'const': 1.3}, 'allocation': _array(_object({
        'prefix': dict(_STRING, pattern=r'^[0-9]{1,6}$'), 'exchange': {'type': ['string', 'null']},
        'security_class': _CLASS, 'board': {'type': ['string', 'null']},
        'from': {'oneOf': [_DATE, {'type': 'null'}]}, 'to': {'oneOf': [_DATE, {'type': 'null'}]},
        'basis': {'const': 'convention'}}))}),
    'rules.yaml': _object({'schema': {'const': 1.3}, 'rules': _map(_object({
        'context': {'oneOf': [_STRINGS, {'type': 'null'}]},
        'group': {'enum': ['fee', 'trading_fee', 'family', 'scope']}, 'context_by_registry': _map(_STRINGS)}))}),
    'scopes.yaml': _object({'schema': {'const': 1.3}, 'market': _STRING, 'scopes': _map(_SCOPE),
                           'context_keys': _map(_CONTEXT), 'adapter_output_fields': _STRINGS},
                          ['schema', 'market', 'scopes', 'context_keys']),
}
_TOP_KEYS = {name: set(spec['properties']) for name, spec in DOCUMENT_SCHEMAS.items()}


def json_schema():
    return {'$schema': 'https://json-schema.org/draft/2020-12/schema',
            'title': 'Marina registry documents, schema 1.3', 'oneOf': list(DOCUMENT_SCHEMAS.values())}


def _validate_node(value, spec, where):
    """Validate our small, explicit schema vocabulary without a JSON-Schema dependency."""
    def fail(reason): raise ValueError(f'{where}: {reason}')
    if 'oneOf' in spec:
        errors, successes = [], 0
        for alternative in spec['oneOf']:
            try:
                _validate_node(value, alternative, where)
                successes += 1
            except ValueError as exc:
                errors.append(str(exc))
        if successes != 1:
            fail('expected exactly one declared shape; ' + '; '.join(errors))
        return
    if 'const' in spec and (type(value) is not type(spec['const']) or value != spec['const']):
        fail(f"expected {spec['const']!r}")
    if 'enum' in spec and not any(type(value) is type(v) and value == v for v in spec['enum']):
        fail(f"expected one of {spec['enum']!r}")
    if 'type' in spec:
        types = spec['type'] if isinstance(spec['type'], list) else [spec['type']]
        checks = {'object': isinstance(value, dict), 'array': isinstance(value, list),
                  'string': isinstance(value, str), 'boolean': type(value) is bool,
                  'integer': type(value) is int, 'number': type(value) in (int, float), 'null': value is None}
        if not any(checks[t] for t in types): fail(f'expected type {types}')
    if isinstance(value, dict):
        if any(not isinstance(k, str) for k in value): fail('keys must be strings')
        required = spec['required'] if 'required' in spec else []
        if set(required) - set(value): fail(f'missing keys {sorted(set(required) - set(value))}')
        props = spec['properties'] if 'properties' in spec else {}
        extra = spec['additionalProperties']
        for k, v in value.items():
            if k in props: _validate_node(v, props[k], f'{where}.{k}')
            elif extra is False: fail(f'unknown key {k!r}')
            else: _validate_node(v, extra, f'{where}.{k}')
    if isinstance(value, list):
        if 'minItems' in spec and len(value) < spec['minItems']: fail('empty order')
        for i, v in enumerate(value): _validate_node(v, spec['items'], f'{where}[{i}]')
    if isinstance(value, str):
        if 'minLength' in spec and len(value) < spec['minLength']: fail('empty string')
        if 'pattern' in spec and re.fullmatch(spec['pattern'], value) is None: fail('invalid spelling')
        if 'format' in spec:
            if re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value) is None: fail('invalid ISO date')
            try: datetime.date.fromisoformat(value)
            except ValueError: fail('invalid ISO date')


def _known_directories(path):
    root = path.parent if path.name == 'markets.yaml' else path.parent.parent
    return ', '.join(sorted(p.name for p in root.iterdir() if p.is_dir() and any(p.glob('*.yaml'))))


class UniqueKeyLoader(yaml.SafeLoader):
    """Registry mappings must not silently replace a declaration."""


def _unique_mapping(loader, node, deep=False):
    out = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in out:
            raise ValueError(f'duplicate YAML key {key!r} at {key_node.start_mark}')
        out[key] = loader.construct_object(value_node, deep=deep)
    return out


UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def document(path):
    """Read and strictly validate a registry document; absence is never an empty registry."""
    path = Path(path)
    known = _known_directories(path)
    try:
        with path.open(encoding='utf-8') as fh:
            doc = yaml.load(fh, Loader=UniqueKeyLoader)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ValueError(f'{path}: unreadable registry ({exc}); known registries: {known}') from None
    if not isinstance(doc, dict):
        raise ValueError(f'{path}: registry must be a mapping; known registries: {known}')
    check_top_keys(path, doc)
    return doc


def check_top_keys(path, doc):
    name = Path(path).name
    if name in _TOP_KEYS:
        extra = set(doc) - _TOP_KEYS[name]
        if extra:
            raise ValueError(f'{path}: unknown top-level keys {sorted(extra)}')
        _validate_node(doc, DOCUMENT_SCHEMAS[name], str(path))


def _from_yaml(data_dir, records=None):
    """Raw serializable registry payload, also used by the precompiler."""
    market_doc = document(Path(data_dir) / FILES['markets'])
    markets = market_doc['markets']
    prefixes = sorted({v['registry'] for v in markets.values()})
    scopes, contexts, rules, allocation, outputs = {}, {}, {}, [], {}
    for prefix in prefixes:
        doc = document(Path(data_dir) / FILES['scopes'].format(registry=prefix))
        scopes[prefix] = doc['scopes']
        contexts[prefix] = doc['context_keys']
        if 'adapter_output_fields' in doc:
            outputs[prefix] = doc['adapter_output_fields']
    # A declaration file is required where present in this schema's manifest.
    rules.update(document(Path(data_dir) / FILES['rules'])['rules'])
    allocation.extend(document(Path(data_dir) / FILES['allocation'])['allocation'])
    payload = dict(markets=markets, scopes=scopes, contexts=contexts, rules=rules, allocation=allocation, selection=market_doc['selection'], outputs=outputs)
    _validate(payload)
    _validate_references(payload, data_dir, records)
    return payload


def _validate(data):
    names = [s for scopes in data['scopes'].values() for s in scopes]
    if len(names) != len(set(names)):
        raise ValueError('scope names must be unique across registries')
    for scopes in data['scopes'].values():
        for name, spec in scopes.items():
            if set(spec['markets']) - set(data['markets']):
                raise ValueError(f'scopes.yaml: scopes.{name}.markets: unknown MIC')
            for rule_name, entry in spec['lookup'].items():
                if rule_name != 'default' and rule_name not in data['rules']:
                    raise ValueError(f'scopes.yaml: scopes.{name}.lookup: unknown rule {rule_name}')
                targets = [entry] if isinstance(entry, str) else [entry['scope']] + list(entry['by_market'].values()) + list(entry['by_registry'].values())
                if any(t != 'self' and t not in names for t in targets):
                    raise ValueError(f'scopes.yaml: scopes.{name}.lookup: unknown target')
            if 'default' not in spec['lookup']:
                raise ValueError(f'{name}: missing explicit lookup default')
            orders = list(spec['price_lookup'].items())
            if 'statutory_transfer_lookup' in spec:
                orders.append(('transfer_fee_each_side', spec['statutory_transfer_lookup']))
            for rule_name, entry in orders:
                if rule_name not in data['rules']:
                    raise ValueError(f'scopes.yaml: scopes.{name}.price_lookup: unknown rule {rule_name}')
                for order in [entry['order']] + list(entry['by_market'].values()):
                    if any(t != 'self' and t not in names for t in order):
                        raise ValueError(f'scopes.yaml: scopes.{name}: unknown lookup order target')
    context_names = {key for keys in data['contexts'].values() for key in keys}
    for name, spec in data['rules'].items():
        contexts = ([] if spec['context'] is None else list(spec['context']))
        contexts += [key for keys in spec['context_by_registry'].values() for key in keys]
        if set(contexts) - context_names:
            raise ValueError(f'{name}: unknown context declaration')

    prefixes = set(data['scopes'])
    contexts = {key: spec for specs in data['contexts'].values() for key, spec in specs.items()}
    def known(values, allowed, where):
        unknown = set(values) - set(allowed)
        if unknown:
            raise ValueError(f'{where}: unknown names {sorted(unknown)}')
    for key in ('unspecified_registry', 'unknown_registry', 'mixed_registry'):
        known([data['selection'][key]], prefixes, f'markets.yaml: selection.{key}')
    known([data['selection']['default_scope']], names, 'markets.yaml: selection.default_scope')
    known(data['selection']['statutory_fee_market'].split('+'), data['markets'],
          'markets.yaml: selection.statutory_fee_market')
    for prefix, specs in data['contexts'].items():
        for key, spec in specs.items():
            where = f'{prefix}/scopes.yaml: context_keys.{key}'
            if spec['type'] == 'enum' and ('values' not in spec or not spec['values']):
                raise ValueError(f'{where}.values: enum needs a nonempty domain')
            if 'values' in spec and spec['type'] != 'enum':
                raise ValueError(f'{where}.values: only enums declare values')
            if any(k in spec for k in ('min', 'max', 'adapter_min')) and spec['type'] != 'int':
                raise ValueError(f'{where}: integer bounds require type int')
            if 'min' in spec and 'max' in spec and spec['min'] > spec['max']:
                raise ValueError(f'{where}: reversed integer bounds')
    def context_value(key, value, where):
        known([key], contexts, where)
        spec = contexts[key]
        kind = spec['type']
        valid = ((kind == 'bool' and type(value) is bool)
                 or (kind == 'int' and type(value) is int)
                 or (kind == 'str' and isinstance(value, str))
                 or (kind == 'enum' and isinstance(value, str) and 'values' in spec and value in spec['values']))
        if not valid:
            raise ValueError(f'{where}: value does not match context type/domain {kind}')
    def assertions(entries, where):
        for key, entry in entries.items():
            known([key], contexts, where)
            conditions = entry if isinstance(entry, list) else [entry]
            for condition in conditions:
                if not isinstance(condition, dict):
                    context_value(key, condition, where + '.' + key)
                    continue
                if 'eq' in condition: context_value(key, condition['eq'], where + '.' + key + '.eq')
                for field in ('in', 'not_in'):
                    if field in condition:
                        for value in condition[field]: context_value(key, value, where + '.' + key + '.' + field)
                if any(field in condition for field in ('min', 'max')) and contexts[key]['type'] != 'int':
                    raise ValueError(f'{where}.{key}: integer assertion bounds require type int')
                for field in ('when', 'unless'):
                    if field in condition:
                        for other, value in condition[field].items():
                            context_value(other, value, where + '.' + key + '.' + field + '.' + other)
    for prefix, specs in data['scopes'].items():
        for name, spec in specs.items():
            where = f'{prefix}/scopes.yaml: scopes.{name}'
            known(spec['requires'], contexts, where + '.requires')
            if 'excludes' in spec: known(spec['excludes'], names, where + '.excludes')
            for field in ('asserts', 'selected_by'):
                if field in spec: known(spec[field], contexts, where + '.' + field)
            if 'asserts' in spec: assertions(spec['asserts'], where + '.asserts')
            if 'selected_by' in spec:
                for key, value in spec['selected_by'].items(): context_value(key, value, where + '.selected_by.' + key)
            if 'rule_asserts' in spec:
                known(spec['rule_asserts'], data['rules'], where + '.rule_asserts')
                for rule_name, entry in spec['rule_asserts'].items():
                    for field in ('requires', 'asserts'):
                        if field in entry:
                            known(entry[field], contexts, where + '.rule_asserts.' + rule_name + '.' + field)
                    if 'asserts' in entry: assertions(entry['asserts'], where + '.rule_asserts.' + rule_name + '.asserts')
            for field in ('lookup', 'price_lookup'):
                for rule_name, entry in spec[field].items():
                    if isinstance(entry, dict):
                        known((m for selector in entry['by_market'] for m in selector.split('+')),
                              data['markets'], where + '.' + field + '.' + rule_name + '.by_market')
                        if 'by_registry' in entry:
                            known(entry['by_registry'], prefixes, where + '.lookup.' + rule_name + '.by_registry')
            if 'statutory_transfer_lookup' in spec:
                known((m for selector in spec['statutory_transfer_lookup']['by_market'] for m in selector.split('+')),
                      data['markets'], where + '.statutory_transfer_lookup.by_market')
            if 'substitute' in spec: known(spec['substitute'], data['rules'], where + '.substitute')
    seen_prefixes = set()
    for i, entry in enumerate(data['allocation']):
        if entry['prefix'] in seen_prefixes:
            raise ValueError(f"duplicate code allocation prefix {entry['prefix']!r}")
        seen_prefixes.add(entry['prefix'])
        where = f"{FILES['allocation']}: allocation[{i}]"
        if entry['exchange'] is not None: known([entry['exchange']], data['markets'], where + '.exchange')
        if entry['board'] is not None:
            known([entry['board']], contexts['board']['values'], where + '.board')
        if entry['from'] is not None and entry['to'] is not None and entry['from'] >= entry['to']:
            raise ValueError(f'{where}: reversed allocation dates')
    for name, spec in data['rules'].items():
        known(spec['context_by_registry'], prefixes, f"{FILES['rules']}: rules.{name}.context_by_registry")



def record_references(path, doc):
    """Only the registry interpreter knows which fields carry record provenance."""
    if Path(path).name == 'markets.yaml':
        refs = []
        for mic, spec in doc['markets'].items():
            refs.append((f'{path}: markets.{mic}.record', spec['record'], mic, None))
            if ('opened' in spec) != ('opened_record' in spec):
                raise ValueError(f'{path}: {mic}: opened and opened_record must occur together')
            if 'opened' in spec:
                refs.append((f'{path}: markets.{mic}.opened_record', spec['opened_record'], mic, spec['opened']))
        return tuple(refs)
    return ()


def check_record_references(references, ids, records=None):
    by_id = {} if records is None else {r.id:r for r in records}
    for where, record_id, mic, opened in references:
        if record_id not in ids:
            raise ValueError(f'{where}: unknown record id {record_id!r}')
        if record_id in by_id and mic not in by_id[record_id].market.split('+'):
            raise ValueError(f'{where}: record {record_id!r} is not of that market')
        if opened is not None and record_id in by_id:
            if by_id[record_id].market != mic:
                raise ValueError(f'{where}: market must be exactly {mic}')
            if by_id[record_id].effective_from != opened:
                raise ValueError(f'{where}: effective_from must equal opened')
            if any(mic in r.market.split('+') and r.effective_from < opened for r in records):
                raise ValueError(f'{where}: record effective_from earlier than opened')

def validate_candidates(declared, records):
    """Shared by the record loader, registry loader and precompiler."""
    for name, spec in declared.items():
        for mic, candidates in spec.get('lookup_candidates', {}).items():
            if mic not in spec['markets']:
                raise ValueError(f'{name}.lookup_candidates: exchange outside scope markets: {mic}')
            targets = [name if t == 'self' else t for t in candidates]
            if not targets or len(set(targets)) != len(targets) or any(t not in declared for t in targets):
                raise ValueError(f'{name}.lookup_candidates: duplicate, empty or unknown target')
            if any(mic not in declared[t]['markets'] for t in targets):
                raise ValueError(f'{name}.lookup_candidates: target does not include {mic}')
            if any(isinstance(entry, dict) and any(mic in key.split('+') for key in entry['by_market'])
                   for entry in spec['lookup'].values()):
                raise ValueError(f'{name}.lookup_candidates: contradictory by_market declaration for {mic}')
    return _derive_candidates(declared, records)


def _validate_references(data, data_dir, records=None):
    from . import _records_from_yaml, _gaps_from_yaml
    if records is None:
        records = _records_from_yaml(str(data_dir))
    ids = {r.id for r in records}
    by_id = {r.id: r for r in records}
    declared = {name: spec for scopes in data['scopes'].values() for name, spec in scopes.items()}
    for rec in records:
        if rec.scope not in declared:
            raise ValueError(f'{rec.id}: undeclared scope {rec.scope!r}')
        if set(rec.market.split('+')) - set(declared[rec.scope]['markets']):
            raise ValueError(f'{rec.id}: market {rec.market} outside scope {rec.scope}.markets')
    check_record_references(record_references(FILES['markets'], data), ids, records)
    validate_candidates(declared, records)
    for prefix, scopes in data['scopes'].items():
        gap_ids = {g['gap_id'] for g in _gaps_from_yaml(str(data_dir), prefix)}
        for name, spec in scopes.items():
            if 'substitute' in spec:
                for rule, entry in spec['substitute'].items():
                    if entry['gap'] not in gap_ids:
                        raise ValueError(f'{prefix}/scopes.yaml: scopes.{name}.substitute.{rule}.gap: unknown gap id')
                    if not any(r.scope == name and r.rule == rule for r in records):
                        raise ValueError(f'{prefix}/scopes.yaml: scopes.{name}.substitute.{rule}.boundary: no records')



@lru_cache(maxsize=None)
def _load(data_dir):
    from . import _compiled_for
    compiled = _compiled_for(data_dir)
    from . import _records_from_yaml, records as current_records, DATA_DIR
    if compiled is None:
        records = current_records() if str(data_dir) == str(DATA_DIR) else _records_from_yaml(data_dir)
        data = _from_yaml(data_dir, records)
    else:
        data, records = compiled['registry'], compiled['records']
    return _index(data, records)


def _index(data, records):
    markets, scopes, keys, rules, aliases = {}, {}, {}, {}, {}
    for mic, s in data['markets'].items():
        markets[mic] = MarketInfo(mic, s['registry'], s['kind'], tuple(a['token'] for a in s['aliases']),
                                  s.get('opened'), s.get('opened_record'))
        for a in s['aliases']:
            token = a['token']
            if token in aliases:
                raise ValueError(f'duplicate exchange alias {token}')
            aliases[token] = (mic, tuple(a['accepted_by']))
    for prefix, reg in data['scopes'].items():
        for name, s in reg.items():
            # Optional constraint fields retain their documented empty meaning.
            scopes[name] = ScopeInfo(name, prefix, tuple(s['markets']), s['security_class'], tuple(s['requires']),
                                    _freeze(s['asserts'] if 'asserts' in s else {}), tuple(s['excludes'] if 'excludes' in s else ()),
                                    _freeze(s['lookup']), _freeze(s['selected_by'] if 'selected_by' in s else {}), _freeze(s))
    for prefix, reg in data['contexts'].items():
        for name, s in reg.items():
            info = KeyInfo(name, s['type'], tuple(s['values'] if 'values' in s else ()),
                           s['min'] if 'min' in s else None, s['max'] if 'max' in s else None, _freeze(s))
            if name in keys and keys[name] != info:
                raise ValueError(f'conflicting context key {name}')
            keys[name] = info
    for name, s in data['rules'].items():
        rules[name] = RuleInfo(name, None if s['context'] is None else tuple(s['context']), s['group'], _freeze(s['context_by_registry']))
    allocations = {}
    for s in data['allocation']:
        allocations.setdefault(len(s['prefix']), {})[s['prefix']] = s
    groups = {g: frozenset(r.name for r in rules.values() if r.group == g) for g in ('fee', 'trading_fee', 'family', 'scope')}
    profiles = {p: MappingProxyType({t: m for t, (m, ps) in aliases.items() if p in ps}) for p in {p for _, ps in aliases.values() for p in ps}}
    families, members = set(), {}
    for s in scopes.values():
        tick = s.lookup['tick_size'] if 'tick_size' in s.lookup else s.lookup['default']
        target = tick if isinstance(tick, str) else tick['scope']
        if s.registry == data['selection']['unspecified_registry'] and s.security_class == 'stock':
            families.add(s.name if target == 'self' else target)
        session = s.lookup['session_schedule'] if 'session_schedule' in s.lookup else s.lookup['default']
        target = session if isinstance(session, str) else session['scope']
        if s.registry == data['selection']['unspecified_registry'] and target not in ('self', s.name):
            members[s.name] = target
    classes = {c: {p: r['exchange'] for rows in allocations.values() for p, r in rows.items() if r['security_class'] == c}
               for c in {r['security_class'] for r in data['allocation']}}
    price_selectors = _derive_orders(scopes, records)
    storage_selectors = _derive_candidates({n: s.spec for n, s in scopes.items()}, records)
    first_records = {}
    for r in records:
        key = (r.scope, r.rule)
        if key not in first_records or r.effective_from < first_records[key]:
            first_records[key] = r.effective_from
    return dict(markets=markets, price_selectors=price_selectors, storage_selectors=storage_selectors, first_records=first_records, scopes=scopes, keys=keys, rules=rules, aliases=aliases,
                allocations=allocations, contexts=data['contexts'], selection=_freeze(data['selection']), outputs=_freeze(data['outputs']), profiles=profiles, groups=groups,
                stock_families=frozenset(families), members=members, classes=classes,
                events=tuple(s for s in scopes.values() if s.selected_by),
                event_keys=tuple(k for k, v in keys.items() if 'event' in v.spec and v.spec['event']))


def _data():
    from . import DATA_DIR
    return _load(DATA_DIR)


def _item(collection, name):
    items = _data()[collection]
    if name in items:
        return items[name]
    close = difflib.get_close_matches(str(name), items, n=5, cutoff=0)
    label = {'keys': 'context key', 'scopes': 'scope', 'markets': 'market', 'rules': 'rule', 'aliases': 'alias'}[collection]
    raise RegistryGap(f'unknown {label} {name!r}; closest known names: {", ".join(close)}')


def market(mic): return _item('markets', mic)
def scope(name): return _item('scopes', name)
def rule(name): return _item('rules', name)
def context_key(name): return _item('keys', name)
def scope_names(): return tuple(_data()['scopes'])
def context_names(prefix=None):
    if prefix is None:
        return tuple(_data()['keys'])
    return tuple(_data()['contexts'][prefix])
def rule_names(): return tuple(_data()['rules'])
def prefixes(data_dir=None):
    if data_dir is None:
        return tuple(sorted({m.registry for m in _data()['markets'].values()}))
    doc = document(Path(data_dir) / FILES['markets'])
    return tuple(sorted({m['registry'] for m in doc['markets'].values()}))


def require_prefix(prefix):
    known = prefixes()
    if prefix not in known:
        raise ValueError(f'unknown registry {prefix!r}; known registries: {", ".join(known)}')
    return prefix


def aliases(profile):
    return _data()['profiles'][profile]


def alias(token):
    return _item('aliases', token)[0]


def securities_exchanges(prefix):
    return frozenset(m.mic for m in _data()['markets'].values() if m.registry == prefix and m.kind == 'securities')


def rules_in_groups(*groups):
    return frozenset().union(*(_data()['groups'][g] for g in groups))


def require_open(mic, date):
    if mic is None or date is None:
        return
    closed = {m: market(m).opened for m in mic.split('+')
              if market(m).opened is not None and date < market(m).opened}
    if closed:
        from .markets import ExchangeNotOpen
        raise ExchangeNotOpen(closed)


def _candidate_target(scope_name, rule_name, mic, date):
    boundaries, winners = _data()['storage_selectors'].get((scope_name, rule_name, mic), ((), ()))
    position = bisect_right(boundaries, date) - 1
    return winners[position] if position >= 0 else None


def tracking_scope(rule_name, scope_name, mic, date):
    """Return a declared record-bearing scope, or explicitly None when absent.

    Unknown scopes/rules and invalid declarations remain errors. A missing
    interval in a declared candidate selector is an untracked outcome.
    """
    s = scope(scope_name)
    rule(rule_name)
    require_open(mic, date)
    if mic in s.spec.get('lookup_candidates', {}):
        return _candidate_target(scope_name, rule_name, mic, date)
    return lookup_scope(rule_name, scope_name, mic, date)


def lookup_scope(rule_name, scope_name, mic=None, date=None):
    s = scope(scope_name)
    rule(rule_name)
    require_open(mic, date)
    if mic in s.spec.get('lookup_candidates', {}):
        boundaries, winners = _data()['storage_selectors'].get((scope_name, rule_name, mic), ((), ()))
        if date is None:
            targets = set(winners) - {None}
            # Undated inventory can name a storage scope only when it is unique.
            if len(targets) == 1:
                return next(iter(targets))
            raise RecordLookupGap(f'{rule_name} for {scope_name} on {mic}: supply a date to identify the applicable record')
        target = _candidate_target(scope_name, rule_name, mic, date)
        if target is not None:
            return target
        raise RecordLookupGap(f'no record of {rule_name} for {scope_name} on {mic} on {date}')
    entry = s.lookup[rule_name] if rule_name in s.lookup else s.lookup['default']
    if isinstance(entry, str):
        target = entry
    elif isinstance(entry, Mapping):
        # Existing Joint semantics: only an exact declared selector is rewritten.
        if mic in entry['by_market']:
            target = entry['by_market'][mic]
        elif mic is None:
            target = entry['scope']
        else:
            families = {prefix_for(m) for m in mic.split('+')}
            if len(families) == 1:
                prefix = next(iter(families))
                target = entry['by_registry'][prefix] if prefix in entry['by_registry'] else entry['scope']
            elif len(families) > 1:
                target = entry['scope']  # Preserved legacy mixed-market semantics.
            else:
                raise RegistryGap('empty market selector')
    else:
        raise RegistryGap(f'invalid lookup declaration for {scope_name}/{rule_name}')
    return scope_name if target == 'self' else target


def lookup_candidates(scope_name, mic):
    """Declared storage scopes for gap diagnostics, never an ordered lookup."""
    candidates = scope(scope_name).spec.get('lookup_candidates', {})
    return tuple(scope_name if t == 'self' else t for t in candidates[mic]) if mic in candidates else (scope_name,)


def storage_scopes(rule_name, scope_name, mic):
    """Undated inventory, not a record selection or fallback."""
    s = scope(scope_name)
    rule(rule_name)
    if mic in s.spec.get('lookup_candidates', {}):
        return lookup_candidates(scope_name, mic)
    return (lookup_scope(rule_name, scope_name, mic),)


def required_context(rule_name, scope_name, prefix):
    s, r = scope(scope_name), rule(rule_name)
    context = r.context_by_registry[prefix] if prefix in r.context_by_registry else r.context
    required = list(s.requires) if context is None else [k for k in s.requires if k in context]
    if 'rule_asserts' in s.spec and rule_name in s.spec['rule_asserts']:
        spec = s.spec['rule_asserts'][rule_name]
        if 'requires' in spec:
            required += [k for k in spec['requires'] if k not in required]
    return required


def code(digits, date=None):
    return _code_info(digits, date)


def _code_info(digits, date):
    if not isinstance(digits, str) or len(digits) != 6 or not digits.isascii() or not digits.isdigit():
        raise RegistryGap(f'not a six-digit code: {digits!r}')
    found = []
    for length in sorted(_data()['allocations'], reverse=True):
        rows = _data()['allocations'][length]
        prefix = digits[:length]
        if prefix in rows:
            s = rows[prefix]
            if date is not None and ((s['from'] is not None and date < str(s['from'])) or (s['to'] is not None and date >= str(s['to']))):
                continue
            return CodeInfo(s['exchange'], s['security_class'], s['board'], s['basis'])
    return CodeInfo(None, None, None, 'convention')


def selected_facts(ctx):
    out = {}
    for s in _data()['events']:
        if all(type(ctx.get(k)) is type(v) and ctx[k] == v for k, v in s.selected_by.items()):
            out[next(iter(s.selected_by))] = s.name
    return out


class RecordLookupGap(RegistryGap):
    """A valid declared lookup order has no applicable record (not an invalid scope)."""


def _derive_candidates(scopes, records):
    """Unordered storage candidates: overlapping scopes are a dataset error."""
    result = {}
    for name, spec in scopes.items():
        for mic, candidates in spec.get('lookup_candidates', {}).items():
            targets = {name if t == 'self' else t for t in candidates}
            rules = {r.rule for r in records if r.scope in targets and mic in r.market.split('+')}
            for rule in rules:
                rows = [r for r in records if r.rule == rule and r.scope in targets and mic in r.market.split('+')]
                boundaries = sorted({d for r in rows for d in (r.effective_from, r.effective_to) if d is not None})
                winners = []
                for day in boundaries:
                    active = {r.scope for r in rows if r.active_on(day)}
                    if len(active) > 1:
                        raise ValueError(f'{name}.lookup_candidates: overlapping scopes for {rule}/{mic} on {day}: {sorted(active)}')
                    winners.append(next(iter(active)) if active else None)
                result[(name, rule, mic)] = (tuple(boundaries), tuple(winners))
    return result


def _derive_orders(scopes, records):
    """Compile declared search orders from actual records once, including strict selection.

    Query-time selection is a dictionary lookup and binary search. Record boundaries
    and identifiers are never copied into registry YAML. Conflicts/publication checks
    remain with record_at: the first scope with any applicable record wins.
    """
    selectors = {None}
    by_rule_scope = {}
    for r in records:
        by_rule_scope.setdefault((r.rule, r.scope), []).append(r)
        parts = sorted(set(r.market.split('+')))
        selectors.update(frozenset(c) for n in range(1, len(parts) + 1) for c in combinations(parts, n))
    result = {}
    for s in scopes.values():
        entries = list(s.spec['price_lookup'].items())
        if 'statutory_transfer_lookup' in s.spec:
            entries.append(('transfer_fee_each_side', s.spec['statutory_transfer_lookup']))
        for rule_name, entry in entries:
            overrides = {frozenset(k.split('+')): v for k, v in entry['by_market'].items()}
            for mic in selectors:
                declared = overrides[mic] if mic in overrides else entry['order']
                order = tuple(dict.fromkeys(s.name if t == 'self' else t for t in declared))
                for strict in (False, True):
                    candidates = {target: tuple(r for r in by_rule_scope.get((rule_name, target), ())
                        if (mic is None or mic <= set(r.market.split('+')))
                        and not (strict and r.verification == 'unverified')) for target in order}
                    boundaries = sorted({d for rows in candidates.values() for r in rows
                                         for d in (r.effective_from, r.effective_to) if d is not None})
                    winners = []
                    for day in boundaries:
                        winner = None
                        for target in order:
                            if any(r.active_on(day) for r in candidates[target]):
                                winner = target
                                break
                        winners.append(winner)
                    result[(s.name, rule_name, mic, strict)] = (tuple(boundaries), tuple(winners))
    return result


def price_scope(rule_name, scope_name, mic, date, strict=False):
    scope(scope_name)
    key = (scope_name, rule_name, None if mic is None else frozenset(mic.split('+')), strict)
    index = _data()['price_selectors']
    if key in index:
        boundaries, winners = index[key]
        position = bisect_right(boundaries, date) - 1
        if position >= 0 and winners[position] is not None:
            return winners[position]
    raise RecordLookupGap(f'no record of {rule_name} for {scope_name} on {mic} on {date}')


def substitute(rule_name, scope_name, date):
    s = scope(scope_name).spec
    if 'substitute' in s and rule_name in s['substitute']:
        entry = s['substitute'][rule_name]
        if date < _data()['first_records'][(scope_name, rule_name)]:
            return entry['value']
    raise RegistryGap(f'no substitute for {scope_name}/{rule_name} on {date}')


class AliasMapping(Mapping):
    """Compatibility view; avoids reading data at module import time."""
    def __init__(self, profile): self.profile = profile
    def __getitem__(self, key): return aliases(self.profile)[key]
    def __iter__(self): return iter(aliases(self.profile))
    def __len__(self): return len(aliases(self.profile))


class RuleSet(Set):
    """Lazy compatibility set; its contents exist only in rules.yaml."""
    def __init__(self, *groups): self.groups = groups
    def __contains__(self, key): return key in rules_in_groups(*self.groups)
    def __iter__(self): return iter(rules_in_groups(*self.groups))
    def __len__(self): return len(rules_in_groups(*self.groups))
    def __or__(self, other): return frozenset(self) | other


def statutory_transfer_scope(mic, date, strict=False):
    return price_scope('transfer_fee_each_side', selection('default_scope'), mic, date, strict)


class SecuritiesSet(Set):
    def __init__(self, prefix): self.prefix = prefix
    def __contains__(self, key): return key in securities_exchanges(self.prefix)
    def __iter__(self): return iter(securities_exchanges(self.prefix))
    def __len__(self): return len(securities_exchanges(self.prefix))


class EventKeys(Set):
    def _keys(self):
        return _data()['event_keys']
    def __contains__(self, key): return key in self._keys()
    def __iter__(self): return iter(self._keys())
    def __len__(self): return len(self._keys())


class ClassPrefixes(Mapping):
    def __init__(self, security_class): self.security_class = security_class
    def _rows(self):
        return _data()['classes'][self.security_class]
    def __getitem__(self, key): return self._rows()[key]
    def __iter__(self): return iter(self._rows())
    def __len__(self): return len(self._rows())


class StockFamilies(Set):
    def _families(self):
        return _data()['stock_families']
    def __contains__(self, key): return key in self._families()
    def __iter__(self): return iter(self._families())
    def __len__(self): return len(self._families())


class MemberScopes(Mapping):
    def _members(self):
        return _data()['members']
    def __getitem__(self, key): return self._members()[key]
    def __iter__(self): return iter(self._members())
    def __len__(self): return len(self._members())


def context_valid(key, value):
    info = context_key(key)
    if info.type == 'bool':
        return type(value) is bool
    if info.type == 'int':
        return type(value) is int and (info.minimum is None or value >= info.minimum)
    if info.type == 'enum':
        return isinstance(value, str) and value in info.values
    if info.type == 'str':
        return isinstance(value, str)
    raise RegistryGap(f'unknown context type {info.type!r}')


def tick_map():
    return {s.name: lookup_scope('tick_size', s.name) for s in _data()['scopes'].values()
            if 'expose_tick_family' in s.spec and s.spec['expose_tick_family']}


def selection(name):
    return _data()['selection'][name]


def prefix_for(mic):
    """Historical selection policy, explicitly declared in markets.yaml."""
    if mic is None:
        return selection('unspecified_registry')
    markets = _data()['markets']
    families = {markets[m].registry if m in markets else selection('unknown_registry') for m in mic.split('+')}
    if len(families) == 1:
        return next(iter(families))
    if len(families) > 1:
        return selection('mixed_registry')
    raise RegistryGap('empty market selector')


class EventFields(EventKeys):
    def __radd__(self, other): return other + self._keys()


class AdapterFields:
    def __init__(self, prefix): self.prefix = prefix
    def __iter__(self): return iter(_data()['outputs'][self.prefix])
    def __len__(self): return len(_data()['outputs'][self.prefix])


def rounding_tick_basis(scope_name, mic, date):
    family = lookup_scope('tick_size', scope_name, mic, date)
    spec = scope(family).spec
    if 'substitute' in spec and 'tick_size' in spec['substitute']:
        entry = spec['substitute']['tick_size']
        if date < _data()['first_records'][(family, 'tick_size')]:
            return 'substitute', entry['value']
    return 'record', family


class RegistryPrefixes:
    """Lazy compatibility inventory, always derived from markets.yaml."""
    def __iter__(self): return iter(prefixes())
    def __len__(self): return len(prefixes())
    def __getitem__(self, index): return prefixes()[index]
