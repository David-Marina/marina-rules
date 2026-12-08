"""V4 commits to every admitted cell and every declared option."""
import datetime as dt
import hashlib
import itertools
import json
import random
import re
from dataclasses import FrozenInstanceError
from decimal import Decimal
from pathlib import Path

import pytest
from marina_rules_core import check, read
from stamp_oracle import fingerprint, OPTIONS

GOOD=dict(date='2024-06-03',code='600001',side='buy',price='10',prev_close='10',scope='main_board',
          market='XSHG',board='main_board',st_status='false',listing_day_index='500')


def run(rows=None,**opts):
    return check.check_rows([GOOD] if rows is None else rows,**opts)


@pytest.mark.parametrize('column,value',[
    ('date','2024-06-04'),('code','600002'),('side','sell'),('price','10.5'),('prev_close','10.1'),
    ('market','XSHG+XSHE'),('board',''),('st_status',''),('listing_day_index','501'),
    ('list_date','2000-01-01'),('issue_regime','registration'),('fee','5.00000001'),('turnover','10000'),
    ('day_high','11'),('day_low','9'),('decimals','2'),('memo','opaque'),('contract','IF2406')])
def test_each_cell_is_covered(column,value):
    before=run()
    row=dict(GOOD,**{column:value})
    if column=='day_high': row['day_low']='9'
    if column=='day_low': row['day_high']='11'
    after=run([row])
    assert after['stamp'] and before['stamp']!=after['stamp']


def test_unknown_cells_and_header_names_are_covered():
    a=run([dict(GOOD,memo='a')]); b=run([dict(GOOD,memo='b')]); c=run([dict(GOOD,Memo='a')])
    assert len({a['stamp'],b['stamp'],c['stamp'],run()['stamp']})==4
    assert a['findings']==b['findings']==c['findings']==[]
    assert c['columns_not_interpreted']==['Memo']


def test_unknown_raw_blanks_are_not_discarded():
    assert run([dict(GOOD,memo=' a ')])['stamp']!=run([dict(GOOD,memo='a')])['stamp']


def test_unknown_datetime_does_not_drop_time():
    assert run([dict(GOOD,memo=dt.datetime(2024,6,3,9,30))])['stamp'] != run([
        dict(GOOD,memo=dt.datetime(2024,6,3,9,31))])['stamp']


def test_python_decimal_fingerprint_does_not_round_at_arithmetic_precision():
    a=run([dict(GOOD,fee=Decimal('5.1234567890123456789012345678901'))])
    b=run([dict(GOOD,fee=Decimal('5.1234567890123456789012345678902'))])
    assert a['stamp'] and b['stamp'] and a['stamp'] != b['stamp']


def test_row_order_is_covered():
    other=dict(GOOD,code='600002')
    assert run([GOOD,other])['stamp']!=run([other,GOOD])['stamp']


@pytest.mark.parametrize('option,value',[('strict',True)])
def test_non_relaxing_options_change_hash(option,value):
    assert run(**{option:value})['stamp']!=run()['stamp']


@pytest.mark.parametrize('option,value',[('tick',False),('band_tolerance_pct',0.01),
                                         ('assume_seasoned',True),('assume_not_st',True)])
def test_relaxing_options_withhold(option,value):
    out=run(**{option:value})
    assert out['stamp'] is None and out['stamp_sha256'] is None and out['stamp_withheld'].startswith('RELAXED:')


@pytest.mark.parametrize('name,value',[('__version__','9.9.9'),('VERSION','2099.01.01'),('dataset_digest',lambda:'a'*64)])
def test_version_and_digest_are_covered(monkeypatch,name,value):
    before=run()['stamp']
    monkeypatch.setattr(check,name,value)
    assert run()['stamp']!=before


def test_ascii_outer_blanks_enum_case_and_decimal_scale_are_discarded():
    row={k:' \t'+v+'\t ' for k,v in GOOD.items()}
    row.update(price=' 10.00 ',side=' BUY ',board=' MAIN_BOARD ',st_status=' FALSE ',market=' xshg ')
    assert run([row])['stamp']==run()['stamp']


def test_column_order_is_discarded():
    assert run([dict(reversed(list(GOOD.items())))])['stamp']==run()['stamp']


def test_header_legacy_case_and_padding_are_accepted():
    assert run([{' '+k.title()+' ':v for k,v in GOOD.items()}])['stamp']==run()['stamp']


def test_timestamp_full_form_preserves_time_and_normalizes_spelling():
    a=run([dict(GOOD,date='2024-06-03 09:30')])
    b=run([dict(GOOD,date='2024-06-03T09:30:00.000000+0800')])
    c=run([dict(GOOD,date=dt.datetime(2024,6,3,9,30))])
    assert a['stamp']==b['stamp']==c['stamp']
    assert a['stamp']!=run()['stamp']
    assert a['stamp']!=run([dict(GOOD,date='2024-06-03T09:31')])['stamp']


@pytest.mark.parametrize('name',['fees','prev close','prev-close','PrevClose','prevclose','listing day index','st-status'])
def test_near_miss_columns_are_file_findings_without_suppressing_rows(name):
    row=dict(GOOD,price='20',**{name:'anything'})
    for key in list(GOOD):
        if read.column_signature(key)==read.column_signature(name): del row[key]
    out=run([row])
    assert out['counts']['COLUMN_NAME_AMBIGUOUS']==1
    assert any(f['row']==1 for f in out['findings'])
    assert out['stamp'] is None and out['findings'][0]['row']==0


@pytest.mark.parametrize('names',[('fee','fees'),('prev_close','PrevClose'),('memo','memos')])
def test_duplicate_signature_is_a_file_error(names):
    with pytest.raises(read.InputUnreadable):
        read.read_csv_table((','.join(names)+'\n1,2\n').encode())


def test_escaping_is_injective_over_generated_separator_cells():
    # Unique decoded tables must have unique bytes; also independently invert every encoding.
    rng=random.Random(408)
    cells=['','\\','\t','\n','\r','\\t','\\n','a\\\tb']
    cells+=[''.join(rng.choice('ab\\\t\n\r') for _ in range(rng.randrange(1,30))) for _ in range(500)]
    def decode(cell):
        chars=iter(cell);out=[]
        for c in chars:
            out.append({'t':'\t','n':'\n','r':'\r','\\':'\\'}[next(chars)] if c=='\\' else c)
        return ''.join(out)
    seen={}
    for a,b in zip(cells,cells[::-1]):
        table=read.read_records([{'memo':a,'note':b},{'memo':b,'note':a}])
        encoded=read.canonical_table_bytes(table)
        decoded=tuple(tuple(decode(c) for c in line.split('\t')) for line in encoded.decode().splitlines())
        expected=(('memo','note'),(a,b),(b,a))
        assert decoded==expected
        assert encoded not in seen or seen[encoded]==expected
        seen[encoded]=expected


def test_table_is_immutable_and_reader_is_idempotent():
    table=read.read_records([GOOD])
    assert read.read_records(table) is table
    with pytest.raises(FrozenInstanceError): table.provenance='adapted'
    with pytest.raises(TypeError): table[0].cells['price']=Decimal(100)
    with pytest.raises(read.InputUnreadable,match='header omits'):
        read.read_records([GOOD],header=['date'])


def test_fact_basis_values_are_exhaustive():
    assert check.FACT_BASIS_KINDS=={'supplied':'verified','code':'as_inferred','list_date':'as_inferred',
                                    'declared':'as_declared','assumed':None}
    row=read.read_records([GOOD])[0]
    for fact,kind in check.FACT_BASIS_KINDS.items():
        if fact=='assumed':
            assert run(assume_seasoned=True)['stamp'] is None
        else:
            assert check._row_basis(row,{'board':fact})==kind
    with pytest.raises(KeyError): check._row_basis(row,{'board':'future-unknown-basis'})


def test_hand_example_uses_only_hashlib():
    doc=(Path(__file__).parents[1]/'docs/SCHEMA.md').read_text()
    payload=re.search(r'<!-- stamp-v4-example -->\n```text\n(.*?)```',doc,re.S).group(1)
    expected=re.search(r'<!-- stamp-v4-sha256: ([0-9a-f]{64}) -->',doc).group(1)
    assert hashlib.sha256(payload.encode()).hexdigest()==expected
    # Payload contains literal tabs/newlines, not a Python escape convention.
    assert '\t' in payload and payload.startswith('marina-stamp/4\n')


def test_checker_matches_documented_example():
    doc=(Path(__file__).parents[1]/'docs/SCHEMA.md').read_text()
    expected=re.search(r'<!-- stamp-v4-sha256: ([0-9a-f]{64}) -->',doc).group(1)
    csv_text=doc.split('### Three-row worked example',1)[1].split('```csv\n',1)[1].split('```',1)[0]
    payload=re.search(r'<!-- stamp-v4-example -->\n```text\n(.*?)```',doc,re.S).group(1)
    versions=dict(line.split('=',1) for line in payload.splitlines()[1:4])
    actual=check.stamp_fingerprint(read.read_csv_table(csv_text.encode()),read.read_check_options(),
                                   'verified',core_version=versions['core'],data_version=versions['data'],
                                   digest=versions['digest'])
    assert actual==expected
