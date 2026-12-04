"""Read-only GitHub scheduler inventory. No KRX calls, DB access, writes or credentials in output."""
import argparse,json,os,urllib.request,urllib.parse
from datetime import datetime,timezone
REPO="malmalll40-collab/nova-ai-trading-v3"
REQUIRED=("nova-historical-collector.yml","nova-post-release-forward.yml")
def relevant(w):
    p=w.get("path","").rsplit("/",1)[-1].lower()
    name=w.get("name","").lower()
    return p in REQUIRED or "archive" in p or "daily archive" in name or "krx daily" in name or "krx-daily" in p
def summarize(w,runs):
    return dict(path=w["path"],name=w["name"],state=w["state"],scheduled_runs_returned=len(runs),
        last_runs=[{k:r.get(k) for k in ("id","status","conclusion","created_at","run_started_at","head_sha")} for r in runs[:8]])
def audit(get):
    workflows=[];seen=set()
    for page in range(1,11):
        items=get("actions/workflows",{"per_page":100,"page":page})["workflows"]
        for w in items:
            if w["id"] in seen:raise ValueError("pagination duplicate")
            seen.add(w["id"]);workflows.append(w)
        if len(items)<100:break
    else:raise ValueError("workflow list incomplete")
    selected=[w for w in workflows if relevant(w)]
    missing=[p for p in REQUIRED if not any(w["path"].endswith("/"+p) for w in selected)]
    report=[]
    for w in selected:
        rs=get("actions/workflows/"+str(int(w["id"]))+"/runs",{"event":"schedule","branch":"main","per_page":8})["workflow_runs"]
        if any(r.get("event")!="schedule" or r.get("head_branch")!="main" for r in rs):raise ValueError("unexpected event/branch")
        report.append(summarize(w,rs))
    return dict(status="SCHEDULER_INVENTORY_READ_ONLY",checked_at_utc=datetime.now(timezone.utc).isoformat(),
        workflows_total=len(workflows),required_missing=missing,workflows=report,
        note="No runs returned does not prove why schedule did not run. State and delivery metadata only; check collection ledgers separately. No KRX, DB, or order actions.")
def self_test():
    w=[dict(id=1,path=".github/workflows/"+REQUIRED[0],name="collector",state="active"),
       dict(id=2,path=".github/workflows/"+REQUIRED[1],name="observation",state="disabled_manually"),
       dict(id=3,path=".github/workflows/krx-daily-archive.yml",name="archive",state="active"),
       dict(id=4,path=".github/workflows/test.yml",name="test",state="active")]
    def get(path,params):
        if path=="actions/workflows":return dict(workflows=w)
        assert params["event"]=="schedule" and params["branch"]=="main"
        return dict(workflow_runs=[] if "/2/" in path else [dict(id=4,event="schedule",head_branch="main",status="completed",conclusion="failure",secret="never output")])
    a=audit(get)
    assert len(a["workflows"])==3 and not a["required_missing"]
    assert a["workflows"][1]["state"]=="disabled_manually" and a["workflows"][1]["scheduled_runs_returned"]==0
    assert "secret" not in json.dumps(a)
    print("SCHEDULER_INVENTORY_SYNTHETIC_OK")
def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:return self_test()
    try:
        if os.environ.get("GITHUB_REPOSITORY")!=REPO:raise ValueError("repository mismatch")
        token=os.environ["GITHUB_TOKEN"]
        def get(path,params):
            url="https://api.github.com/repos/"+REPO+"/"+path+"?"+urllib.parse.urlencode(params)
            req=urllib.request.Request(url,headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"NOVA-scheduler-audit"})
            with urllib.request.urlopen(req,timeout=20) as res:return json.load(res)
        print(json.dumps(audit(get),ensure_ascii=False))
    except Exception as e:
        print(json.dumps(dict(status="SCHEDULER_INVENTORY_BLOCKED",error_type=type(e).__name__)))
        raise SystemExit(1) from None
if __name__=="__main__":main()
