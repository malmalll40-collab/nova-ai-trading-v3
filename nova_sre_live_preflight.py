"""Read-only live supervisor preflight. No fallback to owner or other secrets."""
import json,os
from datetime import datetime,date
from krx_publication import KST,local
from nova_sre_supervisor import stage_review,memory_review,broker_review,night_review,synthesize
from nova_sre_incident_memory import SAFETY
from nova_sre import stage_failure

def probe(fn,credential,*args):
    if not isinstance(credential,str) or not credential.strip():
        return None,"MISSING_CREDENTIAL"
    try:
        return fn(credential,*args),"RETURNED"
    except Exception as exc:
        return None,stage_failure(exc,"SOURCE_READ")["code"]

def scoped_broker(dsn,day):
    # A dedicated role only. No owner fallback, no grants or DDL here.
    import psycopg
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        c.execute("SET LOCAL statement_timeout='5s'")
        if c.execute("SELECT current_database(),current_user").fetchone()!=("neondb","nova_sre_broker_reader"):
            raise ValueError("SOURCE_IDENTITY")
        flags=c.execute("""SELECT rolinherit,rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls,
            (SELECT count(*) FROM pg_auth_members WHERE member=r.oid)
            FROM pg_roles r WHERE rolname=current_user""").fetchone()
        if flags!=(False,False,False,False,False,False,0):raise ValueError("SOURCE_IDENTITY")
        writable=c.execute("""SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE c.relkind IN ('r','p','v','m') AND n.nspname NOT IN ('pg_catalog','information_schema')
            AND n.nspname NOT LIKE 'pg_toast%%' AND
            (has_table_privilege(current_user,c.oid,'INSERT,UPDATE,DELETE,TRUNCATE') OR
            has_any_column_privilege(current_user,c.oid,'INSERT,UPDATE'))""").fetchone()
        if writable!=(0,):raise ValueError("SOURCE_IDENTITY")
    return broker_review(dsn,day)

def run(env=None,now=None):
    env=os.environ if env is None else env
    now=local(now or datetime.now(KST))
    stage,s=probe(stage_review,env.get("NOVA_VOLUME_RESEARCH_DSN"))
    memory,m=probe(memory_review,env.get("NOVA_SRE_WRITER_DSN"))
    broker,b=probe(scoped_broker,env.get("NOVA_SRE_BROKER_READ_DSN"),date(2026,12,10))
    night={};statuses={}
    token=env.get("NOVA_SRE_ACTIONS_READ_TOKEN")
    for lane in ("atr","evolution"):
        result,status=probe(lambda tok:night_review(lane,now,tok),token)
        night[lane]=result if result is not None else dict(state="NOT_REQUESTED",**SAFETY) if status=="MISSING_CREDENTIAL" else dict(state="REVIEW_BLOCKED",**SAFETY)
        statuses[lane]=status
    result=synthesize(stage,broker,memory,night,now)
    result["connection_checks"]=dict(stage=s,memory=m,broker=b,night=statuses)
    result["live_complete"]=result["state"]=="REVIEW_COMPLETE_NOT_RECOVERY_AUTHORIZED" and all(v=="RETURNED" for v in (s,m,b,*statuses.values())) and all(v=="AUDIT_RECEIPT_EXISTS" for v in result["night"].values())
    result["automatic_memory_enabled"]=False
    return result

if __name__=="__main__":
    if os.getenv("GITHUB_REPOSITORY")!="malmalll40-collab/nova-ai-trading-v3" or os.getenv("GITHUB_REF")!="refs/heads/main":
        raise SystemExit("TRUSTED_MAIN_ONLY")
    print(json.dumps(run(),allow_nan=False),flush=True)
