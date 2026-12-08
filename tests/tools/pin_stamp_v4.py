"""One-shot generation; do not regenerate pins merely to make a failing test pass."""
import json
from pathlib import Path
from marina_rules_core import check
ROOT=Path(__file__).resolve().parents[2]
base=json.loads((ROOT/'tests/fixtures/stamp_transition_base.json').read_text())
original=check.dataset_digest
pins=[]
for c in base:
    if 'rows' not in c or 'error' in c or c.get('adapted'): continue
    check.dataset_digest=(lambda c=c:c['digest']) if 'digest' in c else original
    try: out=check.check_rows(c['rows'],**c['options'])
    except ValueError: continue
    pins.append(dict(name=c['name'],rows=c['rows'],options=c['options'],digest=out['dataset_sha256'],core_version=out['code_version'],data_version=out['marina_rules_version'],
                     expected=[out['stamp'],out['stamp_sha256'],out['stamp_kind']]))
(ROOT/'tests/fixtures/stamp_v4.json').write_text(json.dumps(pins,ensure_ascii=False,separators=(',',':'))+'\n')
print(len(pins),'v4 pins')
