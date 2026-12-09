from datetime import date,datetime,timedelta
import pytest
from krx_publication import KST
import nova_atr_connection_preflight as p
import nova_atr_forward_runner as r

def test_scope_missing_and_invalid():
    now=datetime(2026,11,30,8,30,tzinfo=KST)
    sessions=[date(2026,11,d) for d in (25,26,27,30)]
    meta=lambda day:dict(day=day,source='KRX_OFFICIAL',complete=True,market_counts={'KOSPI':1,'KOSDAQ':1})
    row=lambda day:(day,'a'*64,2,meta(day),now-timedelta(minutes=1))
    q=p.archive_scope(now,sessions,[row('20261126')])
    assert q['missing_days']==['20261127'] and not q['source_metadata_ready']
    assert p.archive_scope(now,sessions,[row('20261126'),row('20261127')])['source_metadata_ready']
    bad=list(row('20261127'));bad[-1]=now+timedelta(seconds=1)
    assert p.archive_scope(now,sessions,[row('20261126'),tuple(bad)])['invalid_days']==['20261127']
def test_preflight_without_activation(monkeypatch):
    monkeypatch.setattr(p,'run',lambda a,b:dict(state='READ_ONLY'))
    assert r.run('preflight',env={'NOVA_ATR_SOURCE_READ_DSN':'fixture','NOVA_ATR_WRITER_DSN':'fixture'})['state']=='READ_ONLY'
    with pytest.raises(ValueError,match='MODE'):r.run('preflight',apply=True,env={})


def test_dec10_first_eligible_observation_requires_dec09_official_archive():
    import nova_atr_forward_contract as f
    import nova_atr_down_forward_contract as d
    assert f.FIRST_ANCHOR==date(2026,12,9)
    assert f.POLICY["version"]=="ATR_FORWARD_V2"
    assert d.POLICY["first_anchor"]==f.FIRST_ANCHOR.isoformat()
    assert d.POLICY["parent_policy_sha256"]==f.POLICY_SHA
    assert f.POLICY_SHA==f.digest(f.POLICY) and d.POLICY_SHA==f.digest(d.POLICY)
    sessions=[date(2026,11,25),date(2026,12,8),date(2026,12,9),date(2026,12,10)]
    now=datetime(2026,12,10,8,45,tzinfo=KST)
    def row(day):
        return (day,'a'*64,2,dict(day=day,source='KRX_OFFICIAL',complete=True,market_counts={'KOSPI':1,'KOSDAQ':1}),now-timedelta(minutes=5))
    got=p.archive_scope(now,sessions,[row('20261208')])
    assert got['first_anchor_reached'] and not got['source_metadata_ready']
    assert got['missing_days']==['20261209']
    assert p.archive_scope(now,sessions,[row('20261208'),row('20261209')])['source_metadata_ready']
    assert not p.archive_scope(now.replace(hour=7),sessions,[])['first_anchor_reached']
