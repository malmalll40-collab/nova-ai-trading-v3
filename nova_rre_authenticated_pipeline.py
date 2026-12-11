"""Read-only credential preflight and manual verified archival. No scheduler."""
import argparse,os,json
from nova_paper_cloud_ledger import require
import nova_rre_preopen_commitment as capture
import nova_rre_artifact_provenance as provenance
import nova_rre_prefix_replay as replay
import nova_rre_commitment_store as ledger

SAFETY=dict(signal_authorized=False,ranking_authorized=False,orders_enabled=False,
    independent_holdout=False,provider_calls=0,raw_codes_exported=False)

def writer_preflight(db):
    with db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        ledger.identity(c)
        q=c.execute("""SELECT rolcanlogin AND NOT rolinherit AND NOT rolsuper AND NOT rolcreatedb
            AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls
            AND NOT EXISTS(SELECT 1 FROM pg_auth_members WHERE member=r.oid)
            FROM pg_roles r WHERE rolname=current_user""").fetchone()
        require(q==(True,),"ROLE_FLAGS")
        q=c.execute("""SELECT has_schema_privilege(current_user,'nova_rre_commitment_v1','USAGE'),
            NOT has_schema_privilege(current_user,'nova_rre_commitment_v1','CREATE'),
            has_table_privilege(current_user,%s,'SELECT'),
            NOT has_column_privilege(current_user,%s,'stored_at','INSERT')""",(ledger.TABLE,ledger.TABLE)).fetchone()
        require(q==(True,True,True,True),"WRITER_SCOPE")
        for column in ("decision_day","entry_day","run_id","artifact_id","artifact_created_at","digest","body"):
            require(c.execute("SELECT has_column_privilege(current_user,%s,%s,'INSERT')",(ledger.TABLE,column)).fetchone()==(True,),"INSERT_SCOPE")
        q=c.execute("""SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname NOT IN ('pg_catalog','information_schema','nova_rre_commitment_v1')
            AND n.nspname NOT LIKE 'pg_toast%' AND c.relkind IN ('r','p','v','m','f')
            AND (has_table_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER')
            OR has_any_column_privilege(current_user,c.oid,'SELECT,INSERT,UPDATE'))""").fetchone()
        require(q==(0,),"CROSS_TABLE_PRIVILEGE")
        rows=c.execute(f"SELECT {ledger.COLS} FROM {ledger.TABLE} ORDER BY decision_day LIMIT 61").fetchall()
        require(len(rows)<=ledger.MAX_ROWS,"ROW_CAP")
        for row in rows:ledger.decode(row)
        return len(rows)

def connect_default(dsn):
    import psycopg
    return psycopg.connect(dsn,connect_timeout=8)

def readiness(env,*,connect=connect_default):
    key=env.get("NOVA_RRE_COMMITMENT_KEY","")
    dsn=env.get("NOVA_RRE_COMMITMENT_WRITER_DSN","")
    source=bool(env.get("NOVA_ATR_SOURCE_READ_DSN"))
    if key:capture.key_bytes(key)
    count=writer_preflight(lambda:connect(dsn)) if dsn else None
    ready=bool(key and dsn and source and count is not None and count<=ledger.MAX_ROWS)
    return dict(state="AUTH_CONFIGURATION_READY" if ready else "AUTH_CONFIGURATION_INCOMPLETE",
        key_format_valid=bool(key),writer_authenticated=bool(dsn),source_configured=source,
        receipt_count=count,archive_enabled=env.get("NOVA_RRE_VERIFIED_ARCHIVE_ENABLED")=="1",
        db_write=False,**SAFETY)

def verify_archive(env,run_id,*,verify=provenance.verify,reproduce=replay.reproduce,store=ledger.store,connect=connect_default,check=readiness):
    require(env.get("NOVA_RRE_VERIFIED_ARCHIVE_ENABLED")=="1","ARCHIVE_DISABLED")
    q=check(env,connect=connect)
    require(q["state"]=="AUTH_CONFIGURATION_READY","AUTH_NOT_READY")
    key=capture.key_bytes(env.get("NOVA_RRE_COMMITMENT_KEY"))
    receipt,meta=verify(provenance.GitHub(env.get("GH_TOKEN")),run_id)
    result=reproduce(receipt,meta,key,env["NOVA_ATR_SOURCE_READ_DSN"])
    require(result["state"]=="COMMITMENT_HMAC_REPRODUCED" and result["hmac_content_verified"] is True
        and result["github_api_artifact_provenance_checked"] is True and result["run_id"]==run_id
        and result["artifact_id"]==meta["artifact_id"] and result["decision_day"]==receipt["decision_day"],"REPLAY_NOT_VERIFIED")
    saved=store(lambda:connect(env["NOVA_RRE_COMMITMENT_WRITER_DSN"]),receipt,meta)
    require(saved["state"] in ("EXISTING_ENVELOPE_READBACK","ENVELOPE_INSERT_READBACK") and saved["decision_day"]==receipt["decision_day"],"STORE_READBACK")
    return dict(state="VERIFIED_ENVELOPE_READBACK",run_id=run_id,decision_day=receipt["decision_day"],
        artifact_id=meta["artifact_id"],github_api_artifact_provenance_checked=True,hmac_content_verified=True,
        db_write=saved["state"]=="ENVELOPE_INSERT_READBACK",**SAFETY)

def main():
    a=argparse.ArgumentParser();a.add_argument("mode",choices=("preflight","verify_archive"));a.add_argument("--run-id",type=int,default=0);args=a.parse_args()
    try:
        require(os.getenv("GITHUB_REPOSITORY")==provenance.REPO and os.getenv("GITHUB_REF")=="refs/heads/main" and os.getenv("GITHUB_RUN_ATTEMPT")=="1","TRUSTED_MAIN")
        require(os.getenv("GITHUB_EVENT_NAME") in (("push","workflow_dispatch") if args.mode=="preflight" else ("workflow_dispatch",)),"EVENT")
        provenance.check_head(os.getenv("GITHUB_SHA",""))
        q=readiness(os.environ) if args.mode=="preflight" else verify_archive(os.environ,args.run_id)
        print("RRE_AUTH_PIPELINE_STATUS",json.dumps(q,allow_nan=False),flush=True)
    except Exception as exc:
        print("RRE_AUTH_PIPELINE_BLOCKED",json.dumps(dict(error_type=type(exc).__name__,
            db_write=False if args.mode=="preflight" else None,**SAFETY)),flush=True)
        raise SystemExit(1) from None
if __name__=="__main__":main()
