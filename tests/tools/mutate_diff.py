"""Deterministic semantic mutations, applied only to the caller's isolated checkout."""
import argparse,json,os,subprocess,sys
from pathlib import Path

MUTATIONS=[
 ('unit omitted', [('for k in VALUE_FIELDS if o[k] != n[k]', 'for k in VALUE_FIELDS if k != "unit" and o[k] != n[k]'), ('r["value"], r["unit"], r["verification"]','r["value"], None, r["verification"]')]),
 ('closed successor treated as changed', [('if _answer(a, start) == _answer(b, start):','if False:')]),
 ('CLI ignores repo', [('repo=ns.repo','repo=None')]),
 ('Python ignores repo', [('load_version(from_version, repo=repo), load_version(to_version, repo=repo)','load_version(from_version, repo=None), load_version(to_version, repo=None)')]),
 ('empty inputs accepted', [('raise ValueError(f"no rule records found under {ref}")','pass')]),
 ('rename across scopes', [('for k in VALUE_FIELDS + ("verification", "published_at"))','for k in VALUE_FIELDS + ("verification", "published_at") if k not in ("scope", "market"))')]),
 ('inclusive interval end', [('day < r["effective_to"]','day <= r["effective_to"]')]),
 ('published_at omitted', [('r["verification"], r["published_at"]','r["verification"], None'), ('"published_at" in mdiff','False')]),
 ('verification omitted', [('r["unit"], r["verification"],','r["unit"], None,')]),
 ('registry changes ignored', [('if before == after:', 'if True:')]),
 ('tracking files ignored', [('paths.update(os.path.join(root, TRACKING_FILE) for root, _, names in os.walk(data) if TRACKING_FILE in names)','paths.update([])')]),
 ('unknown YAML admitted', [('raise ValueError(f"{rel}: no comparison rule for this file kind")','return "records", {"schema": 1.1, "records": []}')]),
 ('new keys excluded', [('list(old.values()) + list(new.values())','list(old.values())')]),
 ('maximal runs not coalesced', [('if out and tuple(out[-1]["key"]) == key and out[-1]["to"] == start:','if False:')]),
 ('scope filter ignored', [('(scope and scope != key[1])','False')]),
 ('strict policy omitted', [('_answer_at_verification([r for r in rows if r["verification"] != "unverified"], day)','_answer_at_verification(rows, day)')]),
]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--checkout',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();root=args.checkout.resolve()
    if root==Path(__file__).resolve().parents[2]:raise ValueError('use the isolated checkout, never the working copy')
    (root/"tmp").mkdir(exist_ok=True)
    source=root/'src/marina_rules_core/diff.py';original=source.read_text();out=[]
    command=[sys.executable,'-B','-m','pytest','-q','-p','no:cacheprovider','--basetemp','tmp/pytest-final',
             'tests/test_diff_answers.py','tests/test_diff.py',
             '--deselect','tests/test_diff.py::test_real_history_2026_10_24_to_24b_was_corrections_plus_one_regime_change']
    env=dict(os.environ,PYTHONPATH='src',PYTHONDONTWRITEBYTECODE='1')
    try:
        baseline=subprocess.run(command,cwd=root,env=env,capture_output=True,text=True)
        if baseline.returncode:raise RuntimeError('baseline must pass:\n'+baseline.stdout+baseline.stderr)
        for name,replacements in MUTATIONS:
            mutant=original
            for before,after in replacements:
                if before not in mutant:raise ValueError('mutation anchor absent: '+name+' / '+before)
                mutant=mutant.replace(before,after)
            compile(mutant,str(source),'exec')
            source.write_text(mutant)
            result=subprocess.run(command,cwd=root,env=env,capture_output=True,text=True)
            status='KILLED' if result.returncode==1 else 'SURVIVED' if result.returncode==0 else 'INVALID'
            failures=[line for line in result.stdout.splitlines() if line.startswith('FAILED ')]
            row=dict(mutation=name,status=status,returncode=result.returncode,failures=failures)
            out.append(row);args.output.write_text(json.dumps(out,indent=2)+'\n');print(name,status,flush=True)
            if status=='INVALID':raise RuntimeError(result.stdout+result.stderr)
    finally:source.write_text(original)

if __name__=='__main__':main()
