"""Read-only connection preflight for the dedicated challenger registry."""
import json,os
from nova_paper_challenger_registry import KEY,FLAG,TABLE,PERMISSIONS,config,LIMIT,base

def run(env=None,*,connect=None):
    env=os.environ if env is None else env
    def result(state,**fields):
        return base(state,db_write=False,execution_authorized=False,**fields)
    if env.get(FLAG,"0")!="0":
        return result("DISABLE_BEFORE_PREFLIGHT")
    dsn=env.get(KEY,"")
    if not dsn:return result("CONFIG_MISSING")
    try:config(dsn)
    except Exception:return result("CONFIG_INVALID")
    try:
        if connect is None:
            from psycopg import connect
        with connect(dsn,connect_timeout=5) as db:
            db.execute("SET TRANSACTION READ ONLY")
            db.execute("SET LOCAL statement_timeout='5s'")
            if db.execute("SELECT current_setting('transaction_read_only')").fetchone()!=("on",):
                return result("READ_ONLY_BLOCKED")
            if db.execute(PERMISSIONS).fetchone()!=(True,):
                return result("WRITER_SCOPE_BLOCKED")
            n=db.execute(f"SELECT count(*) FROM {TABLE}").fetchone()[0]
            if type(n) is not int or not 0<=n<=LIMIT:
                return result("REGISTRY_CAP_BLOCKED")
        return result("READ_ONLY_READY",registered_records=n)
    except Exception:return result("DATABASE_UNAVAILABLE")

if __name__=="__main__":
    report=run()
    print(json.dumps(report,sort_keys=True))
    raise SystemExit(0 if report["state"]=="READ_ONLY_READY" else 1)
