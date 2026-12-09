"""Offline arithmetic investigation. Run from repo; JSON output is an audit artifact, not a fixture."""
import argparse
from datetime import date,timedelta
from decimal import Decimal,localcontext
from fractions import Fraction
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import marina_rules_core as mr
from decimal_float_baseline import old_limit_price_one
from test_limit_decimal import rounded_fraction


def rational_pair(close,value,tick,places,mode,minimum):
    if minimum == 'unknown':
        raw,off=rational_pair(close,value,tick,places,mode,False)
        _,on=rational_pair(close,value,tick,places,mode,True)
        return raw,off if off==on else {'error':'MISSING_EXCHANGE'}
    p=Fraction(close);t=Fraction(tick)
    up=Fraction(str(value['up'] if isinstance(value,dict) else value))
    down=Fraction(str(value['down'] if isinstance(value,dict) else value))
    raw=(p*(1+up),p*(1-down))
    hi=rounded_fraction(raw[0],places,mode);lo=rounded_fraction(raw[1],places,mode,False)
    if isinstance(minimum,dict):
        if 'prev_close_lt' in minimum:applies=p<Fraction(str(minimum['prev_close_lt']))
        elif 'prev_close_lte' in minimum:applies=p<=Fraction(str(minimum['prev_close_lte']))
        else:raise AssertionError(minimum)
        if applies:
            band=Fraction(str(minimum['band']))
            hi=rounded_fraction(p+band,places,'half_up_2dp');lo=rounded_fraction(p-band,places,'half_up_2dp')
    elif minimum is True:
        if hi-p<t:hi=rounded_fraction(p+t,places,'half_up_2dp')
        if p-lo<t:lo=rounded_fraction(p-t,places,'half_up_2dp')
    elif minimum is False:pass
    else:raise AssertionError(minimum)
    return raw,(float(hi),float(lo))


def points(tick,value,minimum,cap):
    maximum=Decimal(mr.read.ARGUMENT_RANGES['prev_close'][1])
    count=int(maximum/tick)
    # Consecutive ticks from both ends, plus uniformly spaced ticks through the admitted range.
    indices=set(range(1,min(count,cap//4)+1))|set(range(max(1,count-cap//4+1),count+1))
    indices.update(1+(count-1)*i//(cap//2-1) for i in range(cap//2))
    values={tick*n for n in indices}
    with localcontext() as ctx:
        ctx.prec=60
        factors=[Decimal(1)+Decimal(str(value['up'] if isinstance(value,dict) else value)),
                 Decimal(1)-Decimal(str(value['down'] if isinstance(value,dict) else value))]
        # Every half-tick boundary constructible from this capped grid, and each immediate 8dp neighbour.
        for n in indices:
            target=(Decimal(n)+Decimal('.5'))*tick
            for factor in factors:
                if factor==0:continue
                close=target/factor
                rounded=close.quantize(Decimal('.00000001'))
                values.update(rounded+d for d in (Decimal('-.00000001'),Decimal(0),Decimal('.00000001')))
                # An exactly representable half-boundary is included even off the tick.
                f=Fraction(target)/Fraction(factor)
                denominator=f.denominator
                for prime in (2,5):
                    while denominator%prime==0:denominator//=prime
                if denominator==1:values.add(close)
        if isinstance(minimum,dict):
            threshold=Decimal(str(minimum['prev_close_lt'] if 'prev_close_lt' in minimum else minimum['prev_close_lte']))
            values.update(threshold+d for d in (Decimal('-1e-13'),Decimal(0),Decimal('1e-13')))
    return sorted(p for p in values if 0<p<=maximum)


def outcome(call):
    try:return call()
    except KeyError as exc:
        if getattr(exc,'reason_code',None)!='MISSING_EXCHANGE':raise
        return {'error':'MISSING_EXCHANGE'}


def run(cap):
    differences=[];refused=[];unlimited=[];visited=[];n=0
    component_rules={'tick_size','limit_price_rounding','limit_price_min_tick'}
    for r in mr.records():
        if r.rule!='price_limit_pct':continue
        if r.value=='unlimited':unlimited.append(r.id);continue
        for market in r.market.split('+'):
            days={r.effective_from}
            days.update(c.effective_from for c in mr.records() if c.rule in component_rules and market in c.market.split('+') and r.active_on(c.effective_from))
            seen=set()
            for day in sorted(days):
                try:
                    tick=Decimal(str(mr._rounding_tick(r.scope,day,market,False,None)))
                    places=max(0,-tick.normalize().as_tuple().exponent)
                    rounding=mr._rounding_record(r.scope,day,market,False,None)
                    try:minimum=mr._min_tick_value(r.scope,day,market,None)
                    except KeyError as exc:
                        if getattr(exc,'reason_code',None)!='MISSING_EXCHANGE':raise
                        minimum='unknown'  # Query can still answer if floor-on and floor-off agree.
                    key=json.dumps([str(tick),rounding.value,minimum],sort_keys=True)
                    if key in seen:continue
                    seen.add(key)
                except (KeyError,ValueError) as e:
                    refused.append(dict(record=r.id,market=market,date=day,reason=str(e)));continue
                visited.append(dict(record=r.id,market=market,date=day,rounding=rounding.id,tick=str(tick),minimum=minimum))
                for close in points(tick,r.value,minimum,cap):
                    n+=1
                    old=outcome(lambda: old_limit_price_one(float(close),r.scope,day,market))
                    new=outcome(lambda: mr._limit_price_one(close,r.scope,day,market))
                    raw,correct=rational_pair(close,r.value,tick,places,rounding.value,minimum)
                    assert new==correct,(r.id,close,new,correct)
                    if old!=new:
                        differences.append(dict(record=r.id,market=market,date=day,prev_close=str(close),
                            exact_unrounded=[str(v) for v in raw],old=old,new=new,correct=correct,
                            rule=rounding.id,mode=rounding.value,minimum=minimum,
                            ruling='Decimal result agrees with exact rational rounding and the recorded minimum-band rule'))
    return dict(cap_tick_points_per_regime=cap,price_bounds='(0, ARGUMENT_RANGES[prev_close].max]; exchange-specific maxima are not recorded',
                half_boundaries='all exact finite-decimal half-ticks constructed from capped tick indices, plus neighbours at 8dp and minimum-band threshold ±1e-13',
                inputs=n,regimes=visited,unlimited=unlimited,refused=refused,differences=differences)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);parser.add_argument('--cap',type=int,default=512)
    args=parser.parse_args();report=run(args.cap)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:len(v) if isinstance(v,list) else v for k,v in report.items() if k!='half_boundaries'}))
