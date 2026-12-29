"""No external I/O: shared claim routing, research-only status and scan lifecycle."""
from datetime import datetime
from contextlib import contextmanager
import scan_smart_sync as s
import server
from test_v589_independent_scans import setup

ENV={"NOVA_SCAN_SYNC_ENABLED":"1","NOVA_VOLUME_RESEARCH_DSN":"postgresql://nova_volume_collector:test@fixture.neon.tech/nova_research?sslmode=require","KRX_API_KEY":"fixture"}
NOW=datetime(2026,12,3,8,15,tzinfo=s.KST)
def test_target_and_cache():
    assert s.target(NOW)=="2026-12-02"
    assert s.target(datetime(2026,12,2,19,tzinfo=s.KST))=="2026-12-01"
    assert s.target(datetime(2026,12,3,7,59,tzinfo=s.KST))=="2026-12-01"
    assert s.target(datetime(2026,12,3,8,0,tzinfo=s.KST))=="2026-12-02"
    assert s.target(datetime(2026,12,6,15,tzinfo=s.KST))=="2026-12-03"
    assert s.target(datetime(2026,12,7,8,0,tzinfo=s.KST))=="2026-12-04"
    assert s.target(datetime(2027,1,1,21,tzinfo=s.KST))=="2026-12-29"
    assert not s.cache_allowed({},NOW,ENV)
    assert s.cache_allowed({"research_sync":{"day":"2026-12-02","status":s.READY[0]}},NOW,ENV)
    assert not s.cache_allowed({"research_sync":{"day":"2026-12-01","status":s.READY[0]}},NOW,ENV)
    assert s.cache_allowed({},NOW,{})
class FakeDB:
    def __init__(self,exists=False):self.exists=exists
    def execute(self,sql,args=()):
        if "current_database" in sql:return Result(("nova_research","nova_volume_collector"))
        if "SELECT digest" in sql:return Result(("digest",) if self.exists else None)
        if "max(day)" in sql:return Result(("2026-12-01",))
        return Result(None)
class Result:
    def __init__(self,value):self.value=value
    def fetchone(self):return self.value
def factory(exists):
    @contextmanager
    def db():yield FakeDB(exists)
    return db
def test_existing_snapshot_no_collection(monkeypatch):
    monkeypatch.setattr(s,"verify",lambda *a:{"stock_rows":2771,"index_rows":2})
    monkeypatch.setattr(s,"run",lambda *a,**k:(_ for _ in ()).throw(AssertionError("unexpected collection")))
    r=s.sync(ENV,now=NOW,db=factory(True))
    assert r["status"]==s.READY[0] and r["stock_rows"]==2771 and not r["formal_receipt"]
def test_missing_uses_shared_claim_and_fails_open(monkeypatch):
    calls=[]
    def run(*a,**k):
        calls.append((a[1],k))
        return {"status":"PUBLICATION_PENDING"}
    monkeypatch.setattr(s,"run",run)
    r=s.sync(ENV,now=NOW,db=factory(False))
    assert calls==[("2026-12-02",{"interactive":True})]
    assert r["status"]=="PUBLICATION_PENDING" and r["latest_day"]=="2026-12-01" and not r["affects_recommendation"]
    assert s.sync(ENV,now=datetime(2026,12,6,15,tzinfo=s.KST),db=factory(False))["status"]=="OUTSIDE_COLLECTION_WINDOW"
    assert s.sync(ENV,now=datetime(2026,12,3,7,59,tzinfo=s.KST),db=factory(False))["status"]=="OUTSIDE_COLLECTION_WINDOW"
    assert s.sync(ENV,now=datetime(2026,12,3,8,14,tzinfo=s.KST),db=factory(False))["status"]=="OUTSIDE_COLLECTION_WINDOW"
    assert len(calls)==1
def test_config_and_cancel(monkeypatch):
    assert s.sync({},now=NOW)["status"]=="DISABLED"
    assert s.sync({"NOVA_SCAN_SYNC_ENABLED":"1"},now=NOW)["status"]=="NOT_CONFIGURED"
    assert s.sync(dict(ENV,NOVA_VOLUME_RESEARCH_DSN="postgresql://owner@fixture.neon.tech/nova_research?sslmode=require"),now=NOW)["status"]=="CONFIGURATION_REJECTED"
    import pytest
    with pytest.raises(RuntimeError):
        s.sync(ENV,now=NOW,checkpoint=lambda:(_ for _ in ()).throw(RuntimeError("cancel")))
def test_worker_sync_before_scan_for_both_profiles(monkeypatch):
    states=setup(monkeypatch);calls=[]
    def prep(check,progress):
        calls.append("sync");check();return {"status":"PUBLICATION_PENDING","affects_recommendation":False}
    def scan(**kw):
        calls.append("scan");return {"data_date":"20261201"}
    monkeypatch.setattr(server,"prepare_scan_sync",prep)
    monkeypatch.setattr(server,"run_market_scan",scan)
    for p in ("full","pattern"):
        states[p].update(status="running",job_id=p)
        server._scan_worker("all",p,"krx","fixture",24,p)
        assert states[p]["status"]=="complete"
        assert states[p]["result"]["research_sync"]["status"]=="PUBLICATION_PENDING"
        assert states[p]["result"]["data_date"]=="20261201"
    assert calls==["sync","scan","sync","scan"]
