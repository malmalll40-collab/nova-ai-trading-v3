"""Manual historical recovery only; never changes signals or orders.
Requires the reviewed pinned research_v30 package on PYTHONPATH.
No DDL at runtime, no deletion of the original attempt ledger.
"""
import argparse
import json
import os
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
# Explicit reviewed evidence: run 46530094760, PublicationPending, 2026-12-01 KST.
DAY = "2026-11-30"
SOURCE_RUN = "46530094760"
ORIGINAL_CLAIM = datetime.fromisoformat("2026-11-30T22:44:59.297277+00:00")
MAX_ATTEMPTS = 2
MIN_INTERVAL = timedelta(hours=2)

def next_attempt(rows, now):
    """Rows are (attempt_no, state, finished_at), ordered ascending."""
    if [r[0] for r in rows] != list(range(1, len(rows)+1)):
        return None
    if len(rows) >= MAX_ATTEMPTS:
        return None
    if rows:
        if any(r[1] != "PUBLICATION_PENDING" or r[2] is None for r in rows):
            return None
        if now - rows[-1][2] < MIN_INTERVAL:
            return None
    return len(rows)+1

def recover(dsn, key, requested_day, source_run):
    from psycopg import connect
    from psycopg.conninfo import conninfo_to_dict
    from psycopg.types.json import Jsonb
    from research_v30.forward_krx_daily import PublicationPending
    from research_v30.volume_daily_stage import collect, verify
    if requested_day != DAY or source_run != SOURCE_RUN:
        raise ValueError("unreviewed recovery target")
    if date.fromisoformat(DAY) >= datetime.now(KST).date() or not key:
        raise ValueError("completed session and key required")
    p = conninfo_to_dict(dsn)
    if (p.get("dbname") != "nova_research" or p.get("user") != "nova_volume_collector"
        or not p.get("host","").endswith(".neon.tech") or "," in p.get("host","")
        or p.get("hostaddr") or p.get("sslmode") not in ("require","verify-ca","verify-full")):
        raise ValueError("restricted TLS connection required")
    def db():
        return connect(dsn, connect_timeout=10)
    return _recover(db, key, collect, verify, PublicationPending, Jsonb)

def _recover(db, key, collect, verify, PublicationPending, Jsonb):
    """Transaction core; injected providers are used only by offline integration checks."""
    def check(c):
        if c.execute("SELECT current_database(),current_user").fetchone() != ("nova_research","nova_volume_collector"):
            raise ValueError("database identity")
        c.execute("SET LOCAL statement_timeout='60s'")
    # The old collector refuses any further request for this permanently claimed day.
    # Recovery workers share a transaction lock and persist a new claim before HTTP.
    with db() as c:
        check(c)
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",("nova-volume-recovery:"+DAY,))
        old = c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(DAY,)).fetchone()
        if old:
            return dict(status="EXISTING_SNAPSHOT_READBACK_OK", **verify(c,DAY,old[0]))
        claim = c.execute("SELECT claimed_at FROM nova_volume_stage.collection_attempt WHERE day=%s",(DAY,)).fetchone()
        if not claim or claim[0] != ORIGINAL_CLAIM:
            raise ValueError("original claim evidence mismatch")
        rows = c.execute("SELECT attempt_no,state,finished_at FROM nova_volume_stage.publication_recovery WHERE day=%s ORDER BY attempt_no",(DAY,)).fetchall()
        n = next_attempt(rows,datetime.now(timezone.utc))
        if n is None:
            return dict(status="RECOVERY_BLOCKED_BY_LEDGER")
        c.execute("INSERT INTO nova_volume_stage.publication_recovery(day,attempt_no,source_run,state) VALUES(%s,%s,%s,'CLAIMED')",(DAY,n,SOURCE_RUN))
    def finish(c, state):
        changed = c.execute("UPDATE nova_volume_stage.publication_recovery SET state=%s,finished_at=now() WHERE day=%s AND attempt_no=%s AND state='CLAIMED'",(state,DAY,n)).rowcount
        if changed != 1:
            raise ValueError("recovery claim lost")
    try:
        stocks,indices,digest = collect(DAY.replace("-",""),key)
    except PublicationPending:
        with db() as c:
            check(c)
            finish(c,"PUBLICATION_PENDING")
        return dict(status="PUBLICATION_PENDING",attempt=n)
    except Exception:
        # A crash or unclassified error must not permit automatic retry.
        with db() as c:
            check(c)
            finish(c,"UNCERTAIN")
        return dict(status="RECOVERY_UNCERTAIN",attempt=n)
    with db() as c:
        check(c)
        c.execute("INSERT INTO nova_volume_stage.snapshot(day,digest) VALUES(%s,%s)",(DAY,digest))
        with c.cursor() as cur:
            cur.executemany("INSERT INTO nova_volume_stage.stock(day,code,market,payload) VALUES(%s,%s,%s,%s)",[(DAY,r["ISU_CD"],r["market"],Jsonb(r)) for r in stocks])
            cur.executemany("INSERT INTO nova_volume_stage.market_index(day,market,payload) VALUES(%s,%s,%s)",[(DAY,r["market"],Jsonb(r)) for r in indices])
        verify(c,DAY,digest)
        finish(c,"COMMITTED")
    with db() as c:
        c.execute("SET TRANSACTION READ ONLY")
        check(c)
        result=verify(c,DAY,digest)
    return dict(status="HISTORICAL_RECOVERY_READBACK_OK",attempt=n,**result)

def self_test():
    now=datetime(2026,12,1,3,tzinfo=timezone.utc)
    old=now-timedelta(hours=3)
    cases=[
      ([],1), ([(1,"PUBLICATION_PENDING",old)],2),
      ([(1,"PUBLICATION_PENDING",now)],None),
      ([(1,"CLAIMED",None)],None), ([(1,"UNCERTAIN",old)],None),
      ([(1,"COMMITTED",old)],None),
      ([(1,"PUBLICATION_PENDING",old),(2,"PUBLICATION_PENDING",old)],None),
      ([(2,"PUBLICATION_PENDING",old)],None),
      ([(1,"PUBLICATION_PENDING",None)],None),
    ]
    for rows,expected in cases:
        assert next_attempt(rows,now)==expected, (rows,expected)
    print("9 synthetic retry-policy cases passed; no remote IO")

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--self-test",action="store_true")
    a.add_argument("--day")
    a.add_argument("--source-run")
    args=a.parse_args()
    if args.self_test:
        self_test()
        return
    try:
        result=recover(os.environ["NOVA_VOLUME_RESEARCH_DSN"],os.environ["NOVA_KRX_AUTH_KEY"],args.day,args.source_run)
    except Exception as exc:
        result=dict(status="RECOVERY_BLOCKED_OR_UNCERTAIN",error_type=type(exc).__name__)
    result.update(orders_enabled=False,prospective_activation=False)
    print(json.dumps(result))
    if result["status"] not in ("HISTORICAL_RECOVERY_READBACK_OK","EXISTING_SNAPSHOT_READBACK_OK"):
        raise SystemExit(1)

if __name__=="__main__":
    main()
