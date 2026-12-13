"""Freeze the unmodified source's knowledge; run from repo with --base ../base.

The Cartesian grid uses shared date vectors and market vectors to avoid repeating
identical strings millions of times. Every boundary date is still a test case.
"""
import argparse
import dataclasses
import hashlib
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys


def capture():
    import marina_rules_core as mr
    from marina_rules_core import equity as eq, contract as ct, adapt, read
    scopes = {p: mr.scopes(p) for p in ('cn', 'hk', 'us')}
    rules = sorted({r.rule for r in mr.records()} | mr._FAMILY_RULES)
    markets = [None] + sorted({r.market for r in mr.records()} | {m for r in mr.records() for m in r.market.split('+')})
    dates = {}
    for rule in rules:
        days = {'1990-01-01', '2030-01-01'}
        for r in mr.records():
            if r.rule != rule:
                continue
            for d in (r.effective_from, r.effective_to):
                if d:
                    day = dt.date.fromisoformat(d)
                    days.update((day + dt.timedelta(days=n)).isoformat() for n in (-1, 0, 1))
        dates[rule] = sorted(days)
    grid = []
    for prefix, reg in scopes.items():
        for scope, spec in reg.items():
            for rule in rules:
                required = ([] if prefix == 'cn' and rule in mr._CN_FEE_RULES else
                            [k for k in spec['requires'] if k in ct._RULE_CONTEXT[rule]] if rule in ct._RULE_CONTEXT else
                            list(spec['requires']))
                for k in spec['rule_asserts'].get(rule, {}).get('requires', ()):
                    if k not in required:
                        required.append(k)
                grid.append([prefix, scope, rule, [mr._lookup_scope_impl(rule, scope, m) for m in markets], required])
    prefixes = [p for ps, _, _ in eq._PREFIXES for p in ps] + ['900', '200', '1', '5']
    codes = []
    for p in prefixes + ['999']:
        for digits in (p, p.ljust(6, '0')):
            codes.append([digits, eq.board_for_code(digits), eq.not_a_stock_code(digits)])
    aliases = {k: v for table in (eq._SUFFIX, eq._EXCHANGE_TOKENS, adapt.EXCHANGES) for k, v in table.items()}
    events = []
    for event in (None, 'resumed_listing', 'relisting'):
        for day in (None, 1, 2):
            for reform in (None, False, True):
                ctx = dict(listing_event=event, event_day_index=day, share_reform_completed=reform)
                events.append([ctx, ct.special_scope_facts(ctx)])
    out = dict(markets=markets, dates=dates, grid=grid, codes=codes, aliases=aliases,
               alias_tables=dict(suffix=eq._SUFFIX, tokens=eq._EXCHANGE_TOKENS, adapter=adapt.EXCHANGES),
               events=events, tick=[[s, [mr._tick_family_impl(s, m) for m in markets]] for reg in scopes.values() for s in reg],
               context_specs={k: [v[0], sorted(v[1], key=str)] for k, v in read._context_specs().items()},
               case_count=sum(len(dates[row[2]]) * len(markets) for row in grid))
    def outcome(fn, *args):
        try:
            result = fn(*args)
            return ['ok', result.id if isinstance(result, mr.Record) else result]
        except Exception as exc:
            return ['error', type(exc).__name__]
    helpers = []
    helper_dates = sorted(set(dates['limit_price_rounding'] + dates['limit_price_min_tick'] + dates['tick_size']))
    for reg in scopes.values():
        for scope in reg:
            for mic in markets:
                for day in helper_dates:
                    helpers.append([scope, mic, day,
                        outcome(mr._rounding_record, scope, day, mic, False, None),
                        outcome(mr._min_tick_value, scope, day, mic, None)])
    out['price_helpers'] = helpers
    transfer_dates = sorted(set(dates['transfer_fee_each_side'] + dates['transfer_fee_par_value']))
    out['transfer_helpers'] = [[mic, day, outcome(mr._transfer_fee_record, day, mic, False)]
                               for mic in markets for day in transfer_dates]
    out['alias_behaviour'] = [[token, eq.board_for_code('600000.' + token), sorted(eq.code_exchanges('600000.' + token)),
                              adapt.split_code('600000.' + token)] for token in aliases]
    # The old checker distinguishes B shares separately, while its non-stock
    # predicate and docstring distinguish 5-prefix funds from 1-prefix funds/bonds.
    from marina_rules_core import check
    allocation_cases = []
    for prefix in prefixes + ['999']:
        digits = prefix.ljust(6, '0')
        board = eq.board_for_code(digits)
        bshare = check.B_SHARE_MARKETS.get(digits[:3])
        if board is not None:
            info = [board[1], 'stock', board[0]]
        elif bshare is not None:
            info = [bshare, 'b_share', 'main_board']
        elif eq.not_a_stock_code(digits):
            info = [None, 'fund' if digits.startswith('5') else 'fund_or_bond', None]
        else:
            info = None
        allocation_cases.append([digits, info])
    out['allocation_classes'] = allocation_cases
    out['explicit_tick_map'] = mr._TICK_SCOPE
    def digest(value):
        return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    out['record_values_sha256'] = digest([{k: v for k, v in dataclasses.asdict(r).items() if k not in ('record_ids', 'notes')}
                                          for r in mr.records()])
    out['legacy_scopes_sha256'] = digest(scopes)
    print(json.dumps(out, ensure_ascii=False, separators=(',', ':')))


def capture_live_selection(data):
    """Small added-record and refusal snapshot; never regenerates the frozen grid."""
    import marina_rules_core as mr
    from marina_rules_core import check, read, equity, contract
    mr.DATA_DIR = str(data)
    for fn in (mr.records, mr.scopes, mr.known_gaps, mr.dataset_digest, mr._tracking_entries):
        fn.cache_clear()
    out = {'added_records_limit_price': mr.limit_price(0.04, 'star', '2025-06-03', 'XSHG')}
    calls = {
        'rule_at': lambda: mr.rule_at('tick_size','2023-04-10','foo','XSHG'),
        'record_at': lambda: mr.record_at('tick_size','2023-04-10','foo','XSHG'),
        'min_tick_band': lambda: mr.min_tick_band('foo','2023-04-10','XSHG'),
        'limit_price': lambda: mr.limit_price(1,'foo','2023-04-10','XSHG'),
        'tick_size': lambda: mr.tick_size('foo','2023-04-10','XSHG'),
        'tick_family': lambda: mr.tick_family('foo','XSHG'),
        'lookup_scope': lambda: mr.lookup_scope('tick_size','foo','XSHG'),
        'rules_for': lambda: mr.rules_for('foo','XSHG'),
        'markets_recorded': lambda: mr.markets_recorded('foo'),
        'gaps_for': lambda: mr.gaps_for('XSHG','foo','tick_size','2023-01-01','2024-01-01'),
        'coverage': lambda: mr.coverage('XSHG','foo',['tick_size'],'2023-01-01','2024-01-01')['status'],
        'tracked_through': lambda: mr.tracked_through('XSHG','foo'),
        'tracking_state': lambda: mr.tracking_state('XSHG','foo','2023-04-10'),
        'parse_contract': lambda: mr.parse_contract('au2606','2026-01-01','foo'),
        'contract_matches': lambda: mr.contract_matches({'any':[{'code':{'in':['au2606']}}]},'au2606','2026-01-01','foo'),
        'resolve': lambda: contract.resolve('tick_size','2023-04-10','foo','XSHG')['status'],
    }
    out['unknown_scope'] = {}
    for name, call in calls.items():
        try: out['unknown_scope'][name] = ['ok', call()]
        except Exception as exc: out['unknown_scope'][name] = ['error', type(exc).__name__]
    fixtures = Path(__file__).resolve().parents[1] / 'fixtures'
    row = read.read_csv_table(fixtures / 'repro/f1_bshare_derived.csv')[0]
    out['bshare_named_findings'] = [f['check'] for f in check.check_rows([dict(row, scope='main_board')])['findings']]
    out['named_group_neighbors'] = {}
    for name in ('f1_fund_derived.csv', 'f1_bshare_derived.csv'):
        row = read.read_csv_table(fixtures / 'repro' / name)[0]
        for price, scope, market in [('10','etf','XSHG'), ('20','etf','XSHG'),
                                     ('10','b_share','XSHE'), ('10','etf','')]:
            neighbor = dict(row, scope=scope, price=price, market=market, prev_close='10')
            for key in ('board','st','list_date'): neighbor.pop(key, None)
            result = check.check_rows([dict(row, scope='main_board'), neighbor])
            out['named_group_neighbors']['|'.join((name,price,scope,market))] = [
                f for f in result['findings'] if f['row'] != 1]
    out['legacy_context'] = [equity.parse_context_value('st', 'true'), equity.context_kind('foo')]
    print(json.dumps(out, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', type=Path)
    parser.add_argument('--worker', action='store_true')
    parser.add_argument('--live-selection', action='store_true')
    parser.add_argument('--live-selection-worker', type=Path)
    parser.add_argument('--scratch', type=Path)
    args = parser.parse_args()
    if args.live_selection_worker:
        capture_live_selection(args.live_selection_worker)
    elif args.live_selection:
        import shutil
        base = args.base.resolve()
        data = args.scratch.resolve()
        shutil.copytree(base / 'data', data, dirs_exist_ok=True)
        fixture_dir = Path(__file__).resolve().parents[1] / 'fixtures'
        shutil.copyfile(fixture_dir / 'registry_added_records.yaml', data / 'cn/live_selection_test.yaml')
        result = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), '--live-selection-worker', str(data)],
            cwd=base, env=dict(os.environ, PYTHONPATH=str(base / 'src'), PYTHONDONTWRITEBYTECODE='1'),
            check=True, capture_output=True, text=True)
        (fixture_dir / 'registry_live_selection_base.json').write_text(result.stdout)
        print(result.stdout)
    elif args.worker:
        capture()
    else:
        base = args.base.resolve()
        env = dict(os.environ, PYTHONPATH=str(base / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-B', str(Path(__file__).resolve()), '--worker'],
                                cwd=base, env=env, check=True, capture_output=True, text=True)
        target = Path(__file__).resolve().parents[1] / 'fixtures/registry_equivalence.json'
        target.write_text(result.stdout)
        print(json.loads(result.stdout)['case_count'], 'lookup cases captured')
