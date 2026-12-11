from datetime import datetime
import pytest
import nova_rre_scheduled_capture as cap
import nova_rre_automatic_archive as auto
import nova_rre_artifact_provenance as p
from test_rre_artifact_provenance import fixture
from test_rre_commitment_store import fixture as receipt_fixture, valid

def env(event="schedule"):
    return dict(GITHUB_REPOSITORY=p.REPO,GITHUB_REF="refs/heads/main",GITHUB_RUN_ATTEMPT="1",
        GITHUB_EVENT_NAME=event,GITHUB_RUN_ID="123",NOVA_ATR_SOURCE_READ_DSN="read",
        NOVA_RRE_COMMITMENT_KEY="ab"*32,UPSTREAM_RUN_ID="123",GH_TOKEN="dummy")

def test_capture_outside_window_never_reads():
    q=cap.run(env(),scope_for=lambda t:None,take=lambda *a,**k:pytest.fail("no read"))
    assert q["state"]=="OUTSIDE_CAPTURE_WINDOW"
def test_pause_and_non_schedule_block():
    e=env();e["NOVA_RRE_AUTOMATION_PAUSED"]="1"
    assert cap.run(e,take=lambda *a,**k:pytest.fail("paused"))["state"]=="AUTOMATION_PAUSED"
    with pytest.raises(Exception):cap.run(env("workflow_dispatch"))
def test_capture_no_ready_source_no_receipt():
    q=cap.run(env(),scope_for=lambda t:("20261214","20261215","2026-12-15T09:00:00+09:00"),take=lambda *a,**k:dict(state="SOURCE_NOT_READY"))
    assert q["state"]=="SOURCE_NOT_READY"
def test_scheduled_metadata_and_ledger_scope():
    q,b,r,a=fixture();r["event"]="schedule";r["path"]=p.SCHEDULED_WORKFLOW
    m,size=p.metadata(r,a,r["id"])
    assert m["event"]=="schedule" and m["workflow_path"]==p.SCHEDULED_WORKFLOW
    r["path"]=p.WORKFLOW
    with pytest.raises(Exception):p.metadata(r,a,r["id"])
    receipt,meta=receipt_fixture();meta.update(event="schedule",workflow_path=p.SCHEDULED_WORKFLOW)
    assert valid(receipt,meta)
    meta["workflow_path"]=p.WORKFLOW
    with pytest.raises(Exception):valid(receipt,meta)
def upstream(artifacts,**overrides):
    r=dict(id=123,path=p.SCHEDULED_WORKFLOW,event="schedule",head_branch="main",repository={"id":p.REPO_ID},head_repository={"id":p.REPO_ID},run_attempt=1,status="completed",conclusion="success")
    r.update(overrides)
    class Client:
        def get(self,path):
            return dict(total_count=len(artifacts),artifacts=artifacts) if "/artifacts?" in path else r
    return lambda token:Client()
def test_no_artifact_no_archive():
    q=auto.run(env("workflow_run"),client_factory=upstream([]),archive=lambda *a:pytest.fail("skip"))
    assert q["state"]=="NO_COMMITMENT_ARTIFACT" and not q["db_write"]
def test_bad_upstream_never_archive():
    for k,v in (("event","workflow_dispatch"),("run_attempt",2),("head_branch","fork"),("conclusion","failure")):
        with pytest.raises(Exception):auto.run(env("workflow_run"),client_factory=upstream([{}],**{k:v}),archive=lambda *a:pytest.fail("invalid"))
def test_auto_archive_only_verified_pipeline():
    def archive(e,r):
        assert e["NOVA_RRE_VERIFIED_ARCHIVE_ENABLED"]=="1" and r==123
        return dict(state="VERIFIED_ENVELOPE_READBACK")
    assert auto.run(env("workflow_run"),client_factory=upstream([{}]),archive=archive)["state"]=="VERIFIED_ENVELOPE_READBACK"
def test_push_readiness_and_pause_no_archive():
    q=auto.run(env("push"),readiness=lambda e:dict(state="AUTH_CONFIGURATION_READY",db_write=False),archive=lambda *a:pytest.fail("no archive"))
    assert q["automatic_archive"] is False
    e=env("workflow_run");e["NOVA_RRE_AUTOMATION_PAUSED"]="1"
    assert auto.run(e,client_factory=lambda *a:pytest.fail("paused"))["state"]=="AUTOMATION_PAUSED"
