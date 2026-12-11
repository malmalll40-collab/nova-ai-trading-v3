"""Read authenticated daily aggregate artifacts, never arbitrary uploaded reports."""
import hashlib,io,json,math,os,re,zipfile
from datetime import date,datetime,timedelta
from collections import defaultdict
from pathlib import Path
import nova_unified_forward_cloud as cloud
import nova_unified_signal_forward as f

NAME="unified-daily-review"
MEMBER=NAME+".json"
ARMS=tuple(r+"_"+a for r in f.RULES for a in ("baseline","candidate"))
MAX_REPORTS=100
def need(ok,msg):f.need(ok,msg)

def validate_daily(q,days):
    need(q["state"]=="AUTHENTICATED_SINGLE_RECEIPT_RESEARCH_ONLY" and q["receipt_verified"] is True and q["policy_sha256"]==f.digest(f.POLICY),"DAILY_POLICY")
    need(all(q[k]==v for k,v in cloud.SAFETY.items()) and q["independent_performance_verified"] is False,"SAFETY")
    d=q["decision_day"];need(d in days and d>=f.FIRST,"DECISION")
    i=days.index(d);need(i+5<len(days) and q["entry_day"]==days[i+1] and q["exit_day"]==days[i+5],"HORIZON")
    need(type(q["run_id"]) is int and q["run_id"]>0 and type(q["capture_artifact_id"]) is int and q["capture_artifact_id"]>0 and re.fullmatch("[0-9a-f]{64}",q["capture_artifact_sha256"]) is not None,"CAPTURE_ID")
    need(set(q["results"])==set(ARMS),"ARMS")
    for x in q["results"].values():
        need(set(x)=={"signals","known","unknown","clean","adverse5","stress_mean","conservative"},"SCHEMA")
        n,k,u=(x[t] for t in ("signals","known","unknown"))
        need(all(type(x[t]) is int and 0<=x[t]<=400 for t in ("signals","known","unknown","clean","adverse5")) and n==k+u and x["clean"]+x["adverse5"]<=k,"COUNTS")
        mean=x["stress_mean"];pen=x["conservative"]
        need((mean is None)==(k==0) and (pen is None)==(n==0),"EMPTY")
        need(mean is None or (type(mean) in (int,float) and math.isfinite(mean) and mean>=-100),"MEAN")
        need(pen is None or (type(pen) in (int,float) and math.isfinite(pen) and abs(pen-((mean or 0)*k-100*u)/n)<1e-8),"PENALTY")
    active=0
    for rule in f.RULES:
        a,b=(q["results"][rule+"_"+x] for x in ("candidate","baseline"))
        need(all(a[k]<=b[k] for k in ("signals","known","unknown","clean","adverse5")),"SUBSET")
        active+=int(b["signals"]>0)
    need(active<=1,"REGIME")
    return q

def pooled(rows):
    n=sum(x["signals"] for x in rows);k=sum(x["known"] for x in rows);u=n-k
    total=sum((x["stress_mean"] or 0)*x["known"] for x in rows)
    return dict(signals=n,known=k,unknown=u,known_days=sum(x["known"]>0 for x in rows),
        coverage=k/n if n else None,clean_pct=100*sum(x["clean"] for x in rows)/k if k else None,
        adverse5_pct=100*sum(x["adverse5"] for x in rows)/k if k else None,
        stress_mean=total/k if k else None,conservative=(total-100*u)/n if n else None)

def aggregate(reports,days,expected,*,calendar_extension_required=False):
    f.calendar(days);need(expected==sorted(set(expected)) and all(d in days and d>=f.FIRST and days.index(d)+5<len(days) for d in expected),"EXPECTED")
    by_day={};run_ids=set();artifact_ids=set()
    for report in reports:
        q=validate_daily(report,days);d=q["decision_day"]
        need(d in expected,"UNEXPECTED_DAY")
        if d in by_day:
            need(q==by_day[d],"CONFLICTING_DAY")
            continue
        need(q["run_id"] not in run_ids and q["capture_artifact_id"] not in artifact_ids,"DUPLICATE_SOURCE")
        by_day[d]=q;run_ids.add(q["run_id"]);artifact_ids.add(q["capture_artifact_id"])
    missing=sorted(set(expected)-set(by_day));out={}
    for rule in f.RULES:
        # Compare on exactly the candidate's signal days, not on unrelated no-signal days.
        daily=[q["results"] for q in by_day.values() if q["results"][rule+"_candidate"]["signals"]>0]
        a=pooled([x[rule+"_candidate"] for x in daily]);b=pooled([x[rule+"_baseline"] for x in daily])
        reasons=[]
        if missing:reasons.append("MISSING_MATURE_DAYS")
        if calendar_extension_required:reasons.append("CALENDAR_EXTENSION_REQUIRED")
        for label,v in (("CANDIDATE",a),("BASELINE",b)):
            if v["known"]<f.POLICY["min_known"] or v["known_days"]<f.POLICY["min_days"]:reasons.append(label+"_INSUFFICIENT_SAMPLE")
            if v["coverage"] is None or v["coverage"]<f.POLICY["min_coverage"]:reasons.append(label+"_INSUFFICIENT_COVERAGE")
        if a["conservative"] is None or b["conservative"] is None or a["conservative"]<=max(0,b["conservative"]):reasons.append("RETURN_GATE")
        if a["clean_pct"] is None or b["clean_pct"] is None or a["clean_pct"]<=b["clean_pct"]:reasons.append("PRECISION_GATE")
        if a["adverse5_pct"] is None or b["adverse5_pct"] is None or a["adverse5_pct"]>b["adverse5_pct"]:reasons.append("ADVERSE_GATE")
        out[rule]=dict(state="REVIEW_READY_NOT_PROMOTION" if not reasons else "HOLD",reasons=reasons,candidate=a,baseline=b)
    return dict(state="MULTIDAY_RESEARCH_ONLY",policy_sha256=f.digest(f.POLICY),expected=expected,verified=sorted(by_day),missing=missing,results=out,overlapping_opportunities=True,independent_performance_verified=False,**cloud.SAFETY)

def artifact(client,a,now,pin):
    # Verify the successful main-branch review workflow; it itself
    # verified capture HMAC and source-prefix before emitting this aggregate.
    rid=a["workflow_run"]["id"];run=client.get("/actions/runs/"+str(rid))
    need(run["id"]==rid and run["path"]==cloud.WORKFLOW and run["event"] in ("workflow_dispatch","schedule") and run["head_branch"]=="main" and run["run_attempt"]==1 and run["status"]=="completed" and run["conclusion"]=="success","REVIEW_RUN")
    need(run["repository"]["id"]==run["head_repository"]["id"]==cloud.REPO_ID,"REVIEW_ORIGIN")
    link=a["workflow_run"];need(link["repository_id"]==link["head_repository_id"]==cloud.REPO_ID and link["head_branch"]=="main" and link["head_sha"]==run["head_sha"],"ARTIFACT_ORIGIN")
    cloud.check_head(pin,run["head_sha"])
    created=cloud.utc(a["created_at"]);need(cloud.utc(run["run_started_at"])<=created<=cloud.utc(run["updated_at"])<=now,"REVIEW_TIME")
    need(a["name"]==NAME and a["expired"] is False and type(a["id"]) is int and a["id"]>0 and type(a["size_in_bytes"]) is int and 0<a["size_in_bytes"]<=cloud.MAX_ZIP,"REVIEW_ARTIFACT")
    dg=a["digest"];need(isinstance(dg,str) and re.fullmatch("sha256:[0-9a-f]{64}",dg) is not None,"DIGEST")
    data=client.download(a["id"]);need(len(data)==a["size_in_bytes"] and hashlib.sha256(data).hexdigest()==dg[7:],"ZIP_HASH")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos=z.infolist();need(len(infos)==1 and infos[0].filename==MEMBER and 0<infos[0].file_size<=cloud.MAX_BODY and not infos[0].flag_bits&1,"ZIP_MEMBER")
        raw=z.read(infos[0])
    q=json.loads(raw);need(f.canonical(q)==raw,"CANONICAL")
    cap=q["run_id"];i=cloud.metadata(client.get("/actions/runs/"+str(cap)),client.get("/actions/runs/"+str(cap)+"/artifacts?per_page=100"),cap,now)
    need(i[0]==q["capture_artifact_id"] and i[2]==q["capture_artifact_sha256"] and i[3]<created,"CAPTURE_BINDING")
    cloud.check_head(pin,i[4])
    return q

def run(env):
    now=datetime.now(f.KST)
    need(env.get("GITHUB_REPOSITORY")==cloud.REPO and env.get("GITHUB_REF")=="refs/heads/main" and env.get("GITHUB_RUN_ATTEMPT")=="1" and env.get("GITHUB_EVENT_NAME")=="workflow_dispatch" and env.get("NOVA_UNIFIED_FORWARD_ENABLED")=="1","TRUSTED_MAIN")
    pin=env["NOVA_UNIFIED_FORWARD_REVIEWED_SHA"];cloud.check_head(pin,env["GITHUB_SHA"])
    client=cloud.GitHub(env["GH_TOKEN"])
    listing=client.get("/actions/artifacts?name="+NAME+"&per_page=100")
    need(listing["total_count"]==len(listing["artifacts"])<=MAX_REPORTS,"REPORT_INVENTORY_CAP")
    # Expired artifacts are not silently interpreted as zero signals.
    reports=[artifact(client,a,now,pin) for a in listing["artifacts"] if not a["expired"]]
    end=date.fromisoformat(cloud.cr.EXPECTED[-1])
    days=[d.strftime("%Y%m%d") for d in cloud.reviewed_sessions(date.fromisoformat(f.FIRST),end)]
    need(days==[d for d in cloud.cr.EXPECTED if d>=f.FIRST],"REVIEWED_CALENDAR")
    eligible,_=cloud.cr.analysis_publication(now)
    expected=[d for i,d in enumerate(days) if i+5<len(days) and days[i+5] in eligible]
    extension=now.date()>end or any(d in eligible for d in days[-5:])
    return aggregate(reports,days,expected,calendar_extension_required=extension)

if __name__=="__main__":
    try:
        q=run(os.environ)
        print("UNIFIED_MULTIDAY_STATUS",json.dumps(q,allow_nan=False),flush=True)
    except Exception as exc:
        print("UNIFIED_MULTIDAY_BLOCKED",json.dumps(dict(error_type=type(exc).__name__,**cloud.SAFETY)),flush=True)
        raise SystemExit(1) from None
