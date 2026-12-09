"""Reproduce the 213,480-case subset axes from the frozen full fixture.

Run from the repository root with the Python that runs the test suite. Streaming keeps the entire original
outcome of each selected input, without building a ten-million-key map.
This file is for mutation runs only; the default equivalence test uses every
one of the 10,324,272 full-fixture cases.
"""
import json,sys,importlib.util,base64,zlib
from pathlib import Path
root=Path.cwd()
spec=importlib.util.spec_from_file_location('cap',root/'tests/tools/capture_market_equivalence.py');cap=importlib.util.module_from_spec(spec);spec.loader.exec_module(cap)
fx=json.loads((root/'tests/fixtures/market_equivalence_v3.json').read_text()); axes=fx['axes'];pool,runs=cap.unpack(fx)
SC={'stock','main_board','chinext','bse_stock','convertible','hk_stock','us_stock','st_main','bse'}
RU={'stamp_duty_sell','transfer_fee_each_side','min_holding_days','tick_size','session_schedule','commission_min_per_order_cny','price_limit_pct','handling_fee_each_side','limit_price_min_tick'}
BO={'main_board','st_main','chinext','convertible','bse'}
mini=dict(axes,markets={k:v for k,v in axes['markets'].items() if k in SC},days={k:v for k,v in axes['days'].items() if k in RU},boards=[b for b in axes['boards'] if b in BO])
npool=[];index={};nruns=[];n=0;ri=0;left=runs[0][1]
# Iterate the original nested axes; filter by dimensions, not outcome or sampling.
def selected():
 for scope,markets in axes['markets'].items():
  for rule,days in axes['days'].items():
   for market in markets:
    for day in days:
     for _ in range(3):yield scope in SC and rule in RU
 for scope in axes['boards']:
  for market in axes['markets'][scope]:
   for day in axes['price_days']:
    for close in axes['closes']:yield scope in BO
 for market in axes['markets']['stock']:
  for day in axes['fee_days']:
   for amount in axes['amounts']:
    for side in ('buy','sell'):
     for _ in range(2):yield True
for keep in selected():
 if keep:
  item=pool[runs[ri][0]]
  if item not in index:index[item]=len(npool);npool.append(item)
  j=index[item]
  if nruns and nruns[-1][0]==j:nruns[-1][1]+=1
  else:nruns.append([j,1])
  n+=1
 left-=1
 if left==0 and ri+1<len(runs):ri+=1;left=runs[ri][1]
assert n==sum(1 for _ in cap.cases(mini))
payload=base64.b64encode(zlib.compress(json.dumps([npool,nruns],separators=(',',':')).encode(),9)).decode()
(root/'tests/fixtures/market_equivalence_subset.json').write_text(json.dumps(dict(fx,axes=mini,count=n,payload=payload)))
print(n)
