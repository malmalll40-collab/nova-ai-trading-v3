"""One-off, late historical input recovery for 2026-12-01, never a signal.
Requires separate durable claim and exact original failed-window evidence.
No recurring scheduled call, no draft writes, no protocol activation.
"""
import os,json,argparse
from datetime import datetime,timedelta
from research_energy_pro.collection_window import KST

DAY="2026-12-01"
SOURCE_RUN="46656760517"
ORIGINAL_CLAIM=datetime.fromisoformat("2026-12-01T11:21:20.403213+00:00")
EXPECTED=[(1,"PUBLICATION_PENDING",datetime.fromisoformat("2026-12-01T11:21:22.379967+00:00")),
          (2,"PUBLICATION_PENDING",datetime.fromisoformat("2026-12-01T13:29:13.288956+00:00"))]
START=datetime(2026,12,2,8,5,tzinfo=KST)
# Explicitly requested Dec 2 evening historical recovery; no formal deadline change.
END=datetime(2026,12,3,0,0,tzinfo=KST)

def dispatch_preflight(now,reviewed_run,repo,ref):
    if repo!="malmalll40-collab/nova-ai-trading-v3" or ref!="refs/heads/main":
        return "WRONG_REPOSITORY_OR_BRANCH"
    if reviewed_run!=SOURCE_RUN:return "REVIEWED_RUN_MISMATCH"
    if now.tzinfo is None or not START<=now<END:return "OUTSIDE_RECOVERY_WINDOW"
    return "DISPATCH_PREFLIGHT_OK"

def eligible(now,claim,attempts,already):
    return now.tzinfo is not None and START<=now<END and claim==ORIGINAL_CLAIM and attempts==EXPECTED and not already

def run(db,key,collect,verify,pending_type,Jsonb,clock=None):
    def check(c):
        if c.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_volume_collector"):raise ValueError("identity")
        c.execute("SET LOCAL statement_timeout='60s'")
    with db() as c:
        check(c)
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",("nova-volume-window:"+DAY,))
        now=c.execute("SELECT clock_timestamp()").fetchone()[0] if clock is None else clock(c)
        old=c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(DAY,)).fetchone()
        if old:return dict(status="EXISTING_SNAPSHOT_READBACK_OK",**verify(c,DAY,old[0]))
        claim=c.execute("SELECT claimed_at FROM nova_volume_stage.collection_attempt WHERE day=%s",(DAY,)).fetchone()
        attempts=c.execute("SELECT attempt_no,state,finished_at FROM nova_volume_stage.window_attempt WHERE day=%s ORDER BY attempt_no",(DAY,)).fetchall()
        already=c.execute("SELECT 1 FROM nova_volume_stage.late_history_recovery WHERE day=%s",(DAY,)).fetchone()
        if not eligible(now,claim[0] if claim else None,attempts,already):return dict(status="LATE_HISTORY_BLOCKED")
        if c.execute("SELECT 1 FROM nova_energy_pro_draft.daily_draft WHERE day=%s",(DAY,)).fetchone():
            raise ValueError("unexpected existing draft")
        c.execute("INSERT INTO nova_volume_stage.late_history_recovery(day,source_run,state) VALUES(%s,%s,'CLAIMED')",(DAY,SOURCE_RUN))
    def finish(c,state):
        if c.execute("UPDATE nova_volume_stage.late_history_recovery SET state=%s,finished_at=clock_timestamp() WHERE day=%s AND state='CLAIMED'",(state,DAY)).rowcount!=1:raise ValueError("claim lost")
    try:stocks,indices,digest=collect(DAY.replace("-",""),key)
    except pending_type:
        with db() as c:
            check(c);finish(c,"PUBLICATION_PENDING")
        return dict(status="PUBLICATION_PENDING")
    except Exception:
        with db() as c:
            check(c);finish(c,"UNCERTAIN")
        return dict(status="LATE_HISTORY_UNCERTAIN")
    with db() as c:
        check(c)
        c.execute("INSERT INTO nova_volume_stage.snapshot(day,digest) VALUES(%s,%s)",(DAY,digest))
        with c.cursor() as cur:
            cur.executemany("INSERT INTO nova_volume_stage.stock(day,code,market,payload) VALUES(%s,%s,%s,%s)",[(DAY,r["ISU_CD"],r["market"],Jsonb(r)) for r in stocks])
            cur.executemany("INSERT INTO nova_volume_stage.market_index(day,market,payload) VALUES(%s,%s,%s)",[(DAY,r["market"],Jsonb(r)) for r in indices])
        verify(c,DAY,digest);finish(c,"COMMITTED")
    with db() as c:
        c.execute("SET TRANSACTION READ ONLY");check(c)
        result=verify(c,DAY,digest)
    return dict(status="LATE_HISTORICAL_READBACK_OK",**result)

def execute(env):
    if env.get("NOVA_VOLUME_COLLECTION_ENABLED")!="1" or env.get("NOVA_REVIEWED_RUN")!=SOURCE_RUN:raise ValueError("explicit authorization")
    from psycopg import connect
    from psycopg.conninfo import conninfo_to_dict
    from psycopg.types.json import Jsonb
    from research_v30.forward_krx_daily import PublicationPending
    from research_v30.volume_daily_stage import collect,verify
    dsn=env["NOVA_VOLUME_RESEARCH_DSN"];key=env["NOVA_KRX_AUTH_KEY"]
    p=conninfo_to_dict(dsn)
    if not key or p.get("dbname")!="nova_research" or p.get("user")!="nova_volume_collector" or not p.get("host","").endswith(".neon.tech") or "," in p.get("host","") or p.get("hostaddr") or p.get("sslmode") not in ("require","verify-ca","verify-full"):raise ValueError("dedicated TLS")
    return run(lambda:connect(dsn,connect_timeout=10),key,collect,verify,PublicationPending,Jsonb)

def self_test():
    assert eligible(START,ORIGINAL_CLAIM,EXPECTED,False)
    assert eligible(datetime(2026,12,2,18,34,tzinfo=KST),ORIGINAL_CLAIM,EXPECTED,False)
    assert not eligible(datetime(2026,12,3,0,0,tzinfo=KST),ORIGINAL_CLAIM,EXPECTED,False)
    for now in (START-timedelta(seconds=1),END):
        assert not eligible(now,ORIGINAL_CLAIM,EXPECTED,False)
    assert not eligible(START,ORIGINAL_CLAIM,EXPECTED,True)
    assert not eligible(START,None,EXPECTED,False)
    assert not eligible(START,ORIGINAL_CLAIM,EXPECTED[:1],False)
    assert not eligible(START,ORIGINAL_CLAIM,[(1,"UNCERTAIN",EXPECTED[0][2]),EXPECTED[1]],False)
    repo="malmalll40-collab/nova-ai-trading-v3";ref="refs/heads/main"
    assert dispatch_preflight(START,SOURCE_RUN,repo,ref)=="DISPATCH_PREFLIGHT_OK"
    assert dispatch_preflight(START,"wrong",repo,ref)=="REVIEWED_RUN_MISMATCH"
    assert dispatch_preflight(START,SOURCE_RUN,repo,"refs/heads/test")=="WRONG_REPOSITORY_OR_BRANCH"
    assert dispatch_preflight(START-timedelta(seconds=1),SOURCE_RUN,repo,ref)=="OUTSIDE_RECOVERY_WINDOW"
    assert dispatch_preflight(END,SOURCE_RUN,repo,ref)=="OUTSIDE_RECOVERY_WINDOW"
    print("LATE_HISTORY_GUARDS_OK; no actual provider access")

def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--dispatch-preflight",action="store_true");a=p.parse_args()
    if a.self_test:self_test();return
    if a.dispatch_preflight:
        status=dispatch_preflight(datetime.now(KST),os.environ.get("NOVA_REVIEWED_RUN"),os.environ.get("GITHUB_REPOSITORY"),os.environ.get("GITHUB_REF"))
        print(json.dumps(dict(status=status,historical_only=True,prospective_receipt=False,orders_enabled=False)))
        if status!="DISPATCH_PREFLIGHT_OK":raise SystemExit(1)
        return
    try:r=execute(os.environ)
    except Exception as e:r=dict(status="LATE_HISTORY_BLOCKED_OR_UNCERTAIN",error_type=type(e).__name__)
    r.update(day=DAY,historical_only=True,missed_draft_not_backfilled=True,prospective_receipt=False,orders_enabled=False)
    print(json.dumps(r))
    if r["status"] not in ("LATE_HISTORICAL_READBACK_OK","EXISTING_SNAPSHOT_READBACK_OK"):raise SystemExit(1)
if __name__=="__main__":main()
