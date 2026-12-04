"""Reviewed one-day historical import; no provider requests or signal backfill."""
import hashlib
import json
import os
from research_energy_pro.archive_bridge_dec03 import DAY, ISO, SOURCE_DIGEST, connection, transform
from research_v30.volume_daily_stage import canonical, verify
from psycopg.types.json import Jsonb

# Target digest is derived from the pinned, verified source in main().
REVIEWED_RUN = 47284689174

def insert_verified(db, stocks, indices, digest, *, expected_digest, expected_count=2772):
    if digest != expected_digest or len(stocks) != expected_count or len(indices) != 2:
        raise ValueError("reviewed shape or digest")
    if hashlib.sha256(canonical({"stocks":stocks,"indices":indices}).encode()).hexdigest() != digest:
        raise ValueError("payload digest")
    if any(r["BAS_DD"] != DAY for r in stocks) or any(r["day"] != DAY for r in indices):
        raise ValueError("date")
    def check(c):
        if c.execute("SELECT current_database(),current_user").fetchone() != ("nova_research","nova_volume_collector"):
            raise ValueError("target role")
        c.execute("SET LOCAL statement_timeout='60s'")
        c.execute("SET LOCAL lock_timeout='10s'")
    with db() as c:
        check(c)
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",("nova-volume-window:"+ISO,))
        if c.execute("SELECT 1 FROM nova_energy_pro_draft.daily_draft WHERE day=%s",(ISO,)).fetchone():
            raise ValueError("unexpected existing draft")
        attempts=c.execute("SELECT attempt_no,state FROM nova_volume_stage.window_attempt WHERE day=%s ORDER BY attempt_no",(ISO,)).fetchall()
        if attempts != [(1,"PUBLICATION_PENDING"),(2,"PUBLICATION_PENDING")]:
            raise ValueError("reviewed attempts changed")
        old=c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(ISO,)).fetchone()
        if old:
            if old[0] != digest:
                raise ValueError("immutable conflict")
            verify(c,ISO,digest)
        else:
            c.execute("INSERT INTO nova_volume_stage.snapshot(day,digest) VALUES(%s,%s)",(ISO,digest))
            with c.cursor() as cur:
                cur.executemany("INSERT INTO nova_volume_stage.stock(day,code,market,payload) VALUES(%s,%s,%s,%s)",[(ISO,r["ISU_CD"],r["market"],Jsonb(r)) for r in stocks])
                cur.executemany("INSERT INTO nova_volume_stage.market_index(day,market,payload) VALUES(%s,%s,%s)",[(ISO,r["market"],Jsonb(r)) for r in indices])
            verify(c,ISO,digest)
    with db() as c:
        c.execute("SET TRANSACTION READ ONLY")
        check(c)
        result=verify(c,ISO,digest)
        if result["stock_rows"] != expected_count or result["index_rows"] != 2:
            raise ValueError("readback count")
        if c.execute("SELECT 1 FROM nova_energy_pro_draft.daily_draft WHERE day=%s",(ISO,)).fetchone():
            raise ValueError("unexpected draft")
    return dict(status="EXISTING_SNAPSHOT_READBACK_OK" if old else "HISTORICAL_ARCHIVE_IMPORT_READBACK_OK",
                day=DAY,reviewed_run=REVIEWED_RUN,source_sha256=SOURCE_DIGEST,**result,
                provider_calls=0,historical_only=True,inventory_verified=False,prospective_receipt=False,orders_enabled=False)

def main():
    if os.getenv("GITHUB_REPOSITORY") != "malmalll40-collab/nova-ai-trading-v3" or os.getenv("GITHUB_REF") != "refs/heads/main" or os.getenv("NOVA_ARCHIVE_IMPORT_DAY") != DAY:
        raise ValueError("exact reviewed main import only")
    with connection(os.environ["NOVA_ARCHIVE_BRIDGE_SOURCE_DSN"],"neondb","nova_archive_bridge_reader") as c:
        c.execute("SET TRANSACTION READ ONLY")
        c.execute("SET LOCAL statement_timeout='30s'")
        if c.execute("SELECT current_database(),current_user").fetchone() != ("neondb","nova_archive_bridge_reader"):
            raise ValueError("source role")
        row=c.execute("SELECT body,digest,summary,stock_rows FROM nova_krx_daily_v1.daily WHERE day=%s",(DAY,)).fetchone()
        if not row:
            raise ValueError("source missing")
        stocks,indices,digest=transform(bytes(row[0]),row[1],row[2],row[3])
    return insert_verified(lambda:connection(os.environ["NOVA_VOLUME_RESEARCH_DSN"],"nova_research","nova_volume_collector"),stocks,indices,digest,expected_digest=digest)

if __name__=="__main__":
    try:
        print(json.dumps(main(),allow_nan=False))
    except Exception as e:
        print("ARCHIVE_IMPORT_BLOCKED_OR_UNCERTAIN:",type(e).__name__)
        raise SystemExit(1) from None
