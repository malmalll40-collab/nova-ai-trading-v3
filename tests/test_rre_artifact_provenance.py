import io,hashlib,json,zipfile
import pytest
import nova_rre_artifact_provenance as m
from nova_rre_commitment_store import canonical

def archive(q,name="rre-preopen-commitment.json"):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:z.writestr(name,canonical(q))
    return b.getvalue()
def fixture():
    q=dict(state="SOURCE_PREFLIGHT_ONLY",signal_authorized=False,orders_enabled=False,db_write=False,external_artifact_timestamp_verified=False,provider_calls=0)
    data=archive(q);rid=m.PREFLIGHT_RUN;repo={"id":m.REPO_ID}
    r=dict(id=rid,path=m.WORKFLOW,repository=repo,head_repository=repo,head_branch="main",head_sha=m.PIN,event="push",run_attempt=1,status="completed",conclusion="success",created_at="2026-12-11T01:47:29Z",run_started_at="2026-12-11T01:47:29Z",updated_at="2026-12-11T01:49:05Z")
    a=dict(id=16477512252,name="rre-preopen-commitment-"+str(rid),expired=False,size_in_bytes=len(data),digest="sha256:"+hashlib.sha256(data).hexdigest(),created_at="2026-12-11T01:49:03Z",workflow_run=dict(id=rid,repository_id=m.REPO_ID,head_repository_id=m.REPO_ID,head_branch="main",head_sha=m.PIN))
    return q,data,r,dict(total_count=1,artifacts=[a])
def test_actual_preflight_metadata_shape():
    q,data,r,a=fixture();meta,size=m.metadata(r,a,m.PREFLIGHT_RUN,preflight=True)
    assert meta["artifact_id"]==16477512252 and m.parse_zip(data,meta["artifact_sha256"],size)==q
def test_wrong_run_repo_attempt_and_event():
    for k,v in (("run_attempt",2),("head_branch","fork"),("event","pull_request"),("repository",{"id":1})):
        q,b,r,a=fixture();r[k]=v
        with pytest.raises(Exception):m.metadata(r,a,m.PREFLIGHT_RUN,preflight=True)
def test_artifact_origin_and_digest_required():
    for k,v in (("expired",True),("digest",None),("name","wrong"),("workflow_run",{"id":123})):
        q,b,r,a=fixture();a["artifacts"][0][k]=v
        with pytest.raises(Exception):m.metadata(r,a,m.PREFLIGHT_RUN,preflight=True)
def test_multiple_artifacts_and_future_timestamp():
    q,b,r,a=fixture();a["total_count"]=2
    with pytest.raises(Exception):m.metadata(r,a,m.PREFLIGHT_RUN,preflight=True)
    q,b,r,a=fixture();a["artifacts"][0]["created_at"]="2099-12-11T01:49:03Z"
    with pytest.raises(Exception):m.metadata(r,a,m.PREFLIGHT_RUN,preflight=True)
def test_zip_digest_and_member_inventory():
    b=archive({"ok":True},"../receipt.json")
    with pytest.raises(Exception):m.parse_zip(b,hashlib.sha256(b).hexdigest(),len(b))
    b=archive({"ok":True})
    with pytest.raises(Exception):m.parse_zip(b,"0"*64,len(b))
def test_signed_host_no_credentials_or_cleartext():
    assert m.signed_host("https://abc.blob.core.windows.net/path?sig=x")
    for u in ("http://abc.blob.core.windows.net/x","https://abc.blob.core.windows.net.evil.test/x","https://user@abc.blob.core.windows.net/x","https://abc.blob.core.windows.net:8888/x"):
        assert not m.signed_host(u)
def test_verify_preflight_not_commitment():
    q,b,r,a=fixture()
    class Fake:
        def get(self,path):return a if "/artifacts?" in path else r
        def download(self,id):return b
    got,meta=m.verify(Fake(),m.PREFLIGHT_RUN,preflight=True,head_check=lambda h:None)
    assert got==q and meta["event"]=="push"
    with pytest.raises(Exception):m.verify(Fake(),m.PREFLIGHT_RUN,head_check=lambda h:None)
