"""User-authorized final Dec 3 historical recovery; never records a signal."""
import json
import os
from datetime import datetime
from collections import Counter
from research_energy_pro.archive_bridge import connection
from research_energy_pro.collection_window import KST
from research_v30.volume_daily_stage import collect, verify
from research_v30.forward_krx_daily import PublicationPending
from psycopg.types.json import Jsonb

DAY = "2026-12-03"
START = datetime(2026,12,4,6,0,tzinfo=KST)
END = datetime(2026,12,4,20,0,tzinfo=KST)
LEDGER = "nova_volume_stage.dec03_recovery"

def eligible(now, attempts):
    return now.tzinfo is not None and START <= now < END and attempts == [(1,"PUBLICATION_PENDING"),(2,"PUBLICATION_PENDING")]

def validate(stocks, indices):
    counts = Counter(r["market"] for r in stocks)
    if set(counts) != {"KOSPI","KOSDAQ"} or any(not .90*n <= counts[m] <= 1.10*n for m,n in (("KOSPI",935),("KOSDAQ",1836))):
        raise ValueError("coverage")
    if len({r["ISU_CD"] for r in stocks}) != len(stocks) or len(indices)!=2 or {r["market"] for r in indices}!={"KOSPI","KOSDAQ"}:
        raise ValueError("duplicates or indices")
    for r in stocks:
        if r["BAS_DD"]!="20261203":raise ValueError("date")
        if r["ACC_TRDVOL"]>0 and (min(r[k] for k in ("TDD_OPNPRC","TDD_HGPRC","TDD_LWPRC","TDD_CLSPRC","LIST_SHRS"))<=0 or r["TDD_LWPRC"]>min(r["TDD_OPNPRC"],r["TDD_CLSPRC"]) or r["TDD_HGPRC"]<max(r["TDD_OPNPRC"],r["TDD_CLSPRC"])):
            raise ValueError("traded bar")
        if r["TDD_CLSPRC"]>0 and r["LIST_SHRS"]>0 and r["MKTCAP"]!=r["TDD_CLSPRC"]*r["LIST_SHRS"]:raise ValueError("market cap")
    if any(r["day"]!="20261203" for r in indices):raise ValueError("index date")

def run(db, key, request=collect):
    def check(c):
        if c.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_volume_collector"):raise ValueError("role")
        c.execute("SET LOCAL statement_timeout='60s'")
        c.execute("SET LOCAL lock_timeout='10s'")
    def lock(c):c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",("nova-volume-window:"+DAY,))
    def finish(c,state):
        if c.execute(f"UPDATE {LEDGER} SET state=%s,finished_at=clock_timestamp() WHERE day=%s AND state='CLAIMED'",(state,DAY)).rowcount!=1:raise ValueError("claim lost")
    with db() as c:
        check(c);lock(c)
        old=c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(DAY,)).fetchone()
        if old:return dict(status="EXISTING_SNAPSHOT_READBACK_OK",**verify(c,DAY,old[0]))
        attempts=c.execute("SELECT attempt_no,state FROM nova_volume_stage.window_attempt WHERE day=%s ORDER BY attempt_no",(DAY,)).fetchall()
        now=c.execute("SELECT clock_timestamp()").fetchone()[0]
        if not eligible(now,attempts):return dict(status="FINAL_RETRY_BLOCKED")
        if c.execute("SELECT 1 FROM nova_energy_pro_draft.daily_draft WHERE day=%s",(DAY,)).fetchone():raise ValueError("draft")
        if c.execute(f"INSERT INTO {LEDGER}(day,state) VALUES(%s,'CLAIMED') ON CONFLICT DO NOTHING",(DAY,)).rowcount!=1:
            return dict(status="FINAL_RETRY_ALREADY_CLAIMED")
    try:
        stocks,indices,digest=request("20261203",key)
        validate(stocks,indices)
    except PublicationPending:
        with db() as c:check(c);finish(c,"PUBLICATION_PENDING")
        return dict(status="PUBLICATION_PENDING_FINAL")
    except Exception:
        with db() as c:check(c);finish(c,"UNCERTAIN")
        return dict(status="FINAL_RETRY_UNCERTAIN")
    with db() as c:
        check(c);lock(c)
        if c.execute("SELECT 1 FROM nova_energy_pro_draft.daily_draft WHERE day=%s",(DAY,)).fetchone():raise ValueError("draft")
        c.execute("INSERT INTO nova_volume_stage.snapshot(day,digest) VALUES(%s,%s)",(DAY,digest))
        with c.cursor() as cur:
            cur.executemany("INSERT INTO nova_volume_stage.stock(day,code,market,payload) VALUES(%s,%s,%s,%s)",[(DAY,r["ISU_CD"],r["market"],Jsonb(r)) for r in stocks])
            cur.executemany("INSERT INTO nova_volume_stage.market_index(day,market,payload) VALUES(%s,%s,%s)",[(DAY,r["market"],Jsonb(r)) for r in indices])
        verify(c,DAY,digest);finish(c,"COMMITTED")
    with db() as c:
        c.execute("SET TRANSACTION READ ONLY");check(c)
        return dict(status="FINAL_HISTORICAL_READBACK_OK",**verify(c,DAY,digest))

def self_test():
    a=[(1,"PUBLICATION_PENDING"),(2,"PUBLICATION_PENDING")]
    assert eligible(START,a) and not eligible(END,a) and not eligible(START,a[:1])
    assert not eligible(START,[(1,"UNCERTAIN"),a[1]])
    try:validate([],[])
    except ValueError:pass
    else:raise AssertionError("accepted empty")
    print("DEC03_FINAL_RETRY_WINDOW_COVERAGE_GUARDS_OK")

if __name__=="__main__":
    import sys
    if sys.argv[1:]==["--self-test"]:self_test()
    else:
        try:
            if os.getenv("GITHUB_REPOSITORY")!="malmalll40-collab/nova-ai-trading-v3" or os.getenv("GITHUB_REF")!="refs/heads/main" or os.getenv("NOVA_FINAL_RETRY_DAY")!=DAY or not os.getenv("NOVA_KRX_AUTH_KEY"):
                raise ValueError("exact authorization")
            r=run(lambda:connection(os.environ["NOVA_VOLUME_RESEARCH_DSN"],"nova_research","nova_volume_collector"),os.environ["NOVA_KRX_AUTH_KEY"])
        except Exception as e:r=dict(status="FINAL_RETRY_BLOCKED_OR_UNCERTAIN",error_type=type(e).__name__)
        print(json.dumps(dict(r,day=DAY,historical_only=True,prospective_receipt=False,orders_enabled=False)))
        if r["status"] not in ("FINAL_HISTORICAL_READBACK_OK","EXISTING_SNAPSHOT_READBACK_OK"):raise SystemExit(1)
