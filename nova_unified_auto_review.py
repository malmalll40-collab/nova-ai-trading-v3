"""Scheduled settled-day review. Never manufactures or backfills a capture."""
from datetime import datetime,date,timedelta
from pathlib import Path
import json,os
import nova_unified_forward_cloud as c
import nova_unified_signal_forward as f

def due(now):
    eligible,_=c.cr.analysis_publication(now)
    days=c.cr.EXPECTED
    expected=[d for i,d in enumerate(days) if d>=f.FIRST and i+5<len(days) and days[i+5] in eligible]
    if not expected:return None
    d=expected[-1]
    # Only the latest matured decision; missing older days are explicit in aggregation.
    return d,days[days.index(d)+1]

def capture_run(client,entry,now):
    e=date.fromisoformat(entry)
    start=datetime.combine(e,datetime.min.time(),f.KST)
    from datetime import timezone
    lo=start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    hi=(start+timedelta(days=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    from urllib.parse import urlencode
    path="/actions/workflows/nova-unified-forward.yml/runs?"+urlencode(dict(event="schedule",branch="main",status="success",created=lo+".."+hi,per_page=20))
    listing=client.get(path);runs=listing["workflow_runs"]
    f.need(listing["total_count"]==len(runs)<=20,"RUN_INVENTORY")
    found=[]
    for run in runs:
        if run["path"]!=c.WORKFLOW or run["run_attempt"]!=1:continue
        artifacts=client.get("/actions/runs/"+str(run["id"])+"/artifacts?per_page=100")
        a=artifacts["artifacts"]
        if not a:continue
        if not any(x["name"]=="unified-preopen-"+str(run["id"]) for x in a):continue
        _,_,_,created,_=c.metadata(run,artifacts,run["id"],now)
        sc=c.scope(created)
        f.need(sc is not None and sc[1]==entry,"CAPTURE_DATE")
        found.append(run["id"])
    f.need(len(found)<=1,"DUPLICATE_CAPTURE")
    return found[0] if found else None

def run(env,*,clock=lambda:datetime.now(f.KST),client=None,review=c.review):
    f.need(env.get("GITHUB_REPOSITORY")==c.REPO and env.get("GITHUB_REF")=="refs/heads/main" and env.get("GITHUB_RUN_ATTEMPT")=="1" and env.get("GITHUB_EVENT_NAME")=="schedule" and env.get("NOVA_UNIFIED_FORWARD_ENABLED")=="1","TRUSTED_SCHEDULE")
    c.check_head(env["NOVA_UNIFIED_FORWARD_REVIEWED_SHA"],env["GITHUB_SHA"])
    now=clock();target=due(now)
    if target is None:return dict(state="NO_MATURE_DAY",**c.SAFETY)
    client=client or c.GitHub(env["GH_TOKEN"])
    rid=capture_run(client,target[1],now)
    if rid is None:return dict(state="MISSING_PREOPEN_CAPTURE",decision_day=target[0],**c.SAFETY)
    q=review(env,rid,client=client,clock=clock)
    if q["state"]=="AUTHENTICATED_SINGLE_RECEIPT_RESEARCH_ONLY":
        f.need(q["decision_day"]==target[0],"DECISION_DAY")
        Path(env["RUNNER_TEMP"],"unified-daily-review.json").write_bytes(f.canonical(q))
    return q

if __name__=="__main__":
    try:
        q=run(os.environ)
        print("UNIFIED_AUTO_REVIEW",json.dumps(q,allow_nan=False),flush=True)
        if q["state"]=="MISSING_PREOPEN_CAPTURE":raise SystemExit(1)
    except Exception as exc:
        print("UNIFIED_AUTO_REVIEW_BLOCKED",json.dumps(dict(error_type=type(exc).__name__,**c.SAFETY)),flush=True)
        raise SystemExit(1) from None
