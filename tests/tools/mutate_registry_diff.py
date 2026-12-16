"""Registry and query mutations, only in the single isolated checkout, restored after each run."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

D = 'src/marina_rules_core/diff.py'
I = 'src/marina_rules_core/_tracking.py'
L = 'src/marina_rules_core/_lookup.py'
M = 'src/marina_rules_core/markets.py'
C = 'src/marina_rules_core/contract.py'
N = 'tests/test_doc_numbers.py'
# Names, file, exact replacements, targeted tests. Each group covers at least six faults.
MUTATIONS = [
 ('release-only changes omitted',D,[("if old['release_date'] != new['release_date']:","if False:")],'tests/test_diff_release_routes.py'),
 ('release-only unknown dates dropped',D,[("if spans == []:","if not spans:")],'tests/test_diff_release_routes.py'),
 ('boundary tests tied to installed release','tests/test_tracking_release.py',[("'2020.01.10' if name == 'VERSION'", "mr.DATA_VERSION if name == 'VERSION'")],'tests/test_tracking_release.py'),
 ('legacy scope constraints ignored during upgrade',D,[("if scope_upgrade and x is not None and y is not None:","if scope_upgrade:\n                continue\n            if scope_upgrade and x is not None and y is not None:")],'tests/test_diff_release_routes.py'),
 ('unknown tracking keys accepted',D,[("or set(entry) - _TRACKING_KEYS", "or False")],'tests/test_diff_release_routes.py'),
 ('partial tracking files accepted',D,[("if missing:","if False:")],'tests/test_diff_release_routes.py'),
 ('query scope ignores storage routes',D,[("selected.targets.update((mic, target, name) for target in targets)", "selected.targets.add((mic, requested, name))")],'tests/test_diff_release_routes.py'),
 ('release cache bypassed',I,[("return _mr._release_date_for(_mr.DATA_DIR)","return _mr._release_date_for.__wrapped__(_mr.DATA_DIR)")],'tests/test_tracking_release.py'),
 ('tracking omitted',D,[("tracking = _tracking_changes(old, new, scope)","tracking = []")],'tests/test_diff_registry.py'),
 ('tracking leaks into rerun intervals',D,[("+ doc_intervals)","+ doc_intervals + [dict(key=[x['market'], x['scope'], None], **iv) for x in tracking for iv in x['intervals']])")],'tests/test_diff_registry.py'),
 ('tracking end one day early',D,[("'to': _next_day(max(a, b))","'to': max(a, b)")],'tests/test_diff_registry.py'),
 ('tracking start one day early',D,[("'from': _next_day(min(a, b))","'from': min(a, b)")],'tests/test_diff_registry.py'),
 ('tracking joint market loses member',D,[("for market in entry['market'].split('+'):","for market in entry['market'].split('+')[:1]:")],'tests/test_diff_registry.py'),
 ('tracking ignores warning-code change',D,[("states.append('tracked' if start > entry['tracked_through'] else None)","states.append('untracked' if start > entry['tracked_through'] else None)")],'tests/test_diff_registry.py'),
 ('tracking summary count omitted',D,[("tracking_changes=len(tracking)","tracking_changes=0")],'tests/test_diff_registry.py'),
 ('gap annotation becomes all-date rerun',D,[("keys, span, rerun=rerun","keys, None if kind == 'gaps' else span, rerun=True")],'tests/test_diff_registry.py'),
 ('gap diagnostic becomes interval rerun',D,[("rerun=rerun","rerun=True")],'tests/test_diff_registry.py'),
 ('gap market lost',D,[("keys.add((row.get('market'), row.get('scope'), row.get('rule')))","keys.add((None, row.get('scope'), row.get('rule')))")],'tests/test_diff_registry.py'),
 ('gap scope lost',D,[("keys.add((row.get('market'), row.get('scope'), row.get('rule')))","keys.add((row.get('market'), None, row.get('rule')))")],'tests/test_diff_registry.py'),
 ('gap rule lost',D,[("keys.add((row.get('market'), row.get('scope'), row.get('rule')))","keys.add((row.get('market'), row.get('scope'), None))")],'tests/test_diff_registry.py'),
 ('gap range lost',D,[("**(row.get('interval') or {})","**{}")],'tests/test_diff_registry.py'),
 ('gap id lost',D,[("record_id=path+'#'+identity","record_id=path")],'tests/test_diff_registry.py'),
 ('scope constraint ignored',D,[("if x == y:\n                continue","if x == y or kind == 'scope_constraints':\n                continue")],'tests/test_diff_registry.py'),
 ('scope spreads to unrelated scopes',D,[("(m, identity, None) for m in _scope_markets", "(m, None, None) for m in _scope_markets")],'tests/test_diff_registry.py'),
 ('scope market collapsed',D,[("return doc['market'].split('+')","return doc['market'].split('+')[:1]")],'tests/test_diff_registry.py'),
 ('dated scope promoted to all dates',D,[("span = _constraint_span(x, y)","span = None")],'tests/test_diff_registry.py'),
 ('scope filter ignored for registries',D,[("return [key] if self.matches(key) else []","return [key]")],'tests/test_diff_registry.py'),
 ('initial migrated scope generates changes',D,[("if scope_upgrade and x is not None and y is not None:","if False:")],'tests/test_diff_registry.py'),
 ('unchanged entries emitted after comment edit',D,[("if before == after:\n            continue","if False:\n            continue"),("if x == y:\n                continue","if False:\n                continue")],'tests/test_diff_registry.py'),
 ('tracking emits unchanged parsed entries',D,[("if cause == 'tracking_entry' and before == after:\n            continue","if False:\n            continue"),("if spans == []:\n            continue","if False:\n            continue")],'tests/test_diff_registry.py'),
 ('summary digest-only change becomes rerun',D,[("doc_changes, all_dates, doc_intervals, migration = _document_changes(old, new, rule, scope)","doc_changes, all_dates, doc_intervals, migration = _document_changes(old, new, rule, scope)\n    if old['digest'] != new['digest']:\n        all_dates.append(dict(market=None, scope=None, rule=None, file='digest', reason='bytes changed'))")],'tests/test_diff_registry.py'),
 ('registry compares serialized key order',D,[("if x == y:\n                continue","if json.dumps(x) == json.dumps(y):\n                continue")],'tests/test_diff_registry.py'),
 ('dedupe removed',D,[("return changes, _aggregate_all_dates(all_dates), intervals, migration","return changes, all_dates, intervals, migration")],'tests/test_diff_registry.py'),
 ('null-rule subsumption removed',D,[("if key[2] is not None and (key[0], key[1], None) in grouped:","if False:")],'tests/test_diff_registry.py'),
 ('release boundary one day early',I,[("date > _mr._release_date()","date >= _mr._release_date()")],'tests/test_tracking_release.py'),
 ('release boundary one day late',I,[("date > _mr._release_date()","date > (__import__('datetime').date.fromisoformat(_mr._release_date()) + __import__('datetime').timedelta(days=1)).isoformat()")],'tests/test_tracking_release.py'),
 ('release rule overrides tracked markets',I,[("if tt is None:\n        if _mr._untracked_answer", "if True:\n        if _mr._untracked_answer")],'tests/test_tracking_release.py'),
 ('historical closed records flagged',I,[("rec.effective_to is None or date > _mr._release_date()","True")],'tests/test_tracking_release.py'),
 ('coverage closed records not split',L,[("else release_next)","else b)")],'tests/test_tracking_release.py'),
 ('closed warning omitted',M,[("and _untracked_answer(rec, date)", "and rec.effective_to is None")],'tests/test_tracking_release.py'),
 ('history folder silently ignored',N,[("for p in (root/'docs').rglob('*') if p.is_file()", "for p in (root/'docs').glob('*') if p.is_file()")],'tests/test_doc_numbers.py'),
]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--checkout',type=Path,required=True)
    parser.add_argument('--basetemp',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();root=args.checkout.resolve()
    if root==Path(__file__).resolve().parents[2]:raise ValueError('mutate only the isolated checkout')
    env=dict(os.environ,PYTHONPATH='src',PYTHONDONTWRITEBYTECODE='1')
    def run(test):
        return subprocess.run([sys.executable,'-B','-m','pytest','-q','-p','no:cacheprovider',
            '--basetemp',str(args.basetemp.resolve()),test],cwd=root,env=env,capture_output=True,text=True)
    for test in sorted({row[3] for row in MUTATIONS}):
        baseline=run(test)
        if baseline.returncode:raise RuntimeError('baseline failed: '+baseline.stdout+baseline.stderr)
    output=[]
    for name,filename,replacements,test in MUTATIONS:
        path=root/filename;original=path.read_bytes();mutant=original.decode()
        for old,new in replacements:
            if old not in mutant:raise ValueError('anchor missing: '+name+' / '+old)
            mutant=mutant.replace(old,new)
        compile(mutant,filename,'exec')
        try:
            path.write_text(mutant)
            result=run(test)
            failures=[line for line in result.stdout.splitlines() if line.startswith('FAILED ')]
            # Infrastructure/setup errors cannot count as killed.
            status='KILLED' if result.returncode==1 and failures and '\nERROR ' not in result.stdout else 'SURVIVED' if result.returncode==0 else 'INVALID'
            row=dict(name=name,file=filename,status=status,failures=failures,returncode=result.returncode)
            output.append(row);args.output.write_text(json.dumps(output,indent=2)+'\n')
            args.output.with_name('registry-mutation-'+str(len(output))+'.log').write_text(result.stdout+result.stderr)
            print(name,status,flush=True)
        finally:
            path.write_bytes(original)

if __name__=='__main__':main()
