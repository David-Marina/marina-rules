"""Python, CLI (both dispatches), MCP: same ordered report JSON for >40 inputs."""
import csv
import io
import json
from itertools import product

import pytest
from marina_rules_core import check, cli, mcp_server, read
from test_stamp_fingerprint import GOOD

CASES=[]
for context,opts in product(({}, {'board':''}, {'st_status':''}, {'scope':''}, {'market':''},
                             {'market':'XSHG+XSHE'}, {'price':'nan'}, {'price':'12'}, {'fees':'5'},
                             {'memo':'hello\t\\world\n中文'}, {'list_date':'2000-01-01','listing_day_index':''}),
                            ({}, {'strict':True}, {'per_row':True}, {'tick':False})):
    CASES.append(([dict(GOOD,**context)],opts))
CASES += [([],{}),([dict(GOOD,decimals='3')],{}),([GOOD],{'top_codes':1}),
          ([GOOD],{'assume_not_st':True}),([GOOD],{'assume_seasoned':True}),([GOOD],{'band_tolerance_pct':0.5})]


def args(options):
    out=[]
    for key,value in options.items():
        if key=='tick': out+=['--no-tick'] if not value else []
        elif key=='per_row': out+=['--rows'] if value else []
        elif type(value) is bool: out+=['--'+key.replace('_','-')] if value else []
        else: out+=['--'+key.replace('_','-'),str(value)]
    return out


@pytest.mark.parametrize('rows,options',CASES)
def test_entry_report_bytes(rows,options,tmp_path,capsys):
    python=check.check_rows(rows,**options)
    expected=json.dumps(python,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
    assert json.dumps(mcp_server.check_fills(rows,**options),ensure_ascii=False,indent=2,allow_nan=False)+'\n'==expected
    f=tmp_path/'fills.csv'
    if rows:
        stream=io.StringIO(newline=''); writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader();writer.writerows(rows);f.write_text(stream.getvalue())
    else: f.write_text('')
    for entry,prefix in ((check.main,[]),(cli.main,['check'])):
        assert entry(prefix+[str(f)]+args(options))==(0 if python['clean'] else 1)
        assert capsys.readouterr().out==expected


def test_parity_inventory():
    assert len(CASES)>=40


@pytest.mark.parametrize('reason',['adapted input:', 'internal invariant'])
def test_reader_provenance_and_incomplete_check_parity(reason,monkeypatch,capsys):
    # These states are not expressible by a standard JSON/CSV log: provenance belongs
    # to its reader; a clean row missing its result is an internal invariant violation.
    # Inject at that boundary, then exercise every real entry point and its options.
    table=read.read_records([GOOD],provenance='adapted' if reason=='adapted input:' else 'direct')
    if reason=='internal invariant':
        monkeypatch.setattr(check,'_check_one',lambda *args,**kwargs:{})
    monkeypatch.setattr(read,'read_records',lambda rows:table)
    monkeypatch.setattr(check,'read_records',lambda rows:table)
    monkeypatch.setattr(check,'read_csv_table',lambda path:table)
    if reason=='internal invariant':
        for call in (lambda: check.check_rows([GOOD]), lambda: mcp_server.check_fills([GOOD]),
                     lambda: check.main(['reader-supplied.csv']),
                     lambda: cli.main(['check', 'reader-supplied.csv'])):
            with pytest.raises(AssertionError, match='clean row lacks a checked basis'):
                call()
        assert not capsys.readouterr().out
        return
    python=check.check_rows([GOOD])
    assert python['stamp'] is None and python['stamp_withheld'].startswith(reason)
    expected=json.dumps(python,ensure_ascii=False,indent=2,allow_nan=False)+'\n'
    assert json.dumps(mcp_server.check_fills([GOOD]),ensure_ascii=False,indent=2,allow_nan=False)+'\n'==expected
    for entry,prefix in ((check.main,[]),(cli.main,['check'])):
        assert entry(prefix+['reader-supplied.csv'])==0
        assert capsys.readouterr().out==expected
