"""Read-only connection verification for isolated paper depth research.
Never schedules, calls brokers, writes data, enables execution or prints DSNs.
"""
import json
import os

TABLE="nova_paper_depth_v1.entry_evidence"
PARENT="nova_evolution_forward_v1.evidence"
KEY="NOVA_PAPER_DEPTH_WRITER_DSN"
FLAG="NOVA_PAPER_DEPTH_ENABLED"

PERMISSIONS="""
SELECT current_user='nova_paper_depth_writer'
 AND current_database()='nova_research'
 AND current_setting('transaction_read_only')='on'
 AND r.rolcanlogin AND NOT (r.rolinherit OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls)
 AND NOT EXISTS(SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid)
 AND has_schema_privilege(current_user,'nova_paper_depth_v1','USAGE')
 AND NOT has_schema_privilege(current_user,'nova_paper_depth_v1','CREATE')
 AND has_schema_privilege(current_user,'nova_evolution_forward_v1','USAGE')
 AND NOT has_schema_privilege(current_user,'nova_evolution_forward_v1','CREATE')
 AND has_table_privilege(current_user,'nova_paper_depth_v1.entry_evidence','SELECT')
 AND has_table_privilege(current_user,'nova_evolution_forward_v1.evidence','SELECT')
 AND NOT has_any_column_privilege(current_user,'nova_paper_depth_v1.entry_evidence','UPDATE')
 AND NOT has_table_privilege(current_user,'nova_paper_depth_v1.entry_evidence','DELETE,TRUNCATE,TRIGGER')
 AND NOT has_any_column_privilege(current_user,'nova_evolution_forward_v1.evidence','INSERT,UPDATE')
 AND NOT has_table_privilege(current_user,'nova_evolution_forward_v1.evidence','DELETE,TRUNCATE,TRIGGER')
 -- Resolve forbidden tables through catalog OIDs, not schema-qualified name
 -- lookup: the restricted writer intentionally has no USAGE on ATR schemas.
 AND (SELECT count(*)=2 AND bool_and(
       NOT has_schema_privilege(current_user,n.oid,'USAGE,CREATE')
       AND NOT has_table_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER')
       AND NOT has_any_column_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,REFERENCES'))
      FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname IN ('nova_atr_forward_v1','nova_atr_down_v1')
        AND c.relname='evidence' AND c.relkind='r')
 AND (SELECT array_agg(a.attname::text ORDER BY a.attname::text)
      FROM pg_attribute a WHERE a.attrelid='nova_paper_depth_v1.entry_evidence'::regclass
      AND a.attnum>0 AND NOT a.attisdropped
      AND has_column_privilege(current_user,a.attrelid,a.attnum,'INSERT'))
      = ARRAY['batch_digest','digest','entry_day','entry_open','observed_at','packed']::text[]
FROM pg_roles r WHERE r.rolname=current_user
"""

def result(state):
    return dict(state=state,virtual_only=True,orders_enabled=False,
                execution_authorized=False,signal_authorized=False,
                actual_feed_verified=False,independent_performance_verified=False,
                provider_calls=0,db_write=False)

def run(env=None,*,connect=None):
    env=os.environ if env is None else env
    if env.get(FLAG,"0")!="0":
        return result("DISABLE_BEFORE_PREFLIGHT")
    dsn=env.get(KEY,"")
    if not dsn:
        return result("CONFIG_MISSING")
    try:
        from psycopg.conninfo import conninfo_to_dict
        p=conninfo_to_dict(dsn)
        if (p.get("dbname")!="nova_research" or p.get("user")!="nova_paper_depth_writer"
            or p.get("sslmode") not in ("require","verify-ca","verify-full")
            or not p.get("host") or not p.get("password")):
            return result("CONFIG_INVALID")
    except Exception:
        return result("CONFIG_INVALID")
    try:
        if connect is None:
            from psycopg import connect
        with connect(dsn,connect_timeout=5) as db:
            db.execute("SET TRANSACTION READ ONLY")
            db.execute("SET LOCAL statement_timeout='5s'")
            if db.execute(PERMISSIONS).fetchone()!=(True,):
                return result("WRITER_SCOPE_BLOCKED")
            db.execute("SELECT 1 FROM "+TABLE+" LIMIT 1").fetchall()
            db.execute("SELECT 1 FROM "+PARENT+" LIMIT 1").fetchall()
        return result("READ_ONLY_READY")
    except Exception:
        return result("DATABASE_UNAVAILABLE")

if __name__=="__main__":
    report=run()
    print(json.dumps(report,sort_keys=True))
    raise SystemExit(0 if report["state"]=="READ_ONLY_READY" else 1)
