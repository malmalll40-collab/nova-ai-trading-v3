"""Reviewed historical repair, exact Dec 9 only. Preserve all failed attempt evidence."""
from datetime import datetime
import hashlib,json,os
from psycopg.types.json import Jsonb
from krx_publication import KST
from research_energy_pro.archive_bridge_dec03 import connection
from research_energy_pro.archive_stage_bridge import prepare
from research_v30.volume_daily_stage import canonical,verify

DAY="20261209"
ISO="2026-12-09"
SOURCE_DIGEST="51c0f268bc917fc80d543b2348a13dd170275c5ecee78c3b7b691b5ef2bebba4"
COUNTS={"KOSPI":935,"KOSDAQ":1835}
CLAIM=datetime.fromisoformat("2026-12-10T06:20:57.326867+00:00")
START=datetime.fromisoformat("2026-12-10T06:20:57.302513+00:00")
FINISH=datetime.fromisoformat("2026-12-10T06:21:02.523342+00:00")

def check(c):
    if c.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_volume_collector"):
        raise ValueError("TARGET_IDENTITY")
    c.execute("SET LOCAL statement_timeout='60s'")
    c.execute("SET LOCAL lock_timeout='3s'")

def evidence(c):
    claim=c.execute("SELECT claimed_at FROM nova_volume_stage.collection_attempt WHERE day=%s",(ISO,)).fetchall()
    attempts=c.execute("SELECT attempt_no,state,claimed_at,finished_at FROM nova_volume_stage.window_attempt WHERE day=%s ORDER BY attempt_no",(ISO,)).fetchall()
    if claim!=[(CLAIM,)] or attempts!=[(1,"UNCERTAIN",START,FINISH)]:
        raise ValueError("REVIEWED_EVIDENCE_CHANGED")
    if c.execute("SELECT 1 FROM nova_energy_pro_draft.daily_draft WHERE day=%s",(ISO,)).fetchone():
        raise ValueError("EXISTING_DRAFT")
    # UNCERTAIN is a recorded terminal collection state, NOT provider success.
    # Never update it, release its claim, or dispatch another provider request.

def insert_verified(db,stocks,indices,digest,*,expected_counts):
    n=sum(expected_counts.values())
    if len(stocks)!=n or len(indices)!=2 or len({r["ISU_CD"] for r in stocks})!=n:
        raise ValueError("STAGE_SHAPE")
    if {m:sum(r["market"]==m for r in stocks) for m in expected_counts}!=expected_counts or {r["market"] for r in indices}!=set(expected_counts):
        raise ValueError("STAGE_COUNTS")
    if any(r["BAS_DD"]!=DAY for r in stocks) or any(r["day"]!=DAY for r in indices):
        raise ValueError("STAGE_DATE")
    if hashlib.sha256(canonical({"stocks":stocks,"indices":indices}).encode()).hexdigest()!=digest:
        raise ValueError("STAGE_DIGEST")
    with db() as c:
        check(c)
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",("nova-volume-window:"+ISO,))
        evidence(c)
        old=c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(ISO,)).fetchone()
        if old:
            if old[0]!=digest:raise ValueError("IMMUTABLE_CONFLICT")
            verify(c,ISO,digest)
        else:
            for table in ("stock","market_index"):
                if c.execute(f"SELECT 1 FROM nova_volume_stage.{table} WHERE day=%s LIMIT 1",(ISO,)).fetchone():
                    raise ValueError("ORPHAN_ROWS")
            c.execute("INSERT INTO nova_volume_stage.snapshot(day,digest) VALUES(%s,%s)",(ISO,digest))
            with c.cursor() as cur:
                cur.executemany("INSERT INTO nova_volume_stage.stock(day,code,market,payload) VALUES(%s,%s,%s,%s)",[(ISO,r["ISU_CD"],r["market"],Jsonb(r)) for r in stocks])
                cur.executemany("INSERT INTO nova_volume_stage.market_index(day,market,payload) VALUES(%s,%s,%s)",[(ISO,r["market"],Jsonb(r)) for r in indices])
            verify(c,ISO,digest)
        evidence(c)
    with db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        check(c)
        evidence(c)
        result=verify(c,ISO,digest)
        if result["stock_rows"]!=n or result["index_rows"]!=2:
            raise ValueError("READBACK_COUNTS")
    return dict(state="EXISTING_SNAPSHOT_READBACK_OK" if old else "HISTORICAL_ARCHIVE_IMPORT_READBACK_OK",
        day=DAY,source_sha256=SOURCE_DIGEST,**result,claim_preserved=True,attempt_state_preserved="UNCERTAIN",
        provider_calls=0,historical_only=True,inventory_verified=False,prospective_receipt=False,orders_enabled=False,signal_authorized=False)

def main():
    if os.getenv("GITHUB_REPOSITORY")!="malmalll40-collab/nova-ai-trading-v3" or os.getenv("GITHUB_REF")!="refs/heads/main" or os.getenv("NOVA_ARCHIVE_IMPORT_DAY")!=DAY:
        raise ValueError("EXACT_REVIEWED_MAIN_ONLY")
    with connection(os.environ["NOVA_ARCHIVE_BRIDGE_SOURCE_DSN"],"neondb","nova_archive_bridge_reader") as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        c.execute("SET LOCAL statement_timeout='30s'")
        if c.execute("SELECT current_database(),current_user").fetchone()!=("neondb","nova_archive_bridge_reader"):
            raise ValueError("SOURCE_IDENTITY")
        row=c.execute("SELECT body,digest,stock_rows,summary FROM nova_krx_daily_v1.daily WHERE day=%s AND octet_length(body)<=2000000",(DAY,)).fetchone()
        if row is None or row[1]!=SOURCE_DIGEST or row[2]!=sum(COUNTS.values()) or row[3].get("market_counts")!=COUNTS:
            raise ValueError("PINNED_SOURCE_MISMATCH")
        stocks,indices,digest=prepare(row,DAY,datetime.now(KST))
    return insert_verified(lambda:connection(os.environ["NOVA_VOLUME_RESEARCH_DSN"],"nova_research","nova_volume_collector"),stocks,indices,digest,expected_counts=COUNTS)

if __name__=="__main__":
    try:print(json.dumps(main(),allow_nan=False),flush=True)
    except Exception as exc:
        from nova_sre import stage_failure
        print(json.dumps(dict(state="REVIEWED_IMPORT_BLOCKED",diagnostic=stage_failure(exc,"TARGET_APPEND"),provider_calls=0,orders_enabled=False),allow_nan=False),flush=True)
        raise SystemExit(1) from None
