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


def scenario(monkeypatch, *, manual_count=1, wrong_scope=False, existing=False, primary=False, earlier=()):
    events=[]
    q=upstream();q.update(id=10,head_sha="a"*40)
    manual=dict(id=12,event="workflow_dispatch",run_attempt=1,status="completed",
                conclusion="success",created_at=NOW.isoformat())
    class C:
        def get(self,path):
            if path=="/actions/runs/10":return q
            if path.startswith("/contents/"):
                return {"type":"file","path":h.UPSTREAM,"sha":h.UPSTREAM_BLOB}
            raise AssertionError(path)
    def inventory(client,workflow,now):
        if workflow==h.MANUAL:
            return ([dict(manual,id=12+i) for i in range(manual_count)] if "send" in events else []),False
        if workflow==h.HANDOFF:
            return [*earlier,{"id":11,"event":"workflow_run","created_at":NOW.isoformat()}],True
        raise AssertionError(workflow)
    monkeypatch.setattr(h,"inventory",inventory)
    monkeypatch.setattr(h,"primary_hold",lambda *a:primary)
    monkeypatch.setattr(h,"has_artifact",lambda *a:True)
    def verify(client,run_id):
        events.append("verify")
        return dict(decision_day="20261214" if wrong_scope else SCOPE[0],
                    entry_day=SCOPE[1],opening_kst=SCOPE[2]),{}
    monkeypatch.setattr(h.provenance,"verify",verify)
    def send(token):events.append("send")
    def archive(e,run_id):
        assert e["NOVA_RRE_VERIFIED_ARCHIVE_ENABLED"]=="1" and run_id==12
        events.append("archive")
        return dict(state="VERIFIED_ENVELOPE_READBACK",decision_day=SCOPE[0],db_write=True)
    def run():
        return h.run(env(**{h.FLAG:"1","UPSTREAM_RUN_ID":"10","GITHUB_RUN_ID":"11","GH_TOKEN":"fixture"}),
            clock=lambda:NOW,client_factory=lambda _:C(),
            readiness=lambda _:{"state":"AUTH_CONFIGURATION_READY"},
            stored=lambda *_:existing,send=send,archive=archive,sleep=forbidden,scope_for=scope)
    return run,events

def test_only_confirmed_pre_window_skips_can_be_ignored(monkeypatch):
    rows=[]
    for i, (hour,minute) in enumerate(((4,56),(6,13),(8,8),(8,25))):
        t=NOW.replace(hour=hour,minute=minute)
        rows.append(dict(id=i+1,event="workflow_run",created_at=t.isoformat(),
                         updated_at=(t+timedelta(seconds=2)).isoformat(),
                         status="completed",conclusion="skipped",run_attempt=1))
    run,events=scenario(monkeypatch,earlier=rows)
    assert run()["state"]=="HANDOFF_VERIFIED_READBACK"
    assert events==["send","verify","archive"]
    for change in (dict(status="in_progress"),dict(run_attempt=2),dict(updated_at=None),
                   dict(conclusion="failure"),dict(conclusion="cancelled"),dict(conclusion="success"),
                   dict(updated_at=NOW.replace(minute=41).isoformat())):
        run,events=scenario(monkeypatch,earlier=[*rows[:-1],dict(rows[-1],**change)])
        assert run()["state"]=="EARLIER_HANDOFF_HOLD" and events==[]


def test_verified_handoff_sequence(monkeypatch):
    run,events=scenario(monkeypatch)
    q=run()
    assert q["state"]=="HANDOFF_VERIFIED_READBACK" and q["db_write"]
    assert events==["send","verify","archive"] and not q["orders_enabled"]

def test_ambiguous_manual_never_archived(monkeypatch):
    run,events=scenario(monkeypatch,manual_count=2)
    assert run()["state"]=="AMBIGUOUS_MANUAL_RUN"
    assert events==["send"]

def test_wrong_capture_scope_never_archived(monkeypatch):
    run,events=scenario(monkeypatch,wrong_scope=True)
    with pytest.raises(ValueError,match="HANDOFF_CAPTURE_SCOPE"):run()
    assert events==["send","verify"]

def test_existing_receipt_never_dispatches(monkeypatch):
    run,events=scenario(monkeypatch,existing=True)
    assert run()["state"]=="EXISTING_RECEIPT_HOLD" and events==[]

def test_primary_active_never_dispatches(monkeypatch):
    run,events=scenario(monkeypatch,primary=True)
    assert run()["state"]=="PRIMARY_ACTIVE_OR_ARTIFACT_HOLD" and events==[]

def test_incomplete_preflight_fails_visibly():
    with pytest.raises(ValueError,match="AUTH_NOT_READY"):
        h.run(env(GITHUB_EVENT_NAME="push"),readiness=lambda _:{"state":"AUTH_CONFIGURATION_INCOMPLETE"})
