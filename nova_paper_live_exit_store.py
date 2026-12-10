"""Restricted durable exit journal. No live provider or real order path.
Only a trusted internal caller with independently verified books can submit.
Readback uncertainty is not retry authorization. No claim of continuous monitoring.
"""
import os
from datetime import date
from krx_publication import local
from nova_paper_cloud_ledger import require,stamp
from nova_atr_forward_source import FIRST
from nova_atr_reviewed_calendar import reviewed_sessions
from nova_atr_connection_preflight import archive_scope
import nova_paper_live_exit_journal as journal
import nova_paper_depth_store as depth

TABLE="nova_paper_exit_v1.events"
KEY="NOVA_PAPER_EXIT_WRITER_DSN"
FLAG="NOVA_PAPER_EXIT_ENABLED"
LOCK=601576249
CAP=3000
PERMISSIONS="""
SELECT current_database()='nova_research' AND current_user='nova_paper_exit_writer'
 AND r.rolcanlogin AND NOT(r.rolinherit OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls)
 AND NOT EXISTS(SELECT 1 FROM pg_auth_members WHERE member=r.oid)
 AND (SELECT count(*)=3 AND bool_and(has_schema_privilege(current_user,n.oid,'USAGE') AND NOT has_schema_privilege(current_user,n.oid,'CREATE')
 AND has_table_privilege(current_user,c.oid,'SELECT') AND NOT has_any_column_privilege(current_user,c.oid,'UPDATE')
 AND NOT has_table_privilege(current_user,c.oid,'DELETE,TRUNCATE,TRIGGER')
 AND (n.nspname='nova_paper_exit_v1' OR NOT has_any_column_privilege(current_user,c.oid,'INSERT')))
 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE (n.nspname,c.relname) IN
 (('nova_paper_exit_v1','events'),('nova_paper_depth_v1','entry_evidence'),('nova_evolution_forward_v1','evidence')))
 AND (SELECT array_agg(a.attname::text ORDER BY a.attname::text) FROM pg_attribute a
 WHERE a.attrelid='nova_paper_exit_v1.events'::regclass AND a.attnum>0 AND NOT a.attisdropped
 AND has_column_privilege(current_user,a.attrelid,a.attnum,'INSERT'))
 = ARRAY['arm','digest','entry_day','entry_digest','evaluated_at','packed','seq','symbol']::text[]
 AND NOT EXISTS(SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
 WHERE c.relkind IN ('r','p','v','m') AND n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_toast%'
 AND (n.nspname,c.relname) NOT IN (('nova_paper_exit_v1','events'),('nova_paper_depth_v1','entry_evidence'),('nova_evolution_forward_v1','evidence'))
 AND (has_table_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER')
 OR has_any_column_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,REFERENCES')))
 FROM pg_roles r WHERE r.rolname=current_user
"""
def result(state,**extra):
    return dict(state=state,virtual_only=True,orders_enabled=False,provider_calls=0,
        signal_authorized=False,actual_fill_verified=False,production_mutation=False,
        independent_performance_verified=False,continuous_monitoring_verified=False,**extra)

def config(dsn):
    from psycopg.conninfo import conninfo_to_dict
    p=conninfo_to_dict(dsn)
    require(p.get("dbname")=="nova_research" and p.get("user")=="nova_paper_exit_writer"
        and p.get("sslmode") in ("require","verify-ca","verify-full") and bool(p.get("host")) and bool(p.get("password")),"CONFIG")

def preflight(env=None,*,connect=None):
    env=os.environ if env is None else env
    if env.get(FLAG,"0")!="0":return result("DISABLE_BEFORE_PREFLIGHT",db_write=False)
    if not env.get(KEY):return result("CONFIG_MISSING",db_write=False)
    try:
        config(env[KEY])
        if connect is None:
            from psycopg import connect
        with connect(env[KEY],connect_timeout=5) as db:
            db.execute("SET TRANSACTION READ ONLY")
            db.execute("SET LOCAL statement_timeout='5s'")
            require(db.execute(PERMISSIONS).fetchone()==(True,),"SCOPE")
            n=db.execute(f"SELECT count(*) FROM {TABLE}").fetchone()[0]
            require(type(n) is int and 0<=n<=CAP,"CAP")
        return result("READ_ONLY_READY",db_write=False,records=n)
    except Exception:return result("PREFLIGHT_BLOCKED",db_write=False)

def source_context(source,connect):
    with connect(source,connect_timeout=5) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='5s'")
        require(db.execute("SELECT current_database(),current_user").fetchone()==("neondb","nova_atr_source_reader"),"SOURCE")
        now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        ds=list(reviewed_sessions(FIRST,now.date()))
        raw=db.execute("SELECT day,digest,stock_rows,summary,stored_at FROM nova_krx_daily_v1.daily ORDER BY day LIMIT 151").fetchall()
        require(len(raw)<=150 and archive_scope(now,ds,raw)["source_metadata_ready"],"ARCHIVE")
        return now,ds,[[x[0],x[1]] for x in raw],{x[0]:x[4] for x in raw}

def seeds(db,entry_day,ds,days,times):
    parents=db.execute(f"SELECT entry_day,prepared_at,entry_open,digest,packed,stored_at FROM {depth.PARENT} WHERE entry_day<=%s ORDER BY entry_day LIMIT 61",(entry_day,)).fetchall()
    require(0<len(parents)<=60 and parents[-1][0]==entry_day,"PARENT")
    row=db.execute(f"SELECT entry_day,entry_open,observed_at,batch_digest,digest,packed,stored_at FROM {depth.TABLE} WHERE entry_day=%s",(entry_day,)).fetchone()
    require(row is not None,"ENTRY")
    # seed uses only the original entry-day reviewed calendar.
    return journal.seed(row,parents,[d for d in ds if d<=entry_day],days,times)

def records(db,entry_day,arm,symbol):
    rows=db.execute(f"SELECT seq,digest,packed,stored_at FROM {TABLE} WHERE entry_day=%s AND arm=%s AND symbol=%s ORDER BY seq LIMIT 1001",(entry_day,arm,symbol)).fetchall()
    require(len(rows)<=1000,"CAP")
    return rows

def append(source,writer,entry_day,arm,symbol,book,*,enabled=False,connect=None):
    if enabled is not True:return result("DISABLED",db_write=False)
    config(writer)
    if connect is None:
        from psycopg import connect
    require(type(entry_day) is date,"DAY")
    try:
        before,ds,days,times=source_context(source,connect)
        with connect(writer,connect_timeout=5) as db:
            db.execute("SET LOCAL statement_timeout='5s'")
            db.execute("SET LOCAL lock_timeout='2s'")
            require(db.execute(PERMISSIONS).fetchone()==(True,),"SCOPE")
            require(db.execute("SELECT pg_try_advisory_xact_lock(%s)",(LOCK,)).fetchone()==(True,),"BUSY")
            now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
            require(now.date()==before.date() and 0<=(now-before).total_seconds()<=10,"CLOCK")
            seed=seeds(db,entry_day,ds,days,times)[(arm,symbol)]
            old=records(db,entry_day,arm,symbol)
            p=journal.replay(seed,old,ds,now)["position"]
            q=journal.next_record(seed,p,book,now,ds)
            if q["state"]!="EXIT_RECORD_READY":return result(q["state"],db_write=False)
            seq=len(old)+1
            db.execute(f"INSERT INTO {TABLE}(entry_day,entry_digest,arm,symbol,seq,evaluated_at,digest,packed) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
                (entry_day,seed["entry_digest"],arm,symbol,seq,now,q["digest"],q["packed"]))
        with connect(writer,connect_timeout=5) as db:
            db.execute("SET TRANSACTION READ ONLY")
            db.execute("SET LOCAL statement_timeout='5s'")
            require(db.execute(PERMISSIONS).fetchone()==(True,),"SCOPE")
            clock=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
            got=records(db,entry_day,arm,symbol)
            require(len(got)>=seq and got[seq-1][1]==q["digest"] and bytes(got[seq-1][2])==q["packed"],"READBACK")
            report=journal.replay(seed,got[:seq],ds,clock)
        return result("EXIT_EVIDENCE_READBACK_OK",db_write=True,seq=seq,digest=q["digest"],
            position_closed=report["position_closed"],closed_pnl_krw=report["closed_pnl_krw"])
    except Exception:
        return result("EXIT_BLOCKED_OR_WRITE_UNCERTAIN",db_write=None)


def audit(source,writer,*,connect=None):
    """Read-only bounded report, never infer a continuous feed or missing exits."""
    config(writer)
    if connect is None:
        from psycopg import connect
    before,ds,days,times=source_context(source,connect)
    with connect(writer,connect_timeout=5) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='5s'")
        require(db.execute(PERMISSIONS).fetchone()==(True,),"SCOPE")
        now=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        require(now.date()==before.date() and 0<=(now-before).total_seconds()<=30,"CLOCK")
        entries=db.execute(f"SELECT entry_day FROM {depth.TABLE} ORDER BY entry_day LIMIT 61").fetchall()
        require(len(entries)<=60,"ENTRY_CAP")
        keys=db.execute(f"SELECT DISTINCT entry_day,arm,symbol FROM {TABLE} ORDER BY entry_day,arm,symbol LIMIT 901").fetchall()
        require(len(keys)<=900,"POSITION_CAP")
        total=db.execute(f"SELECT count(*) FROM {TABLE}").fetchone()[0]
        require(0<=total<=CAP,"EVENT_CAP")
        stats={a:dict(positions=0,closed=0,partial_or_pending=0,without_exit_record=0,
            closed_pnl_krw=0,events=0) for a in journal.f.POLICY["arms"]}
        seen=set();count=0
        for (day,) in entries:
            for (arm,symbol),seed in seeds(db,day,ds,days,times).items():
                rs=records(db,day,arm,symbol)
                if rs:seen.add((day,arm,symbol))
                z=journal.replay(seed,rs,ds,now);x=stats[arm]
                x["positions"]+=1;x["events"]+=len(rs);count+=len(rs)
                if z["position_closed"]:
                    x["closed"]+=1;x["closed_pnl_krw"]+=z["closed_pnl_krw"]
                else:
                    x["partial_or_pending"]+=1
                    if not rs:x["without_exit_record"]+=1
        require(seen==set(keys) and count==total,"ORPHAN_OR_COUNT")
    return result("EXIT_RESEARCH_REPORT_ONLY" if entries else "NO_ENTRY_RECORDS",
        db_write=False,entry_rounds=len(entries),events=total,arms=stats,
        accounting_scope="CLOSED_POSITIONS_ONLY_NOT_PORTFOLIO_RETURN")

def guarded_audit(env=None):
    env=os.environ if env is None else env
    if env.get("NOVA_PAPER_EXIT_AUDIT_ENABLED","0")!="1":
        return result("AUDIT_DISABLED",db_write=False)
    return audit(env["NOVA_ATR_SOURCE_READ_DSN"],env[KEY])

if __name__=="__main__":
    import json,sys
    try:
        if len(sys.argv)==2 and sys.argv[1]=="preflight":
            q=preflight();print(json.dumps(q,allow_nan=False))
            raise SystemExit(0 if q["state"]=="READ_ONLY_READY" else 1)
        if len(sys.argv)==2 and sys.argv[1]=="audit":
            print(json.dumps(guarded_audit(),allow_nan=False))
        else:raise ValueError("MODE")
    except Exception as e:
        print(json.dumps(result("EXIT_AUDIT_BLOCKED",db_write=False,error_type=type(e).__name__)))
        raise SystemExit(1) from None
