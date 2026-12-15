"""Evening audit receipts and bounded read-only fallback. No dispatch, provider or order APIs."""
import argparse,json,os
from datetime import datetime,time,timedelta,timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request,urlopen
from krx_publication import KST,local

REPO="malmalll40-collab/nova-ai-trading-v3"
PRIMARY={"atr":"nova-atr-guarded-research.yml","evolution":"nova-evolution-guarded-research.yml"}
BACKUP="nova-sre-night-audit.yml"
def name(lane,day):
    if lane not in PRIMARY:raise ValueError("LANE")
    return f"nova-sre-{lane}-night-{day:%Y%m%d}"

def readonly(q):
    return isinstance(q,dict) and type(q.get("provider_calls")) is int and q["provider_calls"]==0 and q.get("orders_enabled") is False and q.get("signal_authorized",False) is False and q.get("db_write",False) is False

def receipt(lane,report,now):
    now=local(now)
    if lane not in PRIMARY or not readonly(report) or now.time()<time(20,30):return None
    stamp=report.get("sre",{})
    if not isinstance(stamp,dict) or stamp.get("mode")!="outcomes":return None
    try:checked=local(datetime.fromisoformat(stamp["checked_kst"]))
    except (ValueError,TypeError,KeyError):return None
    if checked.date()!=now.date() or checked.time()<time(20,30) or checked>now:return None
    state=report.get("state")
    if lane=="atr":
        rr=report.get("reports")
        if state!="OUTCOME_AUDIT" or not isinstance(rr,list) or len(rr)!=2:return None
        if not all(readonly(q) and q.get("state") in (allowed,"NO_OBSERVATION_BATCHES") for q,allowed in zip(rr,("ATR_OUTCOME_READ_ONLY","DOWN_ATR_OUTCOME_READ_ONLY"))):return None
        empty=all(q["state"]=="NO_OBSERVATION_BATCHES" for q in rr)
    else:
        if state not in ("EVOLUTION_OUTCOME_READ_ONLY","NO_OBSERVATION_BATCHES"):return None
        empty=state=="NO_OBSERVATION_BATCHES"
    return dict(version="SRE_NIGHT_V1",lane=lane,day=now.date().isoformat(),mode="outcomes",
        state="AUDIT_EMPTY" if empty else "AUDIT_READ_ONLY_COMPLETED",provider_calls=0,db_write=False,
        signal_authorized=False,orders_enabled=False,independent_observation_verified=False)

def receipt_status(lane,report,now,is_session):
    """Classify an eligible audit separately from a legitimate non-session."""
    if not is_session(local(now).date()):return "NON_SESSION",None
    q=receipt(lane,report,now)
    if q is not None:return q["state"],q
    state=report.get("state") if isinstance(report,dict) else None
    known=("OUTSIDE_AUDIT_WINDOW","SOURCE_NOT_READY","DISABLED","LANES_DISABLED")
    return (state if isinstance(state,str) and state in known else "AUDIT_RECEIPT_UNCONFIRMED"),None

def api_get(path,query,token):
    req=Request("https://api.github.com/repos/"+REPO+"/"+path+"?"+urlencode(query),
        headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"})
    with urlopen(req,timeout=12) as r:
        raw=r.read(4000001)
    if len(raw)>4000000:raise ValueError("API_RESPONSE_CAP")
    return json.loads(raw)

def complete_page(p,key):
    rows=p.get(key)
    if not isinstance(rows,list) or type(p.get("total_count")) is not int or len(rows)!=p["total_count"] or len(rows)>100:
        raise ValueError("INCOMPLETE_API_PAGE")
    return rows

def decide(lane,now,run_id,get,is_session):
    """Use trusted workflow metadata only. Lack of receipt is not proof of no execution."""
    now=local(now)
    if lane not in PRIMARY:raise ValueError("LANE")
    if not time(22,15)<=now.time()<time(23,45) or not is_session(now.date()):return "OUTSIDE_BACKUP_WINDOW"
    start=datetime.combine(now.date()-timedelta(days=1),time(),KST).astimezone(timezone.utc)
    created=">="+start.strftime("%Y-%m-%dT%H:%M:%SZ")
    target=name(lane,now.date())
    runs=[]
    for wf in (PRIMARY[lane],BACKUP):
        p=get("actions/workflows/"+wf+"/runs",dict(branch="main",created=created,per_page=100))
        for r in complete_page(p,"workflow_runs"):
            if type(r.get("id")) is not int or r.get("head_branch")!="main" or r.get("head_repository",{}).get("full_name")!=REPO:
                raise ValueError("RUN_IDENTITY")
            if r["id"]==run_id:
                if wf!=BACKUP:raise ValueError("SELF_IDENTITY")
                continue
            if r.get("event") not in ("schedule","workflow_dispatch","workflow_run"):raise ValueError("RUN_EVENT")
            if r.get("status")!="completed":return "ACTIVE_RUN_HOLD"
            runs.append(r["id"])
    for rid in runs:
        p=get(f"actions/runs/{rid}/artifacts",dict(per_page=100))
        if any(a.get("name")==target and a.get("expired") is False for a in complete_page(p,"artifacts")):
            return "AUDIT_RECEIPT_EXISTS"
    return "NO_RECEIPT_READ_ONLY_FALLBACK"

def output(**kw):
    with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as f:
        for k,v in kw.items():f.write(f"{k}={v}\n")

def main():
    p=argparse.ArgumentParser();p.add_argument("mode",choices=("guard","receipt"));p.add_argument("lane",choices=tuple(PRIMARY));p.add_argument("--report",type=Path);p.add_argument("--receipt",type=Path);a=p.parse_args()
    if os.getenv("GITHUB_REPOSITORY")!=REPO or os.getenv("GITHUB_REF")!="refs/heads/main":raise ValueError("REPO")
    now=datetime.now(KST)
    from nova_atr_reviewed_calendar import reviewed_sessions
    is_session=lambda day: day in reviewed_sessions(day-timedelta(days=7),day)
    if a.mode=="guard":
        if os.getenv("GITHUB_EVENT_NAME")!="schedule" or os.getenv("GITHUB_RUN_ATTEMPT")!="1":raise ValueError("BACKUP_EVENT")
        state=decide(a.lane,now,int(os.environ["GITHUB_RUN_ID"]),lambda path,query:api_get(path,query,os.environ["GH_TOKEN"]),is_session)
        print(json.dumps(dict(state=state,lane=a.lane,checked_kst=now.isoformat(),provider_calls=0,orders_enabled=False)))
        output(eligible="1" if state=="NO_RECEIPT_READ_ONLY_FALLBACK" else "0",day=now.date().isoformat())
        if state=="OUTSIDE_BACKUP_WINDOW" and is_session(now.date()):
            print("::error::Scheduled backup audit outside its reviewed time window")
            raise SystemExit(1)
        return
    if not a.report or not a.receipt:raise ValueError("RECEIPT_PATH")
    state,q=receipt_status(a.lane,json.loads(a.report.read_text()),now,is_session)
    print(json.dumps(dict(state=state,lane=a.lane,checked_kst=now.isoformat(),provider_calls=0,orders_enabled=False)))
    if q is None:
        output(ready="0")
        if state=="NON_SESSION":
            print("::notice::Reviewed non-session; no audit receipt expected")
            return
        print("::error::Trading-session audit not confirmed; no verified receipt")
        raise SystemExit(1)
    a.receipt.write_text(json.dumps(q,allow_nan=False))
    output(ready="1",name=name(a.lane,now.date()))

if __name__=="__main__":
    try:main()
    except Exception as exc:
        print(json.dumps(dict(state="SRE_AUDIT_GUARD_BLOCKED",error_type=type(exc).__name__,provider_calls=0,orders_enabled=False)))
        raise SystemExit(1) from None
