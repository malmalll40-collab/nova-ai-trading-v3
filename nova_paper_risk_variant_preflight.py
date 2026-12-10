"""Read-only check of the dedicated risk registry credential."""
import os,json
import nova_paper_risk_variant_registry as reg
from nova_paper_cloud_ledger import require
def run(env=None,*,connect=None):
    env=os.environ if env is None else env
    def result(state,**extra):return reg.result(state,db_write=False,**extra)
    if env.get(reg.FLAG,"0")!="0":return result("DISABLE_BEFORE_PREFLIGHT")
    if not env.get(reg.KEY):return result("CONFIG_MISSING")
    try:
        reg.config(env[reg.KEY])
        if connect is None:
            from psycopg import connect
        with connect(env[reg.KEY],connect_timeout=5) as db:
            db.execute("SET TRANSACTION READ ONLY")
            db.execute("SET LOCAL statement_timeout='5s'")
            require(db.execute(reg.PERMISSIONS).fetchone()==(True,),"SCOPE")
            n=db.execute(f"SELECT count(*) FROM {reg.TABLE}").fetchone()[0]
            require(type(n) is int and 0<=n<=reg.LIMIT,"CAP")
        return result("READ_ONLY_READY",records=n)
    except Exception:return result("PREFLIGHT_BLOCKED")
if __name__=="__main__":
    q=run();print(json.dumps(q,allow_nan=False))
    raise SystemExit(0 if q["state"]=="READ_ONLY_READY" else 1)
