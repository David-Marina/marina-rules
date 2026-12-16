"""Marked inventory figures plus independent discovery of unmarked number claims."""
import re
import json
from datetime import date,timedelta
import pytest
import marina_rules_core as mr
from marina_rules_core.contract import capabilities,resolve
from doc_numbers import ROOT, value

# Dated audit/release records describe the dataset then, not today's inventory.
# Name each exclusion explicitly: a newly added history file must be reviewed.
HISTORICAL = {
    'docs/audit-2026-10-24.md',
    'docs/sources-audit-2026-10-24.md',
    'docs/history/CHANGELOG-through-2026.11.02.md',
}
SCANNED_DOCS = {'docs/SCHEMA.md', 'docs/ADAPTERS.md', 'docs/ADAPTERS.zh-CN.md', 'docs/automation.md',
                'docs/registry.schema.json', 'docs/decision.schema.json',
                'docs/CHECKER.md', 'docs/CHECKER.zh-CN.md', 'docs/COVERAGE.md', 'docs/ARGUMENTS.zh-CN.md',
                'docs/FEES.zh-CN.md', 'docs/skill/names-and-context.md', 'docs/skill/markets.md',
                'docs/skill/fees.md', 'docs/skill/dates-and-tracking.md', 'docs/skill/checking-fills.md',
                'docs/skill/upgrading.md', 'docs/MIGRATING-DECISIONS-V2.md'}
FILES = [ROOT/n for n in ('README.md', 'README.zh-CN.md', 'SKILL.md')] + [ROOT/n for n in sorted(SCANNED_DOCS)]


def check_doc_inventory(root):
    present = {str(p.relative_to(root)) for p in (root/'docs').rglob('*') if p.is_file()}
    assert present == SCANNED_DOCS | HISTORICAL, 'unclassified or missing docs: ' + str(present ^ (SCANNED_DOCS | HISTORICAL))
    assert not SCANNED_DOCS & HISTORICAL


def test_every_document_is_scanned_or_explicitly_historical():
    check_doc_inventory(ROOT)


@pytest.mark.parametrize('name', ['new.md', 'history/new.md', 'nested/new.md', 'new.txt', 'history/new.json'])
def test_new_documents_cannot_escape_inventory(tmp_path, name):
    for old in SCANNED_DOCS | HISTORICAL:
        path = tmp_path/old; path.parent.mkdir(parents=True, exist_ok=True); path.touch()
    new = tmp_path/'docs'/name; new.parent.mkdir(parents=True, exist_ok=True); new.write_text('12345 records')
    with pytest.raises(AssertionError, match='unclassified'):
        check_doc_inventory(tmp_path)

MARK=re.compile(r'(?P<number>\d[\d,]*(?:\.\d+)?%?|thirty-nine|nine|six|five|four|ten)<!-- docnum:(?P<key>[^ ]+) -->')
WORDS={'ten':10,'four':4,'five':5,'six':6,'nine':9,'thirty-nine':39}

def claims(text):
    stripped=MARK.sub('COUNT',text)
    stripped=re.sub(r'<!--.*?-->','',stripped,flags=re.S)
    # Inventory nouns, both numeric and written-out counts; rates, dates and conditional rules are not inventories.
    patterns=[r'(?i)(?:coverage|覆盖率|目标日覆盖)[^\n]{0,80}?\b\d[\d,.]*%',
              r'(?i)\b(?:records|vectors|products|exchanges|targets)\s*[:=]\s*\d+',
              r'(?i)\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirty-nine)\s+(?:records|vectors|products|exchanges|targets)\b',
              r'\b\d[\d,]*(?:\.\d+)?\s+(?:records|vectors|products|exchanges|targets|input→expected pairs)\b',
              r'\b\d[\d,]*(?:\.\d+)?%\s+of target-days',
              r'\b\d+\s+(?:`verified`|`single-source`|`unverified`)',
              r'product\s*\(\d+\)',r'\d+\s*个(?:目标|完整|品种)',r'\d+\s*条(?:记录|规则|用例)',
              r'\b(?:All|all|these)\s+(?:four|five|six|nine|thirty-nine)\s+(?:records|products)']
    found=[m.group() for pattern in patterns for m in re.finditer(pattern,stripped)]
    # The numeric record column of the market table has no adjacent inventory noun.
    in_records=False
    for line in stripped.splitlines():
        if line.startswith('| Market | Records'):in_records=True;continue
        if in_records and not line.startswith('|'):in_records=False
        if in_records and len(line.split('|'))>3 and re.search(r'\d',line.split('|')[2]):found.append(line.split('|')[2])
    return found

@pytest.mark.parametrize('path',FILES,ids=lambda p:str(p.relative_to(ROOT)))
def test_every_marked_figure_matches_data_and_none_is_unmarked(path):
    text=path.read_text()
    assert not claims(text),(path,claims(text))
    assert text.count('<!-- docnum:')==len(list(MARK.finditer(text))), 'malformed or unattached docnum marker'
    for m in MARK.finditer(text):
        raw=m['number']; expected=value(m['key'])
        if raw.endswith('%'): assert raw==f'{expected:.2f}%'
        elif raw in WORDS: assert WORDS[raw]==expected
        else: assert int(raw.replace(',',''))==expected,(path,m['key'],raw,expected)

@pytest.mark.parametrize('text',['We hold 12345 records','There are 12345 vectors','SHFE: 12345 products',
    '12345 exchanges','Coverage: 12345 targets','99.99% of target-days','12345 条记录','12345 个目标','覆盖率 99.99%','Coverage is 99.99%','eleven exchanges','Records: 12345',
    '| Market | Records |\n| Example | 12345 (1 / 2 / 3) |'])
def test_unknown_inventory_figure_fails_discovery(text):
    assert claims(text)


def strings(value):
    if isinstance(value,str):yield value
    elif isinstance(value,dict):
        for item in value.values():yield from strings(item)
    elif isinstance(value,list):
        for item in value:yield from strings(item)


def test_capabilities_and_server_descriptions_have_no_unchecked_numeric_claims():
    server=json.loads((ROOT/'server.json').read_text())
    assert not claims(server['description'])
    for prefix in ('cn','hk','us'):
        cap=capabilities(prefix)
        for text in strings(cap):assert not claims(text),text
        # JSON's explicit field path is its marker; check both generated and published inventories.
        from collections import Counter
        saved_name={'cn':'capabilities.json','hk':'capabilities-hk.json','us':'capabilities-us.json'}[prefix]
        saved=json.loads((ROOT/saved_name).read_text())
        for text in strings(saved):assert not claims(text),text
        records=[r for r in mr.records() if r.file.startswith(prefix+'/')]
        expected_rules={r.rule for r in records}
        for document in (cap,saved):
            assert set(document['rules'])==expected_rules
            for rule,spec in document['rules'].items():
                expected=dict(Counter(r.verification for r in records if r.rule==rule))
                assert spec['records_by_verification']==expected,(saved_name,rule)


def test_tracking_meaning_is_shared_with_runtime_and_saved_capabilities():
    runtime=capabilities()['tracking']['meaning']
    for name in ('README.md','docs/SCHEMA.md'):
        text=(ROOT/name).read_text()
        assert re.search(r'<!-- tracking-meaning -->\n(.*?)\n<!-- /tracking-meaning -->',text,re.S)[1]==runtime
    for path in ROOT.glob('capabilities*.json'):
        assert json.loads(path.read_text())['tracking']['meaning']==runtime
    assert 'including a closed record' in runtime and 'untracked' in runtime


def test_tracking_example_uses_returned_date():
    text=(ROOT/'docs/skill/dates-and-tracking.md').read_text()
    block=next(b for b in re.findall(r'```python\n(.*?)```',text,re.S) if 'after_tracking =' in b)
    lines=[l for l in block.splitlines() if not l.startswith('mr.rule_at(')]
    namespace={'mr':mr,'resolve':resolve}
    exec('\n'.join(lines),namespace)
    after=namespace['after_tracking']
    assert resolve('session_schedule',after,'shfe_cu','XSGE')['warnings']==['CARRY_FORWARD_BEYOND_TRACKED']
    assert resolve('session_schedule',after,'shfe_cu','XSGE',require_tracked=True)['status']=='BEYOND_TRACKING'
    with pytest.raises(mr.BeyondTracking):mr.rule_at('session_schedule',after,'shfe_cu','XSGE',require_tracked=True)


def test_overnight_sentence_uses_trading_date_and_actual_exclusive_end():
    text=(ROOT/'docs/SCHEMA.md').read_text()
    sentence=re.search(r'<!-- overnight-date-convention -->(.*?)<!-- /overnight-date-convention -->',text,re.S)[1]
    records=[r for r in mr.records() if r.rule=='luld_band_overnight']
    ends={r.effective_to for r in records};assert len(ends)==1 and None not in ends
    end=date.fromisoformat(next(iter(ends)));last=end-timedelta(days=1);start=last-timedelta(days=1)
    assert 'trading date' in sentence and 'calendar date' in sentence
    for s in (end.isoformat(),last.isoformat(),start.isoformat()):assert s in sentence
    assert start.weekday() in (6,0,1,2,3)  # Sunday's evening belongs to Monday's trading date.
    for r in records:
        assert r.active_on(last.isoformat()) and not r.active_on(end.isoformat())
        assert r.value['hours']==['21:00','04:00']
    assert '21:00 ET' in sentence and '04:00 ET' in sentence
