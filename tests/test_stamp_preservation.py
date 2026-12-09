"""refusals, provenance, release pins, options and adapter outputs."""
import copy
import csv
import io
import json
import pickle
from decimal import Decimal
from pathlib import Path

import pytest
from marina_rules_core import adapt, check, mcp_server, read, registry
from test_stamp_fingerprint import GOOD


def csv_bytes(rows):
    stream=io.StringIO(newline='')
    writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader();writer.writerows(rows)
    return stream.getvalue().encode()


@pytest.mark.parametrize('problem',[{'turnover':'1','quantity':'1000','price':'10.8'},
                                     {'st':'true','st_status':'false'}, {'row_error':'source refused'}])
def test_row_error_survives_adapter_export_and_write(problem,tmp_path):
    table,_=adapt.adapt_rows([dict(GOOD,**problem)])
    assert table.to_records()[0]['row_error']
    path=tmp_path/'adapted.csv'; path.write_bytes(csv_bytes(table.to_records()))
    for source in (table,table.to_records(),read.read_csv_table(path)):
        out=check.check_rows(source)
        assert out['stamp'] is None and out['counts']=={'ROW_INVALID':1}
        assert table.to_records()[0]['row_error'] in out['findings'][0]['detail']
        assert 'row_error' not in out['columns_not_interpreted']


OPERATIONS=[lambda t:t, lambda t:iter(t), lambda t:reversed(t), lambda t:t[:],lambda t:t[::-1],
            lambda t:[t[0]],lambda t:list(t),lambda t:tuple(t),lambda t:[r for r in t],
            lambda t:(r for r in t),lambda t:copy.copy(t),lambda t:copy.deepcopy(t),
            lambda t:pickle.loads(pickle.dumps(t)),lambda t:[copy.copy(t[0])],
            lambda t:[copy.deepcopy(t[0])],lambda t:[pickle.loads(pickle.dumps(t[0]))]]


@pytest.mark.parametrize('operation',OPERATIONS)
@pytest.mark.parametrize('bad',[False,True])
def test_sequence_operations_preserve_adapted_provenance(operation,bad):
    table,_=adapt.adapt_rows([dict(GOOD,**({'turnover':'1','quantity':'1000'} if bad else {}))])
    out=check.check_rows(operation(table))
    assert out['stamp'] is None and out['stamp_withheld'].startswith('adapted input:')
    assert out['counts']==({'ROW_INVALID':1} if bad else {})


def test_provenance_mixtures_are_errors_and_only_explicit_exports_are_direct():
    adapted,_=adapt.adapt_rows([GOOD]); direct=read.read_records([GOOD])
    for rows in ([adapted[0],direct[0]], [GOOD,adapted[0]], [adapted[0],GOOD]):
        with pytest.raises(ValueError,match='provenance'): check.check_rows(rows)
    with pytest.raises(ValueError,match='provenance'):
        read.Table(adapted.header,adapted.rows,'direct')
    with pytest.raises(ValueError,match='provenance'):
        read.read_records(adapted,provenance='direct')
    assert check.check_rows(adapted.to_records())['stamp_kind']=='verified'
    assert check.check_rows(adapted[:0])['stamp_withheld'].startswith('adapted input:')


def cli_number(value, key):
    # CLI transports text; render admitted numeric objects in the argument grammar.
    if isinstance(value, str):
        return value
    number = Decimal(str(value))
    if number == 0:
        return '0'
    return str(int(number)) if key == 'top_codes' else format(number, 'f')


@pytest.mark.parametrize('spelling',[0,-0.0,0.0,Decimal('-0.000'),Decimal('0E-5'),'0','0.0',' 0 '])
def test_zero_option_spellings_have_one_report_across_entries(spelling,tmp_path,capsys):
    expected=check.check_rows([GOOD])
    assert check.check_rows([GOOD],band_tolerance_pct=spelling)==expected
    assert mcp_server.check_fills([GOOD],band_tolerance_pct=spelling)==expected
    path=tmp_path/'fills.csv';path.write_bytes(csv_bytes([GOOD]))
    assert check.main([str(path),'--band-tolerance-pct='+cli_number(spelling, 'band_tolerance_pct')])==0
    assert json.loads(capsys.readouterr().out)==expected


@pytest.mark.parametrize('key,spelling',[(k,v) for k in ('band_tolerance_pct','top_codes')
    for v in ('nan','inf','1_0','-1','bad','', '\ud800','-0','+0','020','00','0e0','1e-1','.0','0.','0E+8','-0.0','+0.25','2.5e-1')])
def test_option_refusals_match_entries(key,spelling,tmp_path,capsys):
    with pytest.raises(ValueError): check.check_rows([GOOD],**{key:spelling})
    with pytest.raises(ValueError): mcp_server.check_fills([GOOD],**{key:spelling})
    path=tmp_path/'fills.csv';path.write_bytes(csv_bytes([GOOD]))
    assert check.main([str(path),'--'+key.replace('_','-')+'='+spelling])==2
    assert not capsys.readouterr().out


@pytest.mark.parametrize('key,values',[('per_row',[False,True]),('top_codes',[0,1,5,20,99999])])
def test_all_display_options_leave_stamp_unchanged(key,values):
    assert read.CHECK_OPTIONS[key][2]=='display'
    before=check.check_rows([GOOD])
    for value in values:
        out=check.check_rows([GOOD],**{key:value})
        assert out['stamp']==before['stamp'] and out['options'][key]==value


def test_every_checking_option_changes_fingerprint():
    table=read.read_records([GOOD]);defaults=read.read_check_options()
    kw=dict(core_version='1.2.0',data_version='2026.12.07',digest='a'*64)
    before=check.stamp_fingerprint(table,defaults,'verified',**kw)
    changes={'strict':True,'tick':False,'band_tolerance_pct':0.1,'assume_seasoned':True,'assume_not_st':True}
    assert set(changes)=={k for k,v in read.CHECK_OPTIONS.items() if v[2]=='checking'}
    for key,value in changes.items():
        assert check.stamp_fingerprint(table,read.read_check_options(**{key:value}),'verified',**kw)!=before


def test_live_release_inputs_and_historical_pins_are_independent(monkeypatch):
    from test_check_stamp_stability import test_all_existing_stamped_grammar_conforming_fixtures
    from test_stamp_fingerprint import test_checker_matches_documented_example,test_hand_example_uses_only_hashlib
    before=check.check_rows([GOOD])['stamp']
    monkeypatch.setattr(check,'VERSION','2099.01.01')
    monkeypatch.setattr(check,'__version__','9.8.7')
    monkeypatch.setattr(check,'dataset_digest',lambda:'b'*64)
    original=check.stamp_fingerprint
    calls=[]
    def spy(*args,**kwargs):
        calls.append(kwargs)
        return original(*args,**kwargs)
    monkeypatch.setattr(check,'stamp_fingerprint',spy)
    after=check.check_rows([GOOD])['stamp']
    assert after!=before and after.startswith('rules-verified@2099.01.01+core9.8.7:')
    assert calls==[dict(core_version='9.8.7',data_version='2099.01.01',digest='b'*64)]
    test_all_existing_stamped_grammar_conforming_fixtures(monkeypatch)
    test_checker_matches_documented_example()
    test_hand_example_uses_only_hashlib()


@pytest.mark.parametrize('column',['memo','row_error','scope','code','date'])
def test_surrogate_cells_are_refused_in_python_and_mcp(column):
    rows=[dict(GOOD,**{column:'\ud800'})]
    out=check.check_rows(rows)
    assert out['stamp'] is None and out['counts']=={'ROW_INVALID':1}
    assert out['unread_cells']
    assert mcp_server.check_fills(json.loads(json.dumps(rows)))==out


@pytest.mark.parametrize('name',['m\ud800',1,False,('tuple',)])
def test_invalid_header_names_fail_at_file_level(name):
    with pytest.raises(read.InputUnreadable):check.check_rows([dict(GOOD,**{})|{name:'value'}])


@pytest.mark.parametrize('raw',['\0','x'*140000,'中\t\n\\'])
def test_utf8_unknown_text_is_preserved_including_nul_and_long_cells(raw):
    out=check.check_rows([dict(GOOD,memo=raw)])
    assert out['stamp_kind']=='verified'
    table=read.read_records([dict(GOOD,memo=raw)])
    assert table[0].raw_unknown['memo']==raw
    assert read.escape_cell(raw).encode() in read.canonical_table_bytes(table)
    if '\x00' in raw:
        with pytest.raises(read.InputUnreadable, match='CSV contains NUL byte'):
            read.read_csv_table(csv_bytes([dict(GOOD,memo=raw)]))
    else:
        assert check.check_rows(read.read_csv_table(csv_bytes([dict(GOOD,memo=raw)])))==out


@pytest.mark.parametrize('column',['price','scope','row_error'])
@pytest.mark.parametrize('raw',['\0','x'*140000])
def test_invalid_known_text_never_crashes_or_stamps(column,raw):
    out=check.check_rows([dict(GOOD,**{column:raw})])
    expected='RULE_MISSING' if column=='scope' and raw=='\0' else 'ROW_INVALID'
    assert out['stamp'] is None and out['counts']=={expected:1}


@pytest.mark.parametrize('code',['600001.SH','sh600001'])
def test_exchange_alias_refusal_leads_with_cause_and_all_remedies(code):
    detail=check.check_rows([dict(GOOD,code=code)])['findings'][0]['detail']
    assert detail.startswith('exchange aliases')
    for remedy in ('600001 with market=XSHG','600001.XSHG','marina-rules adapt'):assert remedy in detail


@pytest.mark.parametrize('cell',['1.00','0.00','2','-1','tr','on','off','是','否','N/A','nan'])
def test_boolean_conversion_never_guesses(cell):
    for column in registry.context_names():
        if registry.context_key(column).type!='bool':continue
        table,_=adapt.adapt_rows([dict(GOOD,**{column:cell})])
        assert table.to_records()[0][column]==cell
        assert any(u.column==column for u in table[0].unread)
        assert check.check_rows(table)['stamp'] is None


@pytest.mark.parametrize('cell,expected',list(adapt.BOOLEAN_ALIASES.items()))
def test_exact_boolean_aliases_apply_to_every_boolean_column(cell,expected):
    for column in registry.context_names():
        if registry.context_key(column).type!='bool':continue
        table,_=adapt.adapt_rows([dict(GOOD,**{column:cell.upper()})])
        assert table.to_records()[0][column]==expected


ADAPTERS=json.loads((Path(__file__).parent/'fixtures/adapter_base.json').read_text())
@pytest.mark.parametrize('case',ADAPTERS,ids=lambda c:c['name'])
def test_adapt_rows_matches_previous_release_formats(case):
    source=list(csv.DictReader(io.StringIO((Path(__file__).parent/'fixtures'/case['path']).read_text())))
    assert source==case['source']
    expected_rows = copy.deepcopy(case['rows'])
    columns = case['report']['columns_used']
    assert all('board' not in row for row in source)
    for raw, expected_row in zip(source, expected_rows):
        expected_row['board'] = ''
        if 'exchange' not in columns:
            # Every such source in this frozen corpus explicitly affixes its exchange.
            assert any(token in raw[columns['code']] for token in ('.SH', '.XSHG', '.XSHE', 'SHSE.'))
            expected_row['code'] += '.' + expected_row['market']
            expected_row['market'] = ''
        date = raw[columns['date']]
        if len(date) == 19:
            expected_row['date'] = date.replace(' ', 'T') + '.000000+08:00'
        if case['name'] == 'documented/trades.csv-joined':
            # Its ST source names only 000004, never any of these three fills.
            expected_row['st'] = ''
    table,report=adapt.adapt_rows(source,case['format'],**case['kwargs'])
    for old,new in zip(expected_rows,table.to_records()):
        for key in old:
            if key in ('fee','turnover') and old[key] and new[key]:
                assert Decimal(new[key])==Decimal(old[key])
            else:
                assert new[key]==old[key]
        assert all(new[k]=='' for k in set(new)-set(old))
    assert len(table)==len(case['rows'])
    expected=copy.deepcopy(case['report'])
    if case['name'] == 'documented/trades.csv-joined':
        expected['rows_without_st'] = 3
        expected['st'].update(fills_not_st=0, fills_st_unknown=3,
            rule='only a matching source row supplies ST status; an absent security stays unknown',
            hint='If your ST status came from a membership list, it contains positive cases only; absence does not mean not ST. '
                 'Provide daily true/false status rows, or check with --assume-not-st '
                 '(relaxed checking, no stamp).')
    # Market is the exchange reading; join inventories also account for skipped rows.
    expected['columns_used'].pop('market', None)
    if case['format'] == 'vnpy':
        expected['notes'].insert(0, 'Exchange.SSE / Exchange.SZSE / Exchange.BSE enum strings are read case-insensitively')
    if case['format'] == 'rqalpha':
        expected['basis'] = ("from the RQAlpha source, not from a generated file: master, "
            "rqalpha/mod/rqalpha_mod_sys_analyser/mod.py tear_down retains datetime when setting "
            "pd.DatetimeIndex(trades['datetime']); report/report.py to_csv uses index=True and utf-8-sig")
        if 'trading_datetime' in source[0]:
            expected['columns_not_used'].remove('trading_datetime')
            assert report['columns_compared'] == ['trading_datetime']
    for join in ('bars','st','listing'):
        if join in case['kwargs']:
            names=list(dict.fromkeys(k for row in case['kwargs'][join] for k in row))
            expected[join]['rows_skipped']={}
            if join in ('listing', 'bars'):
                expected[join]['codes_unsettled']={}
            expected[join]['columns_not_used']=[k for k in names if k not in expected[join]['columns_used'].values()]
    assert {k:report[k] for k in expected}==expected
    if 'fee' in expected['columns_used']:
        column=expected['columns_used']['fee']
        assert [row['fee'] for row in table.to_records()]==[row[column] for row in source]
    assert check.check_rows(table)['stamp'] is None


def test_huge_decimal_scale_is_refused_before_canonical_expansion():
    out=check.check_rows([dict(GOOD,fee=Decimal('1e-999999999'))])
    assert out['stamp'] is None and out['counts']=={'ROW_INVALID':1}
    assert out['unread_cells']=={'cell_too_long':{'rows':1,'first_rows':[1]}}


def test_nul_and_long_header_names_are_canonical_utf8():
    for name in ('memo\0', 'm'*140000):
        table=read.read_records([dict(GOOD,**{name:'value'})])
        assert check.check_rows(table)['stamp_kind']=='verified'
        assert name.encode() in read.canonical_table_bytes(table)


def test_real_adapt_cli_output_keeps_refusal(tmp_path,capsys):
    source=tmp_path/'source.csv';output=tmp_path/'written.csv'
    source.write_bytes(csv_bytes([dict(GOOD,turnover='1',quantity='1000',price='10.8')]))
    assert adapt.main([str(source),'-o',str(output)])==0
    capsys.readouterr()
    assert check.main([str(output)])==1
    out=json.loads(capsys.readouterr().out)
    assert out['stamp'] is None and out['counts']=={'ROW_INVALID':1}
    assert 'not price × quantity' in out['findings'][0]['detail']


@pytest.mark.parametrize('key,spellings',[
    ('band_tolerance_pct',[0.25,Decimal('0.250'),'0.250',' 0.25 ']),
    ('top_codes',[20,20.0,Decimal('2E1'),'20',' 20 '])])
def test_nonzero_option_spellings_match_all_entries(key,spellings,tmp_path,capsys):
    expected=check.check_rows([GOOD],**{key:spellings[0]})
    path=tmp_path/'fills.csv';path.write_bytes(csv_bytes([GOOD]))
    for spelling in spellings:
        assert check.check_rows([GOOD],**{key:spelling})==expected
        assert mcp_server.check_fills([GOOD],**{key:spelling})==expected
        assert check.main([str(path),'--'+key.replace('_','-')+'='+cli_number(spelling, key)])==0
        assert json.loads(capsys.readouterr().out)==expected
