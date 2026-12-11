"""Authenticate GitHub RRE receipt artifacts before archival.

Read-only verification by default. No candidate lists, credentials or signed
download URLs in logs. External artifact provenance is not HMAC verification.
"""
import argparse,hashlib,io,json,os,re,subprocess,zipfile
from datetime import datetime
from urllib.parse import urlsplit
import requests
from krx_publication import local
from nova_paper_cloud_ledger import require
import nova_rre_commitment_store as ledger

REPO="malmalll40-collab/nova-ai-trading-v3"
REPO_ID=1450967919
WORKFLOW=".github/workflows/nova-rre-preopen-commitment.yml"
PIN="311e60b935b7ac19e77fc818729ff0760025f346"
PREFLIGHT_RUN=48692992905
SCHEDULED_WORKFLOW=".github/workflows/nova-rre-scheduled-capture.yml"
SCHEDULED_BLOBS={SCHEDULED_WORKFLOW:"57450b8d02bdbc867e9e65e280d47dcf88054a85",
    "nova_rre_scheduled_capture.py":"1c69c586390631f2ee7aebaca85b213d3802dc12"}
MAX_ZIP=32768
MAX_BODY=8192
FILES=(WORKFLOW,"nova_rre_preopen_commitment.py","nova_rre_future_window.py",
    "nova_regime_reversal_v2.py","nova_regime_reversal_v3.py","nova_regime_reversal_v4.py",
    "nova_regime_reversal_v5.py","nova_regime_reversal_v6.py","nova_signal_evolution_batch.py",
    "nova_atr_reversal_research.py","nova_rre_exit_audit.py","nova_rre_path_diagnostic.py",
    "nova_regime_gap_recovery_audit.py","nova_atr_forward_contract.py","nova_atr_forward_source.py",
    "nova_atr_history_cache.py","nova_atr_history_restore.py","nova_atr_down_index_source.py",
    "nova_atr_reviewed_calendar.py","krx_calendar_verified.py","krx_publication.py","nova_sre_morning.py",
    "nova_evolution_forward_contract.py","nova_paper_cloud_ledger.py","requirements.txt")
def check_head(head):
    require(isinstance(head,str) and re.fullmatch("[0-9a-f]{40}",head) is not None,"HEAD")
    for args in (["merge-base","--is-ancestor",PIN,head],["merge-base","--is-ancestor",head,"HEAD"],
                 ["diff","--exit-code",PIN,head,"--",*FILES]):
        r=subprocess.run(["git",*args],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15)
        require(r.returncode==0,"FROZEN_SOURCE")
def check_scheduled_head(head):
    check_head(head)
    for path,expected in SCHEDULED_BLOBS.items():
        got=subprocess.run(["git","rev-parse",head+":"+path],capture_output=True,text=True,timeout=10)
        require(got.returncode==0 and got.stdout.strip()==expected,"SCHEDULED_CAPTURE_PIN")
def utc(s):
    require(isinstance(s,str),"TIME")
    t=datetime.fromisoformat(s.replace("Z","+00:00"));local(t);return t
def metadata(run,listing,run_id,*,preflight=False):
    require(ledger.posint(run_id) and run["id"]==run_id,"RUN_ID")
    event=run["event"]
    path=SCHEDULED_WORKFLOW if event=="schedule" else WORKFLOW
    require(run["path"]==path and event in (("push",) if preflight else ("workflow_dispatch","schedule")),"WORKFLOW_EVENT")
    require(run["repository"]["id"]==run["head_repository"]["id"]==REPO_ID and run["head_branch"]=="main","ORIGIN")
    require(run["event"]==event and type(run["run_attempt"]) is int and run["run_attempt"]==1 and run["status"]=="completed" and run["conclusion"]=="success","RUN_STATE")
    if preflight:require(run_id==PREFLIGHT_RUN and run["head_sha"]==PIN,"PREFLIGHT_PIN")
    require(listing["total_count"]==1 and len(listing["artifacts"])==1,"ARTIFACT_COUNT")
    a=listing["artifacts"][0];link=a["workflow_run"];name="rre-preopen-commitment-"+str(run_id)
    require(a["name"]==name and a["expired"] is False and ledger.posint(a["id"]) and type(a["size_in_bytes"]) is int and 0<a["size_in_bytes"]<=MAX_ZIP,"ARTIFACT")
    require(link["id"]==run_id and link["repository_id"]==link["head_repository_id"]==REPO_ID and link["head_branch"]=="main" and link["head_sha"]==run["head_sha"],"ARTIFACT_ORIGIN")
    dg=a["digest"];require(isinstance(dg,str) and dg.startswith("sha256:") and ledger.hex64(dg[7:]),"ARTIFACT_HASH")
    created=utc(a["created_at"])
    require(utc(run["created_at"])<=utc(run["run_started_at"])<=created<=utc(run["updated_at"]) and created<=datetime.now(created.tzinfo),"ARTIFACT_CLOCK")
    return dict(repository=REPO,workflow_path=path,event=event,branch="main",run_id=run_id,
        run_attempt=1,run_status="completed",run_conclusion="success",head_sha=run["head_sha"],
        artifact_id=a["id"],artifact_name=name,artifact_created_at=created.isoformat(),artifact_sha256=dg[7:]),a["size_in_bytes"]
def parse_zip(data,sha,size):
    require(len(data)==size and 0<len(data)<=MAX_ZIP and hashlib.sha256(data).hexdigest()==sha,"ZIP_HASH")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        info=z.infolist();require(len(info)==1,"ZIP_INVENTORY")
        i=info[0];require(i.filename=="rre-preopen-commitment.json" and 0<i.file_size<=MAX_BODY and not i.is_dir() and not i.flag_bits&1,"ZIP_MEMBER")
        with z.open(i) as f:body=f.read(MAX_BODY+1)
    require(len(body)==i.file_size,"BODY_SIZE")
    def unique(pairs):
        q={}
        for k,v in pairs:
            require(k not in q,"DUPLICATE_JSON_KEY");q[k]=v
        return q
    q=json.loads(body,object_pairs_hook=unique,parse_constant=lambda _:require(False,"JSON_NUMBER"))
    require(isinstance(q,dict) and ledger.canonical(q)==body,"CANONICAL_RECEIPT")
    return q
def signed_host(url):
    u=urlsplit(url);h=u.hostname or ""
    return u.scheme=="https" and u.username is None and u.password is None and u.port in (None,443) and (h.endswith(".blob.core.windows.net") or h.endswith(".actions.githubusercontent.com") or h.endswith(".githubusercontent.com"))
class GitHub:
    def __init__(self,token):
        require(bool(token),"GITHUB_TOKEN_REQUIRED")
        self.headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"}
    def get(self,path):
        with requests.get("https://api.github.com/repos/"+REPO+path,headers=self.headers,timeout=(5,15),allow_redirects=False,stream=True) as r:
            require(r.status_code==200,"GITHUB_METADATA_HTTP")
            body=b""
            for chunk in r.iter_content(8192):
                body+=chunk;require(len(body)<=262144,"METADATA_CAP")
            return json.loads(body)
    def download(self,artifact_id):
        require(ledger.posint(artifact_id),"ARTIFACT_ID")
        with requests.get("https://api.github.com/repos/"+REPO+"/actions/artifacts/"+str(artifact_id)+"/zip",headers=self.headers,timeout=(5,15),allow_redirects=False,stream=True) as r:
            require(r.status_code==302,"ARTIFACT_REDIRECT")
            url=r.headers.get("Location","");require(signed_host(url),"DOWNLOAD_HOST")
        # Do not forward GitHub authorization to the signed storage host.
        with requests.get(url,timeout=(5,20),allow_redirects=False,stream=True) as r:
            require(r.status_code==200,"ARTIFACT_HTTP");body=b""
            for chunk in r.iter_content(8192):
                body+=chunk;require(len(body)<=MAX_ZIP,"DOWNLOAD_CAP")
            return body
def verify(client,run_id,*,preflight=False,head_check=check_head):
    require(ledger.posint(run_id),"RUN_ID")
    run=client.get("/actions/runs/"+str(run_id))
    listing=client.get("/actions/runs/"+str(run_id)+"/artifacts?per_page=100")
    meta,size=metadata(run,listing,run_id,preflight=preflight)
    head_check(meta["head_sha"])
    if meta["event"]=="schedule":check_scheduled_head(meta["head_sha"])
    q=parse_zip(client.download(meta["artifact_id"]),meta["artifact_sha256"],size)
    if preflight:
        require(q.get("state")=="SOURCE_PREFLIGHT_ONLY" and all(q.get(k) is False for k in ("signal_authorized","orders_enabled","db_write","external_artifact_timestamp_verified")) and q.get("provider_calls")==0,"PREFLIGHT_CONTENT")
    else:
        ledger.validate(q,meta)
    return q,meta
def main():
    a=argparse.ArgumentParser();a.add_argument("mode",choices=("preflight","verify","archive"));a.add_argument("--run-id",type=int,default=PREFLIGHT_RUN);args=a.parse_args()
    try:
        require(os.getenv("GITHUB_REPOSITORY")==REPO and os.getenv("GITHUB_REF")=="refs/heads/main" and os.getenv("GITHUB_RUN_ATTEMPT")=="1","TRUSTED_MAIN")
        event=os.getenv("GITHUB_EVENT_NAME")
        require(event in (("push","workflow_dispatch") if args.mode=="preflight" else ("workflow_dispatch",)),"EVENT")
        q,meta=verify(GitHub(os.getenv("GH_TOKEN")),args.run_id,preflight=args.mode=="preflight")
        out=dict(state="PREFLIGHT_ARTIFACT_PROVENANCE_OK" if args.mode=="preflight" else "COMMITMENT_ARTIFACT_PROVENANCE_OK",run_id=meta["run_id"],artifact_id=meta["artifact_id"],
            github_api_artifact_provenance_checked=True,hmac_content_verified=False,independent_holdout=False,db_write=False,signal_authorized=False,orders_enabled=False)
        require(args.mode!="archive","USE_VERIFIED_ARCHIVE_PIPELINE")
        print("RRE_ARTIFACT_STATUS",json.dumps(out,allow_nan=False),flush=True)
    except Exception as exc:
        print("RRE_ARTIFACT_BLOCKED",json.dumps(dict(error_type=type(exc).__name__,signal_authorized=False,orders_enabled=False,db_write=None if args.mode=="archive" else False)),flush=True)
        raise SystemExit(1) from None
if __name__=="__main__":main()
