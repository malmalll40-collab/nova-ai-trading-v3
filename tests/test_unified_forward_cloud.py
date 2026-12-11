from datetime import date, datetime
import hashlib
import io
import zipfile
import pytest
import nova_unified_forward_cloud as c

NOW=datetime.fromisoformat("2026-12-15T08:26:00+09:00")
OP=datetime.fromisoformat("2026-12-15T09:00:00+09:00")
DS=[date(2026,12,14),date(2026,12,15)]
def sc(now):
    return c.scope(now,sessions=lambda a,b:DS,opening=lambda d:OP)

def test_capture_clock_and_calendar():
    assert sc(NOW)==("20261214","20261215",OP.isoformat())
    assert sc(OP) is None
    assert c.scope(NOW,sessions=lambda a,b:DS[:1],opening=lambda d:OP) is None
    with pytest.raises(ValueError,match="CLOCK"):sc(NOW.replace(tzinfo=None))

def test_capture_deadline_and_no_manual_backfill(monkeypatch):
    monkeypatch.setattr(c.cr,"analysis_publication",lambda t:(["20261214"],[]))
    env=dict(NOVA_VOLUME_RESEARCH_DSN="test",NOVA_UNIFIED_FORWARD_KEY="a"*64,NOVA_UNIFIED_FORWARD_REVIEWED_SHA="c"*40,GITHUB_RUN_ID="42")
    read=lambda dsn,day,t:(None,None,["20261214"],"b"*64)
    select=lambda *a:[("core_pps_up","000001",True)]
    times=iter([NOW,OP])
    q,r=c.capture(env,clock=lambda:next(times),read=read,select=select,scope_for=sc)
    assert q["state"]=="CAPTURE_DEADLINE_PASSED" and r is None
    q,r=c.capture(env,clock=lambda:NOW,read=read,select=select,scope_for=sc)
    assert q["state"]=="DRAFT_CAPTURED" and r["run_id"]==42
    assert r["source_sha256"]==c.bound_source("b"*64,"c"*40)
    assert c.bound_source("b"*64,"c"*40)!=c.bound_source("b"*64,"d"*40)

def artifact_fixture():
    run=dict(id=42,path=c.WORKFLOW,event="schedule",repository=dict(id=c.REPO_ID),head_repository=dict(id=c.REPO_ID),head_branch="main",run_attempt=1,status="completed",conclusion="success",head_sha="a"*40,created_at="2026-12-14T23:26:00Z",run_started_at="2026-12-14T23:27:00Z",updated_at="2026-12-14T23:45:00Z")
    a=dict(id=1,name="unified-preopen-42",expired=False,size_in_bytes=100,digest="sha256:"+"b"*64,created_at="2026-12-14T23:40:00Z",workflow_run=dict(id=42,repository_id=c.REPO_ID,head_repository_id=c.REPO_ID,head_branch="main",head_sha="a"*40))
    return run,dict(total_count=1,artifacts=[a])

def test_metadata_requires_trusted_scheduled_origin():
    run,listing=artifact_fixture()
    assert c.metadata(run,listing,42,OP)[0]==1
    run["run_attempt"]=2
    with pytest.raises(ValueError,match="RUN_ORIGIN"):c.metadata(run,listing,42,OP)
    run["run_attempt"]=1;run["event"]="workflow_dispatch"
    with pytest.raises(ValueError,match="RUN_IDENTITY"):c.metadata(run,listing,42,OP)

def test_zip_hash_and_inventory():
    z=io.BytesIO()
    with zipfile.ZipFile(z,"w") as f:f.writestr(c.MEMBER,b'{"a":1}')
    data=z.getvalue()
    assert c.parse(data,len(data),hashlib.sha256(data).hexdigest())=={"a":1}
    with pytest.raises(ValueError,match="ZIP_HASH"):c.parse(data,len(data),"a"*64)
    with zipfile.ZipFile(z,"a") as f:f.writestr("extra",b"x")
    data=z.getvalue()
    with pytest.raises(ValueError,match="ZIP_MEMBER"):c.parse(data,len(data),hashlib.sha256(data).hexdigest())

def test_key_missing_and_scope():
    with pytest.raises(ValueError,match="KEY_CONFIGURATION"):c.key({})
    assert len(c.key({"NOVA_UNIFIED_FORWARD_KEY":"a"*64}))==32
    q,r=c.capture({},clock=lambda:OP,scope_for=sc)
    assert r is None and q["orders_enabled"] is False
