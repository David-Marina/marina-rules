"""Release-independent evidence, registry remedies and P1 checker option grammar."""
import dataclasses
import json
from pathlib import Path

import pytest
from marina_rules_core import DATA_DIR, adapt, check, read, registry
from test_stamp_fingerprint import GOOD
from test_stamp_preservation import csv_bytes

# Enumerate the entire data registry, including aliases outside code_exchange.
ALIASES = [(a['token'],mic) for mic,m in registry.document(Path(DATA_DIR)/registry.FILES['markets'])['markets'].items()
           for a in m['aliases']]


@pytest.mark.parametrize('alias,mic',ALIASES)
@pytest.mark.parametrize('position',['prefix','suffix'])
def test_alias_remedy_uses_own_digits_and_registry_mic(alias,mic,position):
    digits={'XSHG':'600001','XSHE':'000001','BJSE':'430047'}.get(mic,'123456')
    code=alias.lower()+digits if position=='prefix' else digits+'.'+alias.lower()
    out=check.check_rows([dict(GOOD,code=code)])
    if alias==mic and alias in registry.aliases('code_exchange'):
        assert not any(u['reason']=='exchange_alias_requires_adapter' for f in out['findings'] for u in f.get('unread',[]))
    else:
        detail=out['findings'][0]['detail']
        assert detail.startswith('exchange ')
        assert digits+' with market='+mic in detail
        assert digits+'.'+mic in detail
        assert 'marina-rules adapt' in detail
        assert '600001' not in detail or digits=='600001'
        assert 'not in the registry' not in detail


@pytest.mark.parametrize('code',['ZZ000001','000001.ZZ'])
def test_unknown_nickname_does_not_invent_an_exchange(code):
    out=check.check_rows([dict(GOOD,code=code)])
    detail=out['findings'][0]['detail']
    assert 'not in the registry alias table' in detail
    assert '000001 with market=<MIC>' in detail and '000001.<MIC>' in detail
    assert not any(m in detail for m in ('XSHG','XSHE','BJSE'))
    assert out['stamp'] is None


@pytest.mark.parametrize('spelling',['1e1','20.0','2e1','+20','00020','100000'])
def test_top_codes_refuses_non_p1_text_everywhere(spelling,tmp_path,capsys):
    from marina_rules_core import mcp_server
    for entry in (check.check_rows,mcp_server.check_fills):
        with pytest.raises(ValueError):entry([GOOD],top_codes=spelling)
    path=tmp_path/'fills.csv';path.write_bytes(csv_bytes([GOOD]))
    assert check.main([str(path),'--top-codes='+spelling])==2
    assert not capsys.readouterr().out


@pytest.mark.parametrize('key',['band_tolerance_pct','top_codes'])
@pytest.mark.parametrize('value',[True,False])
def test_numeric_options_never_take_bool(key,value):
    from marina_rules_core import mcp_server
    for entry in (check.check_rows,mcp_server.check_fills):
        with pytest.raises(ValueError):entry([GOOD],**{key:value})


@pytest.mark.parametrize('problem',[{}, {'row_error':'source refused'}, {'share_reform_completed':'1.00'},
    {'price':'nan'}, {'day_high':'1e1'}, {'date':'not a date'}])
def test_plain_mapping_export_rereads_the_entire_gate(problem):
    table,_=adapt.adapt_rows([dict(GOOD,**problem)])
    plain=[dict(row) for row in table]
    assert all(type(row) is dict for row in plain)
    out=check.check_rows(plain)
    if problem:
        assert out['stamp'] is None and out['counts']=={'ROW_INVALID':1}
    else:
        assert out['stamp_kind']=='verified'
    assert check.check_rows(table)['stamp_withheld'].startswith('adapted input:')


def test_read_objects_require_explicit_provenance():
    for cls in (read.ReadRow,read.Table):
        field=next(f for f in dataclasses.fields(cls) if f.name=='provenance')
        assert field.default is dataclasses.MISSING and field.default_factory is dataclasses.MISSING
    with pytest.raises(TypeError):read.Table((),())
    with pytest.raises(TypeError):read.ReadRow({}, {}, (), (), '', {})


def test_entire_transition_oracle_takes_live_release_inputs(monkeypatch):
    from test_stamp_transition import CASES, test_complete_transition
    monkeypatch.setattr(check,'VERSION','2099.01.01')
    monkeypatch.setattr(check,'__version__','9.8.7')
    monkeypatch.setattr(check,'dataset_digest',lambda:'f'*64)
    for case in CASES:
        with monkeypatch.context() as patch:
            test_complete_transition(case,patch)


def test_plain_mapping_export_keeps_unknown_text():
    table=read.read_records([dict(GOOD,memo=' a\tline\n')])
    assert dict(table[0])['memo']==' a\tline\n'
    assert check.check_rows([dict(table[0])])==check.check_rows(table)


def test_plain_mapping_export_keeps_unknown_refusal():
    table=read.read_records([dict(GOOD,memo='\ud800')])
    out=check.check_rows([dict(table[0])])
    assert out['stamp'] is None and out['counts']=={'ROW_INVALID':1}


@pytest.mark.parametrize('code',['\t000001.SZ\t','  sz000001  '])
def test_alias_remedy_uses_reader_whitespace_grammar(code):
    detail=check.check_rows([dict(GOOD,code=code)])['findings'][0]['detail']
    assert '000001 with market=XSHE' in detail and '000001.XSHE' in detail
