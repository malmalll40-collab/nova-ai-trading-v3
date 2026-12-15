"""Bounded read-only snapshot integrity and scoped SQL-performance audit.

Reuse the existing canonical snapshot verifier; no provider requests, writes,
inventory certification, calendar certification, promotion or order permission.
Only summary counts are emitted. Use existing restricted collection credential.
"""
import json
import os
from datetime import date
from research_db_endpoint import direct_candidate
from research_v30.volume_daily_stage import verify

MAX_DAYS = 30
MAX_DAY_ROWS = 5000
MAX_TOTAL_BYTES = 32 * 1024 * 1024
SAFE = dict(db_write=False, provider_calls=0, orders_enabled=False,
            execution_authorized=False, inventory_certified=False,
            calendar_certified=False)

def inspect(conn, *, verifier=verify):
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    conn.execute("SET LOCAL statement_timeout = '15s'")
    conn.execute("SET LOCAL lock_timeout = '2s'")
    if conn.execute("SELECT current_database(),current_user,session_user").fetchone() != (
        "nova_research","nova_volume_collector","nova_volume_collector"):
        raise ValueError("IDENTITY")
    selected = conn.execute(
        "SELECT day,inventory_verified FROM nova_volume_stage.snapshot "
        "WHERE day < (clock_timestamp() AT TIME ZONE 'Asia/Seoul')::date "
        "ORDER BY day DESC LIMIT %s", (MAX_DAYS+1,)).fetchall()
    if len(selected)>MAX_DAYS+1:
        raise ValueError("LIMIT")
    limited = len(selected)>MAX_DAYS
    selected = selected[:MAX_DAYS]
    if not selected:
        return dict(SAFE,state="NO_COMPLETED_SNAPSHOTS",days_checked=0,scope_limited=False)
    if any(type(d) is not date or type(v) is not bool for d,v in selected):
        raise ValueError("MANIFEST")
    days = [d for d,_ in selected]
    if days != sorted(set(days),reverse=True):
        raise ValueError("MANIFEST")
    # Bound materialization of full payloads before invoking existing verifier.
    sizes = conn.execute(
        "SELECT day,count(*),coalesce(sum(octet_length(payload::text)),0) "
        "FROM nova_volume_stage.stock WHERE day=ANY(%s) GROUP BY day",
        (days,)).fetchall()
    indexes = conn.execute(
        "SELECT day,count(*),coalesce(sum(octet_length(payload::text)),0) "
        "FROM nova_volume_stage.market_index WHERE day=ANY(%s) GROUP BY day",
        (days,)).fetchall()
    def check_sizes(rows, limit):
        result={}
        for d,n,b in rows:
            if d not in days or d in result or type(n) is not int or type(b) is not int or not 0<n<=limit or not 0<=b<=MAX_TOTAL_BYTES:
                raise ValueError("BOUNDS")
            result[d]=(n,b)
        if set(result)!=set(days):
            raise ValueError("INCOMPLETE")
        return result
    stocks=check_sizes(sizes,MAX_DAY_ROWS)
    idx=check_sizes(indexes,2)
    payload_bytes=sum(b for n,b in stocks.values())+sum(b for n,b in idx.values())
    if payload_bytes>MAX_TOTAL_BYTES:
        return dict(SAFE,state="PAYLOAD_LIMIT_EXCEEDED",days_checked=0,scope_limited=limited)
    checked=[]
    for d,inventory in selected:
        # Current frozen verifier intentionally rejects independently certified
        # manifests. Never silently relax that policy or rewrite a digest.
        if inventory:
            return dict(SAFE,state="UNSUPPORTED_CERTIFIED_MANIFEST",days_checked=len(checked),scope_limited=limited)
        if idx[d][0]!=2:
            raise ValueError("INDEX_COUNT")
        result=verifier(conn,d.isoformat())
        if result["stock_rows"]!=stocks[d][0] or result["index_rows"]!=2:
            raise ValueError("READBACK_COUNT")
        checked.append(dict(day=d.isoformat(),stock_rows=stocks[d][0],index_rows=2))
    return dict(SAFE,state="STORED_PAYLOAD_DIGESTS_OK",days_checked=len(checked),
                scope_limited=limited,stock_rows=sum(x["stock_rows"] for x in checked),
                index_rows=sum(x["index_rows"] for x in checked),payload_bytes=payload_bytes,
                snapshots=checked)

def run(dsn,*,connect=None,reader=inspect):
    if not isinstance(dsn,str) or direct_candidate(dsn) is None:
        return dict(SAFE,state="CONNECTION_UNVERIFIED",days_checked=0)
    if connect is None:
        import psycopg
        connect=psycopg.connect
    try:
        with connect(dsn,connect_timeout=5,prepare_threshold=None) as conn:
            return reader(conn)
    except Exception:
        return dict(SAFE,state="AUDIT_BLOCKED",days_checked=0)

if __name__=="__main__":
    if (os.getenv("GITHUB_REPOSITORY")!="malmalll40-collab/nova-ai-trading-v3" or
        os.getenv("GITHUB_REF")!="refs/heads/main" or
        os.getenv("GITHUB_EVENT_NAME") not in ("push","workflow_dispatch") or
        os.getenv("GITHUB_RUN_ATTEMPT")!="1"):
        raise SystemExit("TRUSTED_MAIN")
    report=run(os.getenv("NOVA_VOLUME_RESEARCH_DSN",""))
    print("NOVA_RESEARCH_DB_INTEGRITY",json.dumps(report,allow_nan=False),flush=True)
    if report["state"]!="STORED_PAYLOAD_DIGESTS_OK":
        raise SystemExit(1)
