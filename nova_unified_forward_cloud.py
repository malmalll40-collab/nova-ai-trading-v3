"""Opt-in isolated capture and authenticated single-receipt review.

No DB writes, no raw membership export. Requires reviewed source revision,
separate key and existing source reader configuration. Not an adoption gate.
"""
import argparse, hashlib, io, json, os, re, subprocess, zipfile
from datetime import datetime, timedelta, time, date
from pathlib import Path
from research_energy_pro import cloud_runner as cr
from research_energy_pro.pps_runner import load
from research_energy_pro.selector import canonical
from nova_atr_reviewed_calendar import reviewed_sessions
from nova_sre_morning import calendar as session_open
from nova_rre_artifact_provenance import GitHub, REPO, REPO_ID, utc
import nova_unified_signal_forward as f

WORKFLOW=".github/workflows/nova-unified-forward.yml"
MEMBER="unified-preopen.json"
PIN_PATHS=(WORKFLOW, ".github/workflows/nova-unified-forward-archive.yml")
MAX_ZIP=32768
MAX_BODY=8192
SAFETY=dict(adoption="HOLD",signal_authorized=False,orders_enabled=False,db_write=False,provider_calls=0)

def check_head(pin, head):
    for value in (pin,head):
        f.need(isinstance(value,str) and re.fullmatch("[0-9a-f]{40}",value) is not None,"REVIEWED_REVISION")
    # The runner checks out the immutable, operator-reviewed revision.
    # The event's main-branch SHA and historical capture/review run SHA
    # must descend from that revision with unchanged workflow definitions.
    current=os.getenv("GITHUB_SHA","")
    f.need(re.fullmatch("[0-9a-f]{40}",current) is not None,"EVENT_HEAD")
    actual=subprocess.run(["git","rev-parse","HEAD"],capture_output=True,text=True,check=True,timeout=10).stdout.strip()
    f.need(actual==pin,"CHECKOUT_PIN")
    for args in (["merge-base","--is-ancestor",pin,head],
                 ["merge-base","--is-ancestor",head,current],
                 ["diff","--exit-code",pin,head,"--",*PIN_PATHS],
                 ["diff","--exit-code","HEAD","--"]):
        f.need(subprocess.run(["git",*args],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20).returncode==0,"SOURCE_REVISION")

def bound_source(source_sha,pin):
    f.need(isinstance(pin,str) and re.fullmatch("[0-9a-f]{40}",pin) is not None,"REVIEWED_REVISION")
    f.need(isinstance(source_sha,str) and re.fullmatch("[0-9a-f]{64}",source_sha) is not None,"SOURCE_SHA")
    return f.digest(dict(source_sha256=source_sha,reviewed_revision=pin))

def scope(now, *, sessions=reviewed_sessions, opening=session_open):
    f.need(now.tzinfo is not None,"CLOCK")
    t=now.astimezone(f.KST)
    if not time(8)<=t.time()<time(8,55):return None
    ds=list(sessions(t.date()-timedelta(days=14),t.date()))
    f.need(ds==sorted(set(ds)) and all(t.date()-timedelta(days=14)<=d<=t.date() for d in ds),"SESSION_SCOPE")
    if len(ds)<2 or ds[-1]!=t.date():return None
    op=opening(t.date())
    if op is None:return None
    f.need(op.tzinfo is not None and op.astimezone(f.KST).date()==t.date(),"OPEN_SCOPE")
    if op-t<timedelta(minutes=2):return None
    d,e=(x.strftime("%Y%m%d") for x in ds[-2:])
    if d<f.FIRST or d not in cr.EXPECTED or e not in cr.EXPECTED:return None
    return d,e,op.isoformat()

def key(env):
    k=env.get("NOVA_UNIFIED_FORWARD_KEY","")
    f.need(re.fullmatch("[0-9a-fA-F]{64}",k) is not None,"KEY_CONFIGURATION")
    return bytes.fromhex(k)

def source_proof(dsn, day, cutoff):
    # Reconstruct precisely the PPS loader's source fingerprint, checking
    # timestamps against the authenticated capture time.
    with cr.conn(dsn,"nova_research") as c:
        cr.identity(c,"nova_research")
        seed=bytes(c.execute("SELECT body FROM nova_energy_pro_draft.private_seed WHERE id='index_20261125'").fetchone()[0])
        _,days=cr.checked_calendar(seed,day)
        needed=[date.fromisoformat(d) for d in days if d>"20261125"]
        rows=c.execute("SELECT day,digest,received_at,inventory_verified FROM nova_volume_stage.snapshot WHERE day=ANY(%s::date[]) ORDER BY day",(needed,)).fetchall()
        f.need([r[0] for r in rows]==needed,"PREFIX_COVERAGE")
        f.need(all(r[2].tzinfo is not None and r[2]<=cutoff for r in rows),"LATE_SOURCE")
        proof=[dict(day=d.strftime("%Y%m%d"),digest=h,received_at=t.isoformat(),inventory_verified=v is True) for d,h,t,v in rows]
        return days,cr.sha(canonical(dict(archive=cr.SOURCE,manifest=cr.MANIFEST_SHA,seed=cr.SEED,code=cr.HASHES,days=days,stage=proof,calendar_verified=False,nov30_feature_only=True)).encode())

def read_prefix(dsn,day,cutoff):
    expected=source_proof(dsn,day,cutoff)
    raw,idx,days,h=load(dsn,day)
    f.need((days,h)==expected==source_proof(dsn,day,cutoff),"SOURCE_CHANGED")
    return raw,idx,days,h

def capture(env, *, clock=lambda:datetime.now(f.KST), read=read_prefix, select=f.capture_rows, scope_for=scope):
    start=clock()
    first=scope_for(start)
    if first is None:return dict(state="OUTSIDE_CAPTURE_WINDOW",**SAFETY),None
    d,e,op=first
    eligible,_=cr.analysis_publication(start)
    f.need(bool(eligible) and eligible[-1]==d,"SOURCE_NOT_PUBLISHED")
    raw,idx,days,h=read(env["NOVA_VOLUME_RESEARCH_DSN"],d,start)
    rows=select(raw,idx,days)
    if scope_for(clock())!=first:return dict(state="CAPTURE_DEADLINE_PASSED",**SAFETY),None
    receipt=f.commitment(rows,d,e,op,bound_source(h,env["NOVA_UNIFIED_FORWARD_REVIEWED_SHA"]),key(env),int(env["GITHUB_RUN_ID"]))
    return dict(state="DRAFT_CAPTURED",**SAFETY),receipt

def metadata(run,listing,run_id,now):
    f.need(type(run_id) is int and run_id>0 and run["id"]==run_id and run["path"]==WORKFLOW and run["event"]=="schedule","RUN_IDENTITY")
    f.need(run["repository"]["id"]==run["head_repository"]["id"]==REPO_ID and run["head_branch"]=="main" and run["run_attempt"]==1 and run["status"]=="completed" and run["conclusion"]=="success","RUN_ORIGIN")
    f.need(listing["total_count"]==1 and len(listing["artifacts"])==1,"ARTIFACT_COUNT")
    a=listing["artifacts"][0];link=a["workflow_run"]
    f.need(a["name"]=="unified-preopen-"+str(run_id) and a["expired"] is False and type(a["id"]) is int and a["id"]>0 and type(a["size_in_bytes"]) is int and 0<a["size_in_bytes"]<=MAX_ZIP,"ARTIFACT")
    f.need(link["id"]==run_id and link["repository_id"]==link["head_repository_id"]==REPO_ID and link["head_branch"]=="main" and link["head_sha"]==run["head_sha"],"ARTIFACT_ORIGIN")
    created=utc(a["created_at"])
    f.need(utc(run["created_at"])<=utc(run["run_started_at"])<=created<=utc(run["updated_at"])<=now,"ARTIFACT_CLOCK")
    dg=a["digest"]
    f.need(isinstance(dg,str) and re.fullmatch("sha256:[0-9a-f]{64}",dg) is not None,"ARTIFACT_DIGEST")
    return a["id"],a["size_in_bytes"],dg[7:],created,run["head_sha"]

def parse(data,size,sha):
    f.need(len(data)==size and 0<size<=MAX_ZIP and hashlib.sha256(data).hexdigest()==sha,"ZIP_HASH")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos=z.infolist()
        f.need(len(infos)==1 and infos[0].filename==MEMBER and 0<infos[0].file_size<=MAX_BODY and not infos[0].flag_bits&1,"ZIP_MEMBER")
        body=z.read(infos[0])
    q=json.loads(body)
    f.need(isinstance(q,dict) and f.canonical(q)==body,"RECEIPT_CANONICAL")
    return q

def review(env,run_id,*,client=None,clock=lambda:datetime.now(f.KST),read=read_prefix,select=f.capture_rows,head_check=check_head):
    now=clock()
    client=client or GitHub(env["GH_TOKEN"])
    info=metadata(client.get("/actions/runs/"+str(run_id)),client.get("/actions/runs/"+str(run_id)+"/artifacts?per_page=100"),run_id,now)
    aid,size,sha,created,head=info
    head_check(env["NOVA_UNIFIED_FORWARD_REVIEWED_SHA"],head)
    receipt=parse(client.download(aid),size,sha)
    sc=scope(created)
    f.need(sc is not None and sc==(receipt["decision_day"],receipt["entry_day"],receipt["opening"]),"PREOPEN_SCOPE")
    d,e,op=sc
    dsn=env["NOVA_VOLUME_RESEARCH_DSN"]
    raw,idx,days,h=read(dsn,d,created)
    rows=select(raw,idx,days)
    del raw,idx
    eligible,_=cr.analysis_publication(now)
    dates=days+[x for x in cr.EXPECTED if x>d]
    # Independent reviewed calendar, not inferred from subsequent prices.
    actual=[x.strftime("%Y%m%d") for x in reviewed_sessions(date.fromisoformat(d),date.fromisoformat(dates[-1]))]
    f.need(dates[dates.index(d):]==actual,"REVIEWED_CALENDAR")
    opening=datetime.fromisoformat(op)
    h=bound_source(h,env["NOVA_UNIFIED_FORWARD_REVIEWED_SHA"])
    f.verify(receipt,rows,key(env),dates,created,h,opening,run_id)
    i=dates.index(d)
    if i+5>=len(dates):return dict(state="CALENDAR_EXTENSION_REQUIRED",receipt_verified=True,**SAFETY)
    end=dates[i+5]
    if end not in eligible:return dict(state="PENDING_MATURITY",receipt_verified=True,**SAFETY)
    rr,_,dd,_=read(dsn,end,now)
    f.need(dd==dates[:i+6],"OUTCOME_CALENDAR")
    q=f.review_committed(receipt,rows,key(env),dates,created,h,opening,run_id,rr[rr.BAS_DD.isin(dates[i:i+6])],end)
    return dict(state="AUTHENTICATED_SINGLE_RECEIPT_RESEARCH_ONLY",receipt_verified=True,run_id=run_id,decision_day=d,entry_day=e,exit_day=end,policy_sha256=f.digest(f.POLICY),capture_artifact_id=aid,capture_artifact_sha256=sha,results=q["results"],independent_performance_verified=False,**SAFETY)

def main():
    p=argparse.ArgumentParser();p.add_argument("mode",choices=("capture","review"));p.add_argument("--run-id",type=int,default=0);a=p.parse_args()
    try:
        env=os.environ
        f.need(env.get("GITHUB_REPOSITORY")==REPO and env.get("GITHUB_REF")=="refs/heads/main" and env.get("GITHUB_RUN_ATTEMPT")=="1","TRUSTED_MAIN")
        f.need(env.get("NOVA_UNIFIED_FORWARD_ENABLED")=="1","DISABLED")
        f.need(env.get("GITHUB_EVENT_NAME")==("schedule" if a.mode=="capture" else "workflow_dispatch"),"EVENT")
        check_head(env["NOVA_UNIFIED_FORWARD_REVIEWED_SHA"],env["GITHUB_SHA"])
        key(env)
        if a.mode=="capture":
            q,receipt=capture(env)
            if receipt is not None:Path(env["RUNNER_TEMP"],MEMBER).write_bytes(f.canonical(receipt))
            with open(env["GITHUB_OUTPUT"],"a") as x:x.write("committed="+str(receipt is not None).lower()+"\n")
        else:
            q=review(env,a.run_id)
            if q["state"]=="AUTHENTICATED_SINGLE_RECEIPT_RESEARCH_ONLY":
                Path(env["RUNNER_TEMP"],"unified-daily-review.json").write_bytes(f.canonical(q))
        print("UNIFIED_FORWARD_STATUS",json.dumps(q,allow_nan=False),flush=True)
        if q["state"]=="CAPTURE_DEADLINE_PASSED":raise SystemExit(1)
    except Exception as exc:
        print("UNIFIED_FORWARD_BLOCKED",json.dumps(dict(error_type=type(exc).__name__,**SAFETY)),flush=True)
        raise SystemExit(1) from None
if __name__=="__main__":main()
