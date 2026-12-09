"""Exact rational oracle and byte-for-byte compatibility, with no baseline checkout dependency."""
from decimal import Decimal,localcontext
from fractions import Fraction
from pathlib import Path
import json
import pytest
import marina_rules_core as mr
from marina_rules_core import check,read,adapt
from marina_rules_core.contract import resolve
from decimal_float_baseline import old_limit_price_one

ROOT=Path(__file__).resolve().parents[1]


def rounded_fraction(x,places,mode,upper=True):
    scale=Fraction(10)**places
    y=x*scale
    floor=y.numerator//y.denominator
    if mode=='toward_prev_close':n=floor if upper else -((-y.numerator)//y.denominator)
    elif mode=='half_up_2dp':
        n=(2*abs(y.numerator)+y.denominator)//(2*y.denominator)
        if y<0:n=-n
    else:raise AssertionError(mode)
    return Fraction(n)/scale


@pytest.mark.parametrize('mode',['half_up_2dp','toward_prev_close'])
@pytest.mark.parametrize('price',['0.01','0.04','0.05','0.15','123.45','9999999.95','10000000'])
@pytest.mark.parametrize('up,down',[('0.1','0.1'),('0.3','0.3'),('0.44','0.36')])
def test_round_endpoints_against_fraction(price,up,down,mode):
    result=mr._round_limits(Decimal(price),Decimal(up),Decimal(down),2,mode)
    expected=(rounded_fraction(Fraction(price)*(1+Fraction(up)),2,mode),
              rounded_fraction(Fraction(price)*(1-Fraction(down)),2,mode,False))
    assert tuple(map(Fraction,result))==expected
    assert all(type(x) is Decimal for x in result)


def test_unknown_rounding_is_not_half_up():
    with pytest.raises(ValueError,match='rounding'):mr._round_limits(10,.1,.1,2,'new-rule')


def test_public_return_types_and_exact_floor_thresholds():
    assert all(type(p) is float for p in mr.limit_price(Decimal('10'),'main_board','2024-01-03','XSHG'))
    assert mr.limit_price(10,'ipo_first5_main','2024-01-30','XSHG') is None
    # Conditional '<' threshold is exact, not an epsilon-wide exclusion zone.
    p=Decimal('0.05')-Decimal('0.0000000000001')
    assert mr.limit_price(p,'delisting','2019-01-03','XSHG')==(0.06,0.04)


def vector_answer(v):
    q=v['query']
    if 'prev_close' in q:
        try:return mr.limit_price(q['prev_close'],q['scope'],q['trade_date'],q.get('market'),as_of=q.get('as_of'))
        except Exception as e:return type(e).__name__,str(e)
    try:return resolve(q['rule'],q['trade_date'],q['scope'],q.get('market'),q.get('context'),
                   q.get('min_verification','single-source'),as_of=q.get('as_of'),require_tracked=q.get('require_tracked',False))
    except Exception as e:return type(e).__name__,str(e)


def encoded(x):return json.dumps(x,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()


def test_every_conformance_answer_has_identical_json_bytes(monkeypatch):
    vectors=[v for p in sorted((ROOT/'conformance/vectors').glob('*.json')) for v in json.loads(p.read_text())]
    before=[]
    with monkeypatch.context() as patch:
        patch.setattr(mr,'_limit_price_one',old_limit_price_one)
        before=[encoded(vector_answer(v)) for v in vectors]
    for v,old in zip(vectors,before):assert encoded(vector_answer(v))==old,v['id']


def transition_report(case):
    if 'boolean_case' in case:table,_=adapt.adapt_rows(case['rows'])
    elif case.get('adapted'):table=read.read_records(case['corrected_rows'],provenance='adapted')
    elif 'csv' in case:table=read.read_csv_table(case['csv'].encode())
    else:table=read.read_records(case['rows'])
    return check.check_table(table,read.read_check_options(**case['options']))


def test_transition_corpus_has_identical_json_bytes(monkeypatch):
    cases=json.loads((ROOT/'tests/fixtures/stamp_transition_base.json').read_text())
    for case in cases:
        def answer():
            try:return transition_report(case)
            except ValueError as e:return dict(error=str(e))
        with monkeypatch.context() as patch:
            if 'digest' in case:patch.setattr(check,'dataset_digest',lambda:case['digest'])
            new=encoded(answer())
            patch.setattr(mr,'_limit_price_one',old_limit_price_one)
            old=encoded(answer())
        assert new==old,case['name']


def test_caller_decimal_context_does_not_change_prices():
    from decimal import Inexact,ROUND_DOWN
    with localcontext() as ctx:
        ctx.prec=2;ctx.rounding=ROUND_DOWN;ctx.traps[Inexact]=True
        assert mr.limit_price(Decimal('123.45'),'main_board','2024-01-03','XSHG')==(135.8,111.11)


@pytest.mark.parametrize('raw',["9999999.12345678", Decimal("0.0499999999999999999999999999")])
def test_price_crosses_reader_boundary_once_as_exact_decimal(monkeypatch,raw):
    captured=[]
    def calculate(price,*args,**kwargs):
        captured.append(price)
        return (1.0,1.0)
    monkeypatch.setattr(mr,'_limit_price_one',calculate)
    assert mr.limit_price(raw,'main_board','2024-01-03','XSHG')==(1.0,1.0)
    assert captured==[Decimal(raw)] and type(captured[0]) is Decimal
