"""Durable challenger freeze registry. Fresh read-only depth audit is the only
runtime input; no uploaded reports, broker actions or production promotion.
Explicit operator configuration only; separate narrowly scoped registry role.
"""
import hashlib,json,os
from datetime import datetime
from krx_publication import local
from nova_paper_cloud_ledger import require
import nova_paper_depth_outcomes as audit
import nova_paper_self_evolution_feedback as fb
import nova_paper_challenger_validation as validation

TABLE="nova_paper_challenger_v1.freezes"
KEY="NOVA_PAPER_CHALLENGER_WRITER_DSN"
FLAG="NOVA_PAPER_CHALLENGER_REGISTRY_ENABLED"
LIMIT=16
MAX_BYTES=262144
LOCK=601576249
PERMISSIONS="""
SELECT current_database()='nova_research'
 AND current_user='nova_paper_challenger_writer'
 AND r.rolcanlogin AND NOT (r.rolinherit OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls)
 AND NOT EXISTS(SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid)
 AND has_schema_privilege(current_user,'nova_paper_challenger_v1','USAGE')
 AND NOT has_schema_privilege(current_user,'nova_paper_challenger_v1','CREATE')
 AND has_table_privilege(current_user,'nova_paper_challenger_v1.freezes','SELECT')
 AND NOT has_any_column_privilege(current_user,'nova_paper_challenger_v1.freezes','UPDATE')
 AND NOT has_table_privilege(current_user,'nova_paper_challenger_v1.freezes','DELETE,TRUNCATE,TRIGGER')
 AND (SELECT array_agg(a.attname::text ORDER BY a.attname::text)
      FROM pg_attribute a WHERE a.attrelid='nova_paper_challenger_v1.freezes'::regclass
      AND a.attnum>0 AND NOT a.attisdropped
      AND has_column_privilege(current_user,a.attrelid,a.attnum,'INSERT'))
      = ARRAY['challenger','digest','freeze_sha256','frozen_at','packed','policy_sha256']::text[]
 AND (SELECT count(*)=4 AND bool_and(
       NOT has_schema_privilege(current_user,n.oid,'USAGE,CREATE')
       AND NOT has_table_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER')
       AND NOT has_any_column_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,REFERENCES'))
      FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE c.relkind='r' AND (n.nspname,c.relname) IN
       (('nova_paper_depth_v1','entry_evidence'),('nova_evolution_forward_v1','evidence'),
        ('nova_atr_forward_v1','evidence'),('nova_atr_down_v1','evidence')))
 FROM pg_roles r WHERE r.rolname=current_user
"""
COLUMNS="policy_sha256,challenger,freeze_sha256,frozen_at,digest,packed,stored_at"

def base(state,**fields):
    return dict(state=state,virtual_only=True,orders_enabled=False,signal_authorized=False,
        auto_apply=False,adoption="HOLD",independent_performance_verified=False,
        production_mutation=False,provider_calls=0,**fields)

def pack(discovery,proposal,now):
    f=validation.freeze(discovery,proposal,now)
    raw=json.dumps(dict(freeze=f,discovery=discovery),sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    require(0<len(raw)<=MAX_BYTES,"REGISTRY_SIZE")
    return (validation.POLICY_SHA,f["challenger"],f["freeze_sha256"],
            local(now),hashlib.sha256(raw).hexdigest(),raw)

def decode(row,now):
    policy,arm,fh,frozen,h,packed,stored=row
    raw=bytes(packed)
    require(0<len(raw)<=MAX_BYTES and hashlib.sha256(raw).hexdigest()==h,"REGISTRY_DIGEST")
    ftime,stime=local(frozen),local(stored)
    require(ftime<=stime<=local(now) and (stime-ftime).total_seconds()<=10
            and ftime.date()==stime.date(),"REGISTRY_CLOCK")
    p=json.loads(raw)
    require(set(p)=={"freeze","discovery"},"REGISTRY_PAYLOAD")
    f=p["freeze"]
    expect=pack(p["discovery"],f["proposal"]["proposal_sha256"],ftime)
    require(expect==(policy,arm,fh,ftime,h,raw),"REGISTRY_RECOMPUTE")
    return p

def config(dsn):
    from psycopg.conninfo import conninfo_to_dict
    p=conninfo_to_dict(dsn)
    require(p.get("dbname")=="nova_research" and p.get("user")=="nova_paper_challenger_writer"
        and p.get("sslmode") in ("require","verify-ca","verify-full")
        and bool(p.get("host")) and bool(p.get("password")),"REGISTRY_CONFIG")

def rows(db):
    result=db.execute(f"SELECT {COLUMNS} FROM {TABLE} ORDER BY policy_sha256,challenger LIMIT 17").fetchall()
    require(len(result)<=LIMIT,"REGISTRY_CAP")
    return result

def sync(source_dsn,depth_dsn,registry_dsn,*,connect=None,register=False):
    # Audit derives its report from committed depth evidence and reverified
    # official archives. Never accept arbitrary JSON from an external caller.
    config(registry_dsn)
    latest=audit.run(source_dsn,depth_dsn)
    feedback=fb.evaluate(latest)
    if connect is None:
        from psycopg import connect
    added=[]
    with connect(registry_dsn,connect_timeout=5) as db:
        if not register:db.execute("SET TRANSACTION READ ONLY")
        db.execute("SET LOCAL statement_timeout='5s'")
        db.execute("SET LOCAL lock_timeout='2s'")
        require(db.execute(PERMISSIONS).fetchone()==(True,),"REGISTRY_SCOPE")
        if register:
            require(db.execute("SELECT pg_try_advisory_xact_lock(%s)",(LOCK,)).fetchone()==(True,),"REGISTRY_BUSY")
        now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        existing=rows(db)
        current={}
        for row in existing:
            # Unknown policy versions cannot silently become current candidates.
            if row[0]!=validation.POLICY_SHA:continue
            p=decode(row,now);current[row[1]]=p
        if register and feedback["state"]=="DISCOVERY_REVIEW_ONLY":
            for p in feedback["proposals"]:
                if p["kind"]!="COMPARE_EXISTING_CHALLENGER" or p["arm"] in current:continue
                now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
                args=pack(latest,p["proposal_sha256"],now)
                db.execute(f"INSERT INTO {TABLE}(policy_sha256,challenger,freeze_sha256,frozen_at,digest,packed) VALUES(%s,%s,%s,%s,%s,%s)",args)
                added.append(args[2])
    # Fresh committed readback, no retry on uncertain commit.
    with connect(registry_dsn,connect_timeout=5) as db:
        db.execute("SET TRANSACTION READ ONLY")
        db.execute("SET LOCAL statement_timeout='5s'")
        require(db.execute(PERMISSIONS).fetchone()==(True,),"REGISTRY_SCOPE")
        now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        current=[row for row in rows(db) if row[0]==validation.POLICY_SHA]
        require(set(added)<={row[2] for row in current},"REGISTRY_READBACK")
        reviewed=[]
        if current:
            from nova_atr_reviewed_calendar import reviewed_sessions
            from nova_atr_forward_source import FIRST
            from nova_paper_shadow_adoption_guard import safe_review as shadow_review
            sessions=list(reviewed_sessions(FIRST,now.date()))
        for row in current:
            p=decode(row,now)
            review=validation.safe_review(p["freeze"],p["discovery"],latest,now)
            guard=shadow_review(p["freeze"],p["discovery"],latest,sessions,now)
            reviewed.append(dict(challenger=row[1],freeze_sha256=row[2],
                stored_at=local(row[-1]).isoformat(),registry_readback_verified=True,
                review=review,shadow_guard=guard))
    return base("REGISTRY_REVIEW_ONLY",db_write=bool(added),registered=len(added),
        registered_total=len(current),feedback_state=feedback["state"],reviews=reviewed)

def guarded(env=None):
    env=os.environ if env is None else env
    flag=env.get(FLAG,"0")
    if flag=="0":return base("REGISTRY_DISABLED",db_write=False)
    require(flag=="1","REGISTRY_FLAG")
    args=[env.get(k,"").strip() for k in ("NOVA_ATR_SOURCE_READ_DSN","NOVA_PAPER_DEPTH_WRITER_DSN",KEY)]
    require(all(args),"REGISTRY_CONFIGURATION")
    return sync(*args,register=True)

if __name__=="__main__":
    try:print(json.dumps(guarded(),allow_nan=False),flush=True)
    except Exception as e:
        # No exception messages or DSNs; write result may be uncertain.
        print(json.dumps(base("REGISTRY_BLOCKED_OR_UNCERTAIN",error_type=type(e).__name__)),flush=True)
        raise SystemExit(1) from None
