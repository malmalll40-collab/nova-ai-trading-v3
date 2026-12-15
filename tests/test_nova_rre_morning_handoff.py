from datetime import datetime, timedelta
import pytest
import nova_rre_morning_handoff as h
from krx_publication import KST

NOW=datetime(2026,12,16,8,42,tzinfo=KST)
SCOPE=("20261215","20261216","2026-12-16T09:00:00+09:00")
def scope(t): return SCOPE
def upstream(**changes):
    return dict(path=h.UPSTREAM,event="workflow_dispatch",head_branch="main",run_attempt=1,
        status="completed",conclusion="success",repository={"id":h.provenance.REPO_ID},
        head_repository={"id":h.provenance.REPO_ID},created_at=(NOW-timedelta(minutes=1)).isoformat(),
        updated_at=(NOW-timedelta(seconds=10)).isoformat(),**changes)
def env(**kw):
    q=dict(GITHUB_REPOSITORY=h.provenance.REPO,GITHUB_REF="refs/heads/main",
           GITHUB_RUN_ATTEMPT="1",GITHUB_EVENT_NAME="workflow_run")
    q.update(kw);return q
def forbidden(*a,**kw): raise AssertionError("must not call")

def test_valid_independent_slot():
    assert h.gate(NOW,upstream(),scope)==SCOPE

def test_late_and_no_session():
    assert h.gate(NOW+timedelta(minutes=5),upstream(),scope) is None
    assert h.gate(NOW,upstream(),lambda _:None) is None

def test_wrong_event_and_forged_origin():
    q=upstream();q["event"]="schedule"
    with pytest.raises(ValueError,match="UPSTREAM_ORIGIN"):h.gate(NOW,q,scope)
    q=upstream();q["head_repository"]={"id":0}
    with pytest.raises(ValueError,match="UPSTREAM_ORIGIN"):h.gate(NOW,q,scope)

def test_stale_upstream():
    q=upstream();q["created_at"]=(NOW-timedelta(days=1)).isoformat()
    assert h.gate(NOW,q,scope) is None

def test_disabled_no_calls():
    assert h.run(env(),client_factory=forbidden)["state"]=="HANDOFF_DISABLED"
    assert h.run(env(**{h.FLAG:"1","NOVA_RRE_AUTOMATION_PAUSED":"1"}),client_factory=forbidden)["state"]=="HANDOFF_DISABLED"

def test_push_readiness_only():
    q=h.run(env(GITHUB_EVENT_NAME="push"),client_factory=forbidden,send=forbidden,
            readiness=lambda _:{"state":"AUTH_CONFIGURATION_READY"})
    assert q["state"]=="HANDOFF_PREFLIGHT" and not q["db_write"]

def test_existing_primary_artifact_holds(monkeypatch):
    monkeypatch.setattr(h,"inventory",lambda *a:([{"id":1}],False))
    monkeypatch.setattr(h,"has_artifact",lambda *a:True)
    assert h.primary_hold(None,NOW)
    monkeypatch.setattr(h,"inventory",lambda *a:([],True))
    assert h.primary_hold(None,NOW)

def test_incomplete_inventory_rejected():
    class C:
        def get(self,p): return {"workflow_runs":[],"total_count":1}
    with pytest.raises(ValueError,match="RUN_INVENTORY"):h.inventory(C(),h.PRIMARY,NOW)
