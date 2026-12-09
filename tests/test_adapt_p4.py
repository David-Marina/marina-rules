"""Adapter context preservation, exact values, provenance and traceable transformations."""
import hashlib
import json
from pathlib import Path

import pytest
from marina_rules_core import adapt, check, read, registry
from test_stamp_fingerprint import GOOD


def test_empty_adapter_preserves_provenance():
    table, report = adapt.adapt_rows([])
    result = check.check_rows(table)
    assert table.provenance == 'adapted' and len(table) == 0
    assert result['stamp'] is None and result['stamp_withheld'].startswith('adapted input:')
    assert report['rows'] == 0 and report['conversions'] == {}


@pytest.mark.parametrize('index,conflict',[('3',False),('10',True)])
def test_external_item_three_both_paths(index,conflict,tmp_path,capsys):
    csv=('date,code,side,price,prev_close,scope,market,quantity,listing_day_index,issue_regime\n'
         f'2024-06-03,603001,buy,15,10,ipo_first5_main,XSHG,100,{index},registration\n')
    src=tmp_path/'source.csv';src.write_text(csv)
    assert check.main([str(src),'--format','generic'])==int(conflict)
    report=json.loads(capsys.readouterr().out)
    assert report['stamp'] is None and report['stamp_withheld'].startswith('adapted input:')
    assert ('SCOPE_CONTEXT_CONFLICT' in report['counts'])==conflict
    dst=tmp_path/'standard.csv';trace=tmp_path/'trace.json'
    assert adapt.main([str(src),'-o',str(dst),'--report',str(trace)])==0
    assert check.main([str(dst)])==int(conflict)
    written=json.loads(capsys.readouterr().out)
    assert written['stamp_kind']==(None if conflict else 'as_inferred')
    assert set(read.standard_columns())<=set(read.read_csv_table(dst).header)
    assert json.loads(trace.read_text())['source_sha256']=={str(src):hashlib.sha256(src.read_bytes()).hexdigest()}


@pytest.mark.parametrize('field',['fee','turnover'])
def test_negative_cells_remain_signed_and_are_refused(field):
    table,report=adapt.adapt_rows([dict(dict(GOOD,fee='5',turnover='10000'),**{field:'-5'})])
    assert table.to_records()[0][field]=='-5'
    out=check.check_rows(table)
    assert out['stamp'] is None and out['counts']['ROW_INVALID']==1
    assert any(x['column']==field for x in out['findings'][0]['unread'])


def test_no_four_decimal_truncation_or_sum_rounding():
    table,_=adapt.adapt_rows([dict(GOOD,fee='5.12345678',turnover='10000.12345678')])
    assert table.to_records()[0]['fee']=='5.12345678'
    assert table.to_records()[0]['turnover']=='10000.12345678'
    table,report=adapt.adapt_rows([dict(GOOD,commission='5',tax='0.12345678')])
    assert table.to_records()[0]['fee']=='5.12345678' and report['conversions']['fee_sum']==1


def test_context_keys_are_carried_from_registry():
    values={}
    for key in registry.context_names():
        info=registry.context_key(key)
        values[key]={'bool':'false','int':'10','str':'IF2406','enum':next(iter(info.values),'')}[info.type]
    values['board']='main_board'
    table,report=adapt.adapt_rows([dict(GOOD,**values)])
    assert set(values)<=set(table.header)
    assert all(table.to_records()[0][key] for key in values)
    assert not set(values)&set(report['columns_not_used'])
    with pytest.raises(ValueError,match='more than once'):
        adapt.adapt_rows([dict(GOOD,**{'Listing Day Index':'3'})])
    source=dict(GOOD)
    source['Listing Day Index']=source.pop('listing_day_index')
    mapped,_=adapt.adapt_rows([source],mapping={'listing_day_index':'Listing Day Index'})
    assert mapped.to_records()[0]['listing_day_index']=='500'


def test_all_declared_conversion_kinds_count_actual_source_changes():
    row=dict(GOOD,date='20240603',code='600001.SH',side='买入',st_status='yes',price='　10　',
             market='SSE',list_date='20000101')
    table,report=adapt.adapt_rows([row])
    counts=report['conversions']
    assert counts['whitespace_trim']==1
    assert counts['date_respell']==2 and counts['side_alias']==1 and counts['code_split']==1
    assert counts['exchange_alias']==1
    # st_status also supplies the legacy st alias; both output fields were converted.
    assert counts['boolean_alias']==2
    assert table.provenance=='adapted'


def test_join_conversions_and_source_hashes(tmp_path):
    fills=tmp_path/'fills.csv';fills.write_text('date,code,side,price\n2024-06-03,600001,buy,10\n')
    listing=tmp_path/'listing.csv';listing.write_text('code,list_date\n600001.SH,20000101\n')
    table,report=adapt.adapt_files(str(fills),{'map':{},'listing':str(listing)})
    assert report['source_sha256']=={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (fills,listing)}
    assert report['conversions']['date_respell']==1 and report['conversions']['join_value']==1
    assert check.check_rows(table)['adapter']==report


def test_empty_trailing_headers_match_direct(tmp_path):
    path=tmp_path/'input.csv';path.write_text('date,code,side,price,prev_close,scope,market,,,\n2024-06-03,600001,buy,10,10,main_board,XSHG,,,\n')
    direct=check.check_rows(read.read_csv_table(path))
    table,_=adapt.adapt_files(str(path),{'map':{}})
    assert check.check_rows(table)['findings']==direct['findings']==[]


def test_aliases_only_adapters():
    table,_=adapt.adapt_rows([dict(GOOD,code='600001.SH',market='SSE')])
    assert table[0]['market']=='XSHG' and table[0]['code']=='600001'
    assert check.check_rows([dict(GOOD,code='600001.SH')])['stamp'] is None
    assert check.check_rows([dict(GOOD,market='SSE')])['stamp'] is None
