from datetime import date,datetime,time
from zoneinfo import ZoneInfo
import pytest
import nova_evolution_forward_runner as r
import nova_evolution_forward_source as s
import nova_evolution_forward_batch as b
import nova_evolution_forward_store as st
KST=ZoneInfo("Asia/Seoul")

def test_default_disabled_and_missing_writer(monkeypatch):
    def forbidden(*a,**kw):raise AssertionError("source read")
    monkeypatch.setattr(s,"prepare",forbidden)
    assert r.run(None,apply=True,env={})["state"]=="DISABLED"
    with pytest.raises(ValueError,match="CONFIGURATION"):
        r.run("cache",apply=True,env={"NOVA_EVOLUTION_FORWARD_ENABLED":"1","NOVA_ATR_SOURCE_READ_DSN":"fixture"})

def test_preflight_does_not_write(monkeypatch):
    q=dict(asof="2026-12-10",entry_day="2026-12-11",reports={"KOSPI":{"receipts":[{}],"unavailable":["X"]}})
    monkeypatch.setattr(s,"prepare",lambda *a:q)
    monkeypatch.setattr(b,"validate",lambda x:None)
    def forbidden(*a,**kw):raise AssertionError("unexpected write")
    monkeypatch.setattr(st,"persist",forbidden)
    z=r.run("cache",env={"NOVA_EVOLUTION_FORWARD_ENABLED":"1","NOVA_ATR_SOURCE_READ_DSN":"fixture"})
    assert z["state"]=="EVOLUTION_PREFLIGHT_ONLY" and z["observed_count"]==1 and z["missing_count"]==1

def test_source_only_frozen_entry_dates():
    ds=[date(2026,12,10),date(2026,12,11),date(2026,12,14)]
    def window(j):
        return (datetime.combine(ds[j],time(8,45),KST),ds,ds[max(0,j-1)],datetime.combine(ds[j],time(9),KST),[])
    assert s.admit(window(1))==window(1)
    for j in (0,2):
        with pytest.raises(ValueError,match="ANCHOR"):s.admit(window(j))
