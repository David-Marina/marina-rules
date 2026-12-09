"""data release day, not today's date, bounds untracked closed answers."""
from datetime import date, timedelta
from pathlib import Path
import pytest
import marina_rules_core as mr
from marina_rules_core.contract import resolve

SCOPES = ('cffex_t', 'cffex_tf', 'cffex_tl', 'cffex_ts', 'cffex_index_futures')


@pytest.fixture(autouse=True)
def synthetic_release(monkeypatch):
    """The boundary examples survive every real weekly release and record expiry."""
    mr.registry._data()  # Validate real declarations before substituting query records.
    rows = []
    for scope in SCOPES:
        for start, end in (('2019-01-01', '2020-01-01'), ('2020-01-01', '2020-02-01')):
            rows.append(mr.Record(id=scope+start, market='CCFX', scope=scope, rule=rule(scope),
                value=2.5, unit='CNY', effective_from=start, effective_to=end,
                verification='single-source', sources=(), notes='', file='synthetic'))
    monkeypatch.setattr(mr, 'records', lambda: tuple(rows))
    monkeypatch.setattr(mr.markets, 'records_for', lambda rule, scope: tuple(
        r for r in rows if r.rule == rule and r.scope == scope))
    from marina_rules_core import contract
    monkeypatch.setattr(contract, '_by_id', lambda: {r.id:r for r in rows})
    monkeypatch.setattr(mr, 'known_gaps', lambda prefix: [])
    monkeypatch.setattr(mr, '_tracking_entries', lambda: ())
    reader = mr._read_data_meta
    monkeypatch.setattr(mr, '_read_data_meta', lambda root, name:
                        '2020.01.10' if name == 'VERSION' else reader(root, name))
    mr._clear_release_date_cache()
    yield
    mr._clear_release_date_cache()


def release():
    return date(2020, 1, 10)


def rule(scope):
    return 'delivery_fee_rate' if scope == 'cffex_index_futures' else 'delivery_fee_per_lot'


@pytest.mark.parametrize('scope', SCOPES)
def test_closed_ccfx_on_release_after_release_and_historical(scope):
    day = release(); tomorrow = (day + timedelta(days=1)).isoformat()
    r = mr.record_at(rule(scope), day.isoformat(), scope, 'CCFX', require_tracked=True)
    assert r.effective_to is not None and r.active_on(tomorrow)
    at = resolve(r.rule, day.isoformat(), scope, 'CCFX', require_tracked=True)
    assert at['status'] == 'DETERMINED' and not at['warnings']
    after = resolve(r.rule, tomorrow, scope, 'CCFX')
    assert after['status'] == 'DETERMINED' and after['result'] == at['result']
    assert after['warnings'] == ['CARRY_FORWARD_UNTRACKED']
    assert resolve(r.rule, tomorrow, scope, 'CCFX', require_tracked=True)['status'] == 'BEYOND_TRACKING'
    with pytest.raises(mr.BeyondTracking):
        mr.record_at(r.rule, tomorrow, scope, 'CCFX', require_tracked=True)
    historical = [x for x in mr.records() if x.scope == scope and x.rule == r.rule and x.effective_to and x.effective_to <= day.isoformat()]
    assert historical
    for old in historical:
        assert mr.record_at(old.rule, old.effective_from, scope, 'CCFX', require_tracked=True).value == old.value
        ans = resolve(old.rule, old.effective_from, scope, 'CCFX', require_tracked=True)
        assert ans['status'] == 'DETERMINED' and not ans['warnings']
    cov = mr.coverage('CCFX', scope, [r.rule], day.isoformat(), (day + timedelta(days=3)).isoformat(), require_tracked=True)
    assert cov['status'] == 'partial'
    assert cov['beyond_tracking'] == [dict(rule=r.rule, record_ids=[r.id], **{'from': tomorrow, 'to': (day+timedelta(days=3)).isoformat()})]
    clean = mr.coverage('CCFX', scope, [r.rule], day.isoformat(), tomorrow, require_tracked=True)
    assert clean['status'] == 'complete' and clean['beyond_tracking'] == []


def test_later_version_moves_boundary_through_existing_reader(tmp_path, monkeypatch):
    old = release(); later = old + timedelta(days=4)
    (tmp_path/'VERSION').write_text(later.strftime('%Y.%m.%d')+'\n')
    from marina_rules_core import _read_data_meta
    original = _read_data_meta
    # Only the version reader changes; the synthetic records stay fixed.
    monkeypatch.setattr(mr, '_read_data_meta', lambda root, name: (tmp_path/'VERSION').read_text().strip() if name == 'VERSION' else original(root, name))
    mr._clear_release_date_cache()
    for offset in (0, 1, 4):
        result = resolve(rule('cffex_t'), (old+timedelta(days=offset)).isoformat(), 'cffex_t', 'CCFX', require_tracked=True)
        assert result['status'] == 'DETERMINED' and result['warnings'] == []
    result = resolve(rule('cffex_t'), (later+timedelta(days=1)).isoformat(), 'cffex_t', 'CCFX', require_tracked=True)
    assert result['status'] == 'BEYOND_TRACKING'
    cov = mr.coverage('CCFX','cffex_t',[rule('cffex_t')],old.isoformat(),(later+timedelta(days=2)).isoformat(),require_tracked=True)
    assert cov['beyond_tracking'][0]['from'] == (later+timedelta(days=1)).isoformat()


def test_release_boundary_does_not_override_tracked_market(monkeypatch):
    day = release() + timedelta(days=1)
    later = (day+timedelta(days=3)).isoformat()
    monkeypatch.setattr(mr, '_tracking_entries', lambda: ({'markets':('CCFX',),'scopes':None,'tracked_through':later},))
    for d in (day.isoformat(), later):
        assert mr.record_at(rule('cffex_t'),d,'cffex_t','CCFX',require_tracked=True)
        ans=resolve(rule('cffex_t'),d,'cffex_t','CCFX',require_tracked=True)
        assert ans['status']=='DETERMINED' and ans['warnings']==[]
    cov=mr.coverage('CCFX','cffex_t',[rule('cffex_t')],day.isoformat(),later,require_tracked=True)
    assert cov['beyond_tracking']==[]


def test_release_cache_is_keyed_by_data_directory_and_can_be_cleared(monkeypatch):
    reads = []
    def reader(root, name):
        reads.append((root, name))
        return '2020.01.10' if root == 'first' else '2020.01.14'
    monkeypatch.setattr(mr, '_read_data_meta', reader)
    for root, expected in [('first','2020-01-10'), ('second','2020-01-14'), ('first','2020-01-10')]:
        monkeypatch.setattr(mr, 'DATA_DIR', root)
        assert mr._release_date() == mr._release_date() == expected
    assert reads == [('first','VERSION'), ('second','VERSION')]
    mr._clear_release_date_cache()
    mr._release_date()
    assert len(reads) == 3


def test_query_reads_version_at_most_once_and_tracked_resolve_never_reads(monkeypatch):
    reads = []
    monkeypatch.setattr(mr, '_read_data_meta', lambda root, name: reads.append(name) or '2020.01.10')
    resolve(rule('cffex_t'), '2020-01-11', 'cffex_t', 'CCFX', require_tracked=True)
    assert reads == ['VERSION']
    mr._clear_release_date_cache()
    reads.clear()
    mr.coverage('CCFX', 'cffex_t', [rule('cffex_t')], '2019-01-01', '2020-01-20')
    assert reads == ['VERSION']
    mr._clear_release_date_cache()
    reads.clear()
    monkeypatch.setattr(mr, '_tracking_entries', lambda: ({'markets':('CCFX',), 'scopes':None,
                                                        'tracked_through':'2020-01-15'},))
    resolve(rule('cffex_t'), '2020-01-11', 'cffex_t', 'CCFX', require_tracked=True)
    assert reads == []
