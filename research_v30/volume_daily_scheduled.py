"""Scheduled historical collection entrypoint. No signals, orders or auto-adoption.

Expected invocation: every day 06:15 Asia/Seoul (21:15 UTC preceding date).
Only explicitly supplied, independently reviewed session dates can be fetched.
Calendar config does not itself prove official exchange provenance.
"""
import json
import os
from datetime import date, datetime, timedelta
from research_v30.forward_krx_daily import KST
from research_v30.volume_daily_stage import stage

def run(now, env, worker=stage):
    def status(s, **kw):
        return dict(status=s,prospective_activation=False,orders_enabled=False,**kw)
    if env.get("NOVA_VOLUME_COLLECTION_ENABLED")!="1":
        return status("DISABLED")
    if now.tzinfo is None:
        return status("INVALID_CLOCK")
    now=now.astimezone(KST)
    if not (6<=now.hour<8):
        return status("OUTSIDE_COLLECTION_WINDOW")
    try:
        days=json.loads(env.get("NOVA_VOLUME_SESSION_DATES","[]"))
        if not isinstance(days,list) or not days or days!=sorted(set(days)):
            raise ValueError()
        if any(date.fromisoformat(d).isoformat()!=d or date.fromisoformat(d).weekday()>=5 for d in days):
            raise ValueError()
    except (TypeError,ValueError):
        return status("INVALID_SESSION_CALENDAR")
    day=(now.date()-timedelta(days=1)).isoformat()
    if day>days[-1]:
        return status("CALENDAR_EXPIRED",day=day)
    if day not in days:
        return status("SESSION_NOT_IN_REVIEWED_CALENDAR",day=day)
    dsn=env.get("NOVA_VOLUME_RESEARCH_DSN")
    key=env.get("NOVA_KRX_AUTH_KEY")
    if not dsn or not key:
        return status("NOT_CONFIGURED",day=day)
    try:
        from psycopg.conninfo import conninfo_to_dict
        if conninfo_to_dict(dsn).get("user")!="nova_volume_collector":
            return status("RESTRICTED_LOGIN_REQUIRED",day=day)
        result=worker(day.replace("-",""),dsn,key)
        # stage result contains counts/hash only; never pass credentials to output.
        safe={k:result[k] for k in ("stock_rows","index_rows","payload_sha256") if k in result}
        return status(result["status"],day=day,**safe)
    except Exception as exc:
        return status("BLOCKED_OR_UNCERTAIN",day=day,error_type=type(exc).__name__)

def main():
    r=run(datetime.now(KST),os.environ)
    print(json.dumps(r,ensure_ascii=False))
    ok={"DISABLED","OUTSIDE_COLLECTION_WINDOW","SESSION_NOT_IN_REVIEWED_CALENDAR","HISTORICAL_STAGE_COMMIT_READBACK_OK","EXISTING_SNAPSHOT_READBACK_OK"}
    return 0 if r["status"] in ok else 1

def self_test():
    now=datetime(2026,12,1,6,15,tzinfo=KST)
    calls=[]
    def worker(day,dsn,key):
        calls.append(day)
        return {"status":"HISTORICAL_STAGE_COMMIT_READBACK_OK","stock_rows":2,"index_rows":2}
    e={"NOVA_VOLUME_COLLECTION_ENABLED":"1","NOVA_VOLUME_SESSION_DATES":'["2026-11-30","2026-12-01"]',
       "NOVA_VOLUME_RESEARCH_DSN":"postgresql://nova_volume_collector:synthetic@example.neon.tech/nova_research?sslmode=require","NOVA_KRX_AUTH_KEY":"synthetic"}
    assert run(now,{},worker)["status"]=="DISABLED"
    assert run(now.replace(hour=10),e,worker)["status"]=="OUTSIDE_COLLECTION_WINDOW"
    assert run(now,dict(e,NOVA_VOLUME_SESSION_DATES='["2026-11-27"]'),worker)["status"]=="CALENDAR_EXPIRED"
    assert run(now,dict(e,NOVA_VOLUME_SESSION_DATES='["2026-11-27","2026-12-01"]'),worker)["status"]=="SESSION_NOT_IN_REVIEWED_CALENDAR"
    assert run(now,dict(e,NOVA_KRX_AUTH_KEY=""),worker)["status"]=="NOT_CONFIGURED"
    assert run(now,dict(e,NOVA_VOLUME_RESEARCH_DSN="postgresql://neondb_owner:synthetic@example.neon.tech/nova_research"),worker)["status"]=="RESTRICTED_LOGIN_REQUIRED"
    assert not calls
    r=run(now,e,worker)
    assert r["status"]=="HISTORICAL_STAGE_COMMIT_READBACK_OK" and calls==["20261130"] and not r["prospective_activation"]
    print("Scheduled entrypoint checks passed; no remote IO.")

if __name__=="__main__":
    import sys
    if sys.argv[1:]==["--self-test"]:
        self_test()
    elif len(sys.argv)==1:
        raise SystemExit(main())
    else:
        raise SystemExit("unexpected arguments")
