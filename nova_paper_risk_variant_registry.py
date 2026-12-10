"""Separate append-only risk variant registry; fresh verified archive audit only.

Disabled by default. No uploaded JSON, provider calls, production mutation
or automatic adoption. Explicit owner-reviewed schema and credential needed.
"""
import hashlib,json,os
from krx_publication import local
from nova_paper_cloud_ledger import require
from nova_atr_reviewed_calendar import reviewed_sessions
from nova_atr_forward_source import FIRST
import nova_paper_risk_variant_research as risk
import nova_paper_risk_variant_future as future

TABLE="nova_paper_risk_variant_v1.freezes"
KEY="NOVA_PAPER_RISK_VARIANT_WRITER_DSN"
FLAG="NOVA_PAPER_RISK_VARIANT_REGISTRY_ENABLED"
LIMIT=16
MAX_BYTES=262144
LOCK=601576249
COLUMNS="policy_sha256,variant,freeze_sha256,frozen_at,digest,packed,stored_at"
PERMISSIONS="""
SELECT current_database()='nova_research'
 AND current_user='nova_paper_risk_variant_writer'
 AND r.rolcanlogin AND NOT(r.rolinherit OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls)
 AND NOT EXISTS(SELECT 1 FROM pg_auth_members WHERE member=r.oid)
 AND has_schema_privilege(current_user,'nova_paper_risk_variant_v1','USAGE')
 AND NOT has_schema_privilege(current_user,'nova_paper_risk_variant_v1','CREATE')
 AND has_table_privilege(current_user,'nova_paper_risk_variant_v1.freezes','SELECT')
 AND NOT has_any_column_privilege(current_user,'nova_paper_risk_variant_v1.freezes','UPDATE')
 AND NOT has_table_privilege(current_user,'nova_paper_risk_variant_v1.freezes','DELETE,TRUNCATE,TRIGGER')
 AND (SELECT array_agg(a.attname::text ORDER BY a.attname::text) FROM pg_attribute a
 WHERE a.attrelid='nova_paper_risk_variant_v1.freezes'::regclass AND a.attnum>0 AND NOT a.attisdropped
 AND has_column_privilege(current_user,a.attrelid,a.attnum,'INSERT'))
 = ARRAY['digest','freeze_sha256','frozen_at','packed','policy_sha256','variant']::text[]
 AND (SELECT count(*)=0 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
 WHERE c.relkind IN ('r','p','v','m') AND n.nspname NOT IN ('pg_catalog','information_schema','nova_paper_risk_variant_v1')
 AND n.nspname NOT LIKE 'pg_toast%'
 AND (has_table_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER')
 OR has_any_column_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,REFERENCES')))
 FROM pg_roles r WHERE r.rolname=current_user
"""
def result(state,**extra):
    return dict(state=state,virtual_only=True,orders_enabled=False,signal_authorized=False,
        auto_apply=False,adoption="HOLD",production_mutation=False,provider_calls=0,
        independent_performance_verified=False,**extra)

def config(dsn):
    from psycopg.conninfo import conninfo_to_dict
    p=conninfo_to_dict(dsn)
    require(p.get("dbname")=="nova_research" and p.get("user")=="nova_paper_risk_variant_writer"
        and p.get("sslmode") in ("require","verify-ca","verify-full") and bool(p.get("host"))
        and bool(p.get("password")),"REGISTRY_CONFIG")

def pack(discovery,name,now,sessions):
    frozen=future.freeze(discovery,name,now,sessions)
    raw=json.dumps(dict(freeze=frozen,discovery=discovery),sort_keys=True,
        separators=(",",":"),allow_nan=False).encode()
    require(0<len(raw)<=MAX_BYTES,"SIZE")
    return future.POLICY_SHA,name,frozen["freeze_sha256"],local(now),hashlib.sha256(raw).hexdigest(),raw

def decode(row,now,sessions):
    policy,name,fh,ftime,h,packed,stime=row
    raw=bytes(packed);ftime=local(ftime);stime=local(stime)
    require(0<len(raw)<=MAX_BYTES and hashlib.sha256(raw).hexdigest()==h,"DIGEST")
    require(ftime<=stime<=local(now) and (stime-ftime).total_seconds()<=10
        and stime.date()==ftime.date(),"CLOCK")
    q=json.loads(raw)
    require(set(q)=={"freeze","discovery"},"PAYLOAD")
    historical=[d for d in sessions if d<=ftime.date()]
    require(pack(q["discovery"],name,ftime,historical)==(policy,name,fh,ftime,h,raw),"RECOMPUTE")
    require(q["freeze"]==future.freeze(q["discovery"],name,ftime,historical),"FREEZE")
    return q

def rows(db):
    q=db.execute(f"SELECT {COLUMNS} FROM {TABLE} ORDER BY policy_sha256,variant LIMIT 17").fetchall()
    require(len(q)<=LIMIT,"REGISTRY_CAP")
    return q

def sync(source,depth,registry,*,register=False,connect=None):
    config(registry)
    latest=risk.audit.run(source,depth,evaluator=risk.evaluate)
    require(latest.get("policy_sha256")==risk.POLICY_SHA,"SOURCE_BLOCKED")
    if connect is None:
        from psycopg import connect
    added=[]
    with connect(registry,connect_timeout=5) as db:
        if not register:db.execute("SET TRANSACTION READ ONLY")
        db.execute("SET LOCAL statement_timeout='5s'")
        db.execute("SET LOCAL lock_timeout='2s'")
        require(db.execute(PERMISSIONS).fetchone()==(True,),"SCOPE")
        if register:require(db.execute("SELECT pg_try_advisory_xact_lock(%s)",(LOCK,)).fetchone()==(True,),"BUSY")
        now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        checked_day=now.date()
        ds=list(reviewed_sessions(FIRST,checked_day))
        existing=rows(db)
        current={}
        for row in existing:
            if row[0]==future.POLICY_SHA:current[row[1]]=decode(row,now,ds)
        if register and latest.get("state")=="VARIANT_DISCOVERY_REVIEW_ONLY":
            future.validate(latest,now,ds)
            for p in latest["proposals"]:
                name=p["variant"]
                require(name in risk.VARIANTS,"VARIANT")
                if name in current:continue
                now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
                require(now.date()==checked_day,"CLOCK")
                args=pack(latest,name,now,ds)
                db.execute(f"INSERT INTO {TABLE}(policy_sha256,variant,freeze_sha256,frozen_at,digest,packed) VALUES(%s,%s,%s,%s,%s,%s)",args)
                current[name]=True;added.append(args[2])
    with connect(registry,connect_timeout=5) as db:
        db.execute("SET TRANSACTION READ ONLY")
        db.execute("SET LOCAL statement_timeout='5s'")
        require(db.execute(PERMISSIONS).fetchone()==(True,),"SCOPE")
        now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        ds=list(reviewed_sessions(FIRST,now.date()))
        current=[row for row in rows(db) if row[0]==future.POLICY_SHA]
        require(set(added)<={row[2] for row in current},"READBACK")
        reviews=[]
        for row in current:
            q=decode(row,now,ds)
            review=future.safe_review(q["freeze"],q["discovery"],latest,ds,now)
            reviews.append(dict(variant=row[1],freeze_sha256=row[2],stored_at=local(row[-1]).isoformat(),
                registry_readback_verified=True,review=review))
    return result("VARIANT_REGISTRY_REVIEW_ONLY",db_write=bool(added),registered=len(added),
        registered_total=len(current),source_state=latest["state"],reviews=reviews)

def guarded(env=None):
    env=os.environ if env is None else env
    flag=env.get(FLAG,"0")
    if flag=="0":return result("VARIANT_REGISTRY_DISABLED",db_write=False)
    require(flag=="1","FLAG")
    args=[env.get(k,"").strip() for k in ("NOVA_ATR_SOURCE_READ_DSN","NOVA_PAPER_DEPTH_WRITER_DSN",KEY)]
    require(all(args),"CONFIGURATION")
    return sync(*args,register=True)

if __name__=="__main__":
    try:print(json.dumps(guarded(),allow_nan=False),flush=True)
    except Exception as exc:
        print(json.dumps(result("VARIANT_REGISTRY_BLOCKED_OR_UNCERTAIN",error_type=type(exc).__name__)),flush=True)
        raise SystemExit(1) from None
