"""Append-only authenticated daily aggregate archive. No raw candidates or secrets."""
from datetime import date,datetime
import hashlib,json,os,re
import nova_unified_forward_cloud as c
import nova_unified_multiday_review as m
import nova_unified_signal_forward as f

TABLE="nova_unified_forward_v1.daily_review"
ROLE="nova_unified_forward_writer"
MAX_ROWS=260
MAX_BYTES=8192
COLS="decision_day,policy_sha256,capture_run_id,review_artifact_id,reviewed_at,digest,body,stored_at"
INSERT_COLS=["body","capture_run_id","decision_day","digest","policy_sha256","review_artifact_id","reviewed_at"]
PERMISSIONS="""
SELECT r.rolcanlogin AND NOT(r.rolinherit OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls)
 AND NOT EXISTS(SELECT 1 FROM pg_auth_members WHERE member=r.oid)
 AND has_schema_privilege(current_user,'nova_unified_forward_v1','USAGE')
 AND NOT has_schema_privilege(current_user,'nova_unified_forward_v1','CREATE')
 AND has_table_privilege(current_user,'nova_unified_forward_v1.daily_review','SELECT')
 AND NOT has_any_column_privilege(current_user,'nova_unified_forward_v1.daily_review','UPDATE')
 AND NOT has_table_privilege(current_user,'nova_unified_forward_v1.daily_review','DELETE,TRUNCATE,TRIGGER,REFERENCES')
 AND NOT has_any_column_privilege(current_user,'nova_unified_forward_v1.daily_review','REFERENCES')
 AND (SELECT array_agg(a.attname::text ORDER BY a.attname::text)
      FROM pg_attribute a WHERE a.attrelid='nova_unified_forward_v1.daily_review'::regclass
      AND a.attnum>0 AND NOT a.attisdropped
      AND has_column_privilege(current_user,a.attrelid,a.attnum,'INSERT'))=%s::text[]
 AND NOT EXISTS(SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
   WHERE n.nspname NOT IN ('pg_catalog','information_schema','nova_unified_forward_v1')
   AND left(n.nspname,8)<>'pg_toast' AND c.relkind IN ('r','p','v','m','f')
   AND (has_table_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES')
   OR has_any_column_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,REFERENCES')))
 FROM pg_roles r WHERE r.rolname=current_user
"""

def need(ok,msg):f.need(ok,msg)

def days_config():
    end=date.fromisoformat(c.cr.EXPECTED[-1])
    days=[d.strftime("%Y%m%d") for d in c.reviewed_sessions(date.fromisoformat(f.FIRST),end)]
    need(days==[d for d in c.cr.EXPECTED if d>=f.FIRST],"CALENDAR")
    return days

def hexstr(x,n):
    return isinstance(x,str) and re.fullmatch("[0-9a-f]{"+str(n)+"}",x) is not None

def pack(q,meta,days):
    need(set(q)=={"state","receipt_verified","run_id","decision_day","entry_day","exit_day","policy_sha256","capture_artifact_id","capture_artifact_sha256","results","independent_performance_verified",*c.SAFETY},"REPORT_SCHEMA")
    m.validate_daily(q,days)
    need(set(meta)=={"review_artifact_id","review_run_id","review_artifact_sha256","reviewed_at","head_sha","reviewed_pin"},"METADATA")
    for k in ("review_artifact_id","review_run_id"):
        need(type(meta[k]) is int and meta[k]>0,"ARTIFACT_ID")
    need(hexstr(meta["review_artifact_sha256"],64) and hexstr(meta["head_sha"],40) and hexstr(meta["reviewed_pin"],40),"HASH")
    stamp=datetime.fromisoformat(meta["reviewed_at"]);need(stamp.tzinfo is not None and stamp.astimezone(f.KST).strftime("%Y%m%d")>=q["exit_day"],"REVIEW_TIME")
    body=f.canonical(dict(version=1,kind="AUTHENTICATED_AT_ARCHIVAL",metadata=meta,report=q))
    need(0<len(body)<=MAX_BYTES,"BODY_CAP")
    return (date.fromisoformat(q["decision_day"]),q["policy_sha256"],q["run_id"],meta["review_artifact_id"],stamp,hashlib.sha256(body).hexdigest(),body)

def decode(row,days,now):
    d,policy,cap,aid,stamp,dg,body,stored=row
    body=bytes(body)
    need(len(body)<=MAX_BYTES and hashlib.sha256(body).hexdigest()==dg,"BODY_HASH")
    q=json.loads(body)
    need(set(q)=={"version","kind","metadata","report"} and q["version"]==1 and q["kind"]=="AUTHENTICATED_AT_ARCHIVAL","ENVELOPE")
    need(pack(q["report"],q["metadata"],days)==(d,policy,cap,aid,stamp,dg,body),"READBACK")
    need(stamp.tzinfo is not None and stored.tzinfo is not None and stamp<=stored<=now,"STORED_TIME")
    return q

def connection(dsn):
    import psycopg
    from psycopg.conninfo import conninfo_to_dict
    p=conninfo_to_dict(dsn)
    need(p.get("dbname")=="nova_research" and p.get("user")==ROLE and bool(p.get("password")) and p.get("host","").endswith(".neon.tech") and "," not in p.get("host","") and not p.get("hostaddr") and p.get("sslmode") in ("require","verify-ca","verify-full"),"WRITER_CONFIG")
    return psycopg.connect(dsn,connect_timeout=8)

def identity(db,readonly):
    if readonly:db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    db.execute("SET LOCAL statement_timeout='8s'")
    db.execute("SET LOCAL lock_timeout='2s'")
    need(db.execute("SELECT current_database(),current_user").fetchone()==("nova_research",ROLE),"IDENTITY")
    need(db.execute(PERMISSIONS,(INSERT_COLS,)).fetchone()==(True,),"PERMISSIONS")

def authenticate(env,artifact_id,days,now,client):
    # No caller-supplied report or claimed provenance enters the writer.
    need(type(artifact_id) is int and artifact_id>0,"ARTIFACT_ID")
    # Direct authenticated lookup avoids the 100-artifact inventory cap.
    a=client.get("/actions/artifacts/"+str(artifact_id))
    need(a["id"]==artifact_id and a["name"]==m.NAME and a["expired"] is False,"ARTIFACT_NOT_FOUND")
    pin=env["NOVA_UNIFIED_FORWARD_REVIEWED_SHA"]
    q=m.artifact(client,a,now,pin)
    eligible,_=c.cr.analysis_publication(now)
    need(q["exit_day"] in eligible,"MATURITY")
    meta=dict(review_artifact_id=a["id"],review_run_id=a["workflow_run"]["id"],review_artifact_sha256=a["digest"][7:],reviewed_at=c.utc(a["created_at"]).isoformat(),head_sha=a["workflow_run"]["head_sha"],reviewed_pin=pin)
    return pack(q,meta,days)

def store(dsn,args,days,connect=connection):
    with connect(dsn) as db:
        identity(db,False)
        now=db.execute("SELECT clock_timestamp()").fetchone()[0]
        need(db.execute("SELECT pg_try_advisory_xact_lock(601576487)").fetchone()==(True,),"ARCHIVE_BUSY")
        old=db.execute(f"SELECT {COLS} FROM {TABLE} WHERE decision_day=%s",(args[0],)).fetchone()
        if old:
            prior=decode(old,days,now)
            incoming=json.loads(args[6])
            need(prior["report"]==incoming["report"],"CONFLICTING_DAY")
        else:
            db.execute(f"INSERT INTO {TABLE}(decision_day,policy_sha256,capture_run_id,review_artifact_id,reviewed_at,digest,body) VALUES(%s,%s,%s,%s,%s,%s,%s)",args)
    with connect(dsn) as db:
        identity(db,True)
        row=db.execute(f"SELECT {COLS} FROM {TABLE} WHERE decision_day=%s",(args[0],)).fetchone()
        need(row is not None,"MISSING_READBACK")
        q=decode(row,days,db.execute("SELECT clock_timestamp()").fetchone()[0])
        need(q["report"]==json.loads(args[6])["report"],"READBACK_CONFLICT")
    return not bool(old)

def read(dsn,days,connect=connection,expected_pin=None):
    with connect(dsn) as db:
        identity(db,True)
        now=db.execute("SELECT clock_timestamp()").fetchone()[0]
        rows=db.execute(f"SELECT {COLS} FROM {TABLE} ORDER BY decision_day LIMIT 261").fetchall()
        need(len(rows)<=MAX_ROWS,"ROW_CAP")
        envelopes=[decode(r,days,now) for r in rows]
        if expected_pin is not None:
            need(all(q["metadata"]["reviewed_pin"]==expected_pin for q in envelopes),"ARCHIVE_PIN")
        return [q["report"] for q in envelopes]

def aggregate_stored(dsn,days,pin,now):
    eligible,_=c.cr.analysis_publication(now)
    expected=[d for i,d in enumerate(days) if i+5<len(days) and days[i+5] in eligible]
    extension=now.date()>date.fromisoformat(days[-1]) or any(d in eligible for d in days[-5:])
    result=m.aggregate(read(dsn,days,expected_pin=pin),days,expected,calendar_extension_required=extension)
    result.update(archive_integrity_verified=True,provenance_authenticated_at_archival=True,external_provenance_reverified_now=False)
    return result

def run(env,mode,artifact_id=0):
    need(env.get("GITHUB_REPOSITORY")==c.REPO and env.get("GITHUB_REF")=="refs/heads/main" and env.get("GITHUB_RUN_ATTEMPT")=="1" and env.get("GITHUB_EVENT_NAME")==("workflow_run" if mode=="auto" else "workflow_dispatch"),"TRUSTED_MAIN")
    need(mode=="preflight" or (env.get("NOVA_UNIFIED_FORWARD_ENABLED")=="1" and env.get("NOVA_UNIFIED_ARCHIVE_ENABLED")=="1"),"DISABLED")
    c.check_head(env["NOVA_UNIFIED_FORWARD_REVIEWED_SHA"],env["GITHUB_SHA"])
    days=days_config();dsn=env["NOVA_UNIFIED_ARCHIVE_WRITER_DSN"];now=datetime.now(f.KST)
    if mode=="preflight":
        rows=read(dsn,days,expected_pin=env["NOVA_UNIFIED_FORWARD_REVIEWED_SHA"])
        return dict(state="ARCHIVE_READ_ONLY_PREFLIGHT_OK",rows=len(rows),db_write=False,signal_authorized=False,orders_enabled=False,adoption="HOLD")
    if mode=="auto":
        # The completion event is a locator, never proof. Verify through the API.
        from pathlib import Path
        event=json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text())
        rid=event["workflow_run"]["id"]
        need(type(rid) is int and rid>0,"REVIEW_RUN_ID")
        client=c.GitHub(env["GH_TOKEN"])
        run=client.get("/actions/runs/"+str(rid))
        need(run["id"]==rid and run["path"]==c.WORKFLOW and run["repository"]["id"]==run["head_repository"]["id"]==c.REPO_ID and run["head_branch"]=="main" and run["run_attempt"]==1 and run["status"]=="completed" and run["conclusion"]=="success" and run["event"] in ("schedule","workflow_dispatch"),"REVIEW_RUN")
        c.check_head(env["NOVA_UNIFIED_FORWARD_REVIEWED_SHA"],run["head_sha"])
        listing=client.get("/actions/runs/"+str(rid)+"/artifacts?per_page=100")
        need(listing["total_count"]==len(listing["artifacts"])<=1,"REVIEW_INVENTORY")
        matches=[x for x in listing["artifacts"] if x["name"]==m.NAME]
        if not matches:return dict(state="NO_DAILY_REVIEW_TO_ARCHIVE",**c.SAFETY)
        need(len(matches)==1 and matches[0]["expired"] is False,"REVIEW_ARTIFACT")
        args=authenticate(env,matches[0]["id"],days,now,client)
        wrote=store(dsn,args,days)
        result=aggregate_stored(dsn,days,env["NOVA_UNIFIED_FORWARD_REVIEWED_SHA"],now)
        return dict(state="AUTO_ARCHIVE_READBACK_VERIFIED",db_write=wrote,adoption="HOLD",signal_authorized=False,orders_enabled=False,multiday=result)
    if mode=="archive":
        need(type(artifact_id) is int and artifact_id>0,"ARTIFACT_ID")
        args=authenticate(env,artifact_id,days,now,c.GitHub(env["GH_TOKEN"]))
        wrote=store(dsn,args,days)
        return dict(state="ARCHIVE_READBACK_VERIFIED",db_write=wrote,adoption="HOLD",signal_authorized=False,orders_enabled=False)
    need(mode=="aggregate","MODE")
    return aggregate_stored(dsn,days,env["NOVA_UNIFIED_FORWARD_REVIEWED_SHA"],now)

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("mode",choices=("preflight","archive","aggregate","auto"));p.add_argument("--artifact-id",type=int,default=0);a=p.parse_args()
    try:print("UNIFIED_ARCHIVE_STATUS",json.dumps(run(os.environ,a.mode,a.artifact_id),allow_nan=False),flush=True)
    except Exception as e:
        print("UNIFIED_ARCHIVE_BLOCKED",json.dumps(dict(error_type=type(e).__name__,db_write=None if a.mode in ("archive","auto") else False,signal_authorized=False,orders_enabled=False,adoption="HOLD")),flush=True)
        raise SystemExit(1) from None
