import io,json,zipfile
import pytest
import nova_paper_evolution_sync as e
import nova_paper_scorecard_sync as t
from nova_paper_self_evolution_feedback import base
from test_paper_scorecard_sync import ENV,TOKEN,URL,Response

def archive(q,kind="feedback"):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w") as z:z.writestr(e.SOURCES[kind][1],json.dumps(q))
    return buf.getvalue()

def test_feedback_scope_and_whitelisted_fields():
    q=dict(base("FEEDBACK_BLOCKED"),unrelated="not returned")
    x=e.decode(archive(q),"feedback")
    assert x["state"]=="FEEDBACK_BLOCKED" and x["auto_apply"] is False and "unrelated" not in x
    for k in ("auto_apply","orders_enabled","signal_authorized","db_write"):
        with pytest.raises(ValueError):e.decode(archive(dict(q,**{k:True})),"feedback")

def test_registry_requires_shadow_scope_and_matching_policy():
    from nova_paper_challenger_registry import base as rb
    from nova_paper_shadow_adoption_guard import base as sb
    q=rb("REGISTRY_REVIEW_ONLY",db_write=True,registered=1,registered_total=1,feedback_state="DISCOVERY_REVIEW_ONLY",
         reviews=[dict(challenger="side_release_next_open",freeze_sha256="a"*64,stored_at="2026-12-10T21:25:00+09:00",registry_readback_verified=True,shadow_guard=sb("SHADOW_COLLECTING",fallback_required=False))])
    assert e.decode(archive(q,"registry"),"registry")["registered"]==1
    q["reviews"][0]["shadow_guard"]["auto_apply"]=True
    with pytest.raises(ValueError):e.decode(archive(q,"registry"),"registry")

def test_disabled_and_invalid_kind_no_network():
    def forbidden():raise AssertionError("network")
    assert e.fetch("feedback",{},session_factory=forbidden)["state"]=="SYNC_DISABLED"
    with pytest.raises(ValueError):e.fetch("arbitrary",ENV,session_factory=forbidden)

def test_feedback_fixed_artifact_and_token_isolation():
    calls=[]
    name=e.SOURCES["feedback"][0]
    art=dict(id=123,name=name,expired=False,size_in_bytes=400,workflow_run=dict(id=456,head_branch="main",head_sha="a"*40))
    run=dict(id=456,path=t.WORKFLOW,head_branch="main",status="completed",conclusion="success",event="schedule",
             head_sha="a"*40,repository=dict(full_name=t.REPO),head_repository=dict(full_name=t.REPO))
    class Session:
        def __enter__(self):return self
        def __exit__(self,*args):return False
        def get(self,url,**kw):
            calls.append((url,kw["headers"]))
            if url==t.API+"/actions/artifacts?name="+name+"&per_page=10":return Response(json.dumps(dict(artifacts=[art])).encode())
            if url==t.API+"/actions/runs/456":return Response(json.dumps(run).encode())
            if url==t.API+"/actions/artifacts/123/zip":return Response(status=302,headers={"Location":URL})
            if url==URL:return Response(archive(base("FEEDBACK_BLOCKED")))
            raise AssertionError("unexpected URL")
    q=e.fetch("feedback",ENV,session_factory=Session)
    assert q["state"]=="ARTIFACT_READY" and q["paper_evolution"]["state"]=="FEEDBACK_BLOCKED"
    assert len(calls)==4 and all(h["Authorization"]=="Bearer "+TOKEN for u,h in calls[:3])
    assert "Authorization" not in calls[-1][1] and TOKEN not in str(q)

def test_wrong_artifact_filename_rejected():
    with pytest.raises(ValueError):e.decode(archive(base("FEEDBACK_BLOCKED")),"registry")
