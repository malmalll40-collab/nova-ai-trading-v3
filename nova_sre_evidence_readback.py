"""Read-only SRE evidence inventory; a green workflow is not stored evidence.

Use existing dedicated credentials, no additional permissions, provider I/O,
schedule, recovery authorization, or raw payload output. Metadata only.
"""
import json
import os
import sys
from datetime import date
from research_db_endpoint import direct_candidate

# Fixed internal identifiers only, never derived from arguments or SQL input.
GROUPS={
    "research":(
        ("ATR","NOVA_ATR_WRITER_DSN","nova_atr_writer","nova_atr_forward_v1.evidence","entry_day",True),
        ("ATR_DOWN","NOVA_ATR_WRITER_DSN","nova_atr_writer","nova_atr_down_v1.evidence","entry_day",True),
        ("EVOLUTION","NOVA_EVOLUTION_WRITER_DSN","nova_evolution_writer","nova_evolution_forward_v1.evidence","entry_day",True),
        ("RRE","NOVA_RRE_COMMITMENT_WRITER_DSN","nova_rre_commitment_writer","nova_rre_commitment_v1.receipt","entry_day",False),
        ("PAPER_DEPTH","NOVA_PAPER_DEPTH_WRITER_DSN","nova_paper_depth_writer","nova_paper_depth_v1.entry_evidence","entry_day",False)),
    "collection":(
        ("BREADTH","NOVA_BREADTH_WRITER_DSN","nova_breadth_writer","nova_breadth_forward_v1.evidence","entry_day",True),
        ("UNIFIED","NOVA_UNIFIED_ARCHIVE_WRITER_DSN","nova_unified_forward_writer","nova_unified_forward_v1.daily_review","decision_day",False)),
}
SAFE=dict(db_write=False,provider_calls=0,orders_enabled=False,
          execution_authorized=False,recovery_authorized=False,
          independent_observation_verified=False)

def inspect(conn,spec):
    if not any(spec in group for group in GROUPS.values()):
        raise ValueError("SCOPE")
    lane,_,role,table,daycol,preopen=spec
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    conn.execute("SET LOCAL statement_timeout='5s'")
    conn.execute("SET LOCAL lock_timeout='2s'")
    if conn.execute("SELECT current_database(),current_user,session_user").fetchone()!=("nova_research",role,role):
        raise ValueError("IDENTITY")
    today=conn.execute("SELECT (clock_timestamp() AT TIME ZONE 'Asia/Seoul')::date").fetchone()[0]
    if type(today) is not date:
        raise ValueError("CLOCK")
    # Do not infer that every calendar date or every research lane is due.
    bad="count(*) FILTER (WHERE stored_at IS NULL OR entry_open IS NULL OR stored_at>=entry_open)" if preopen else "NULL::bigint"
    query=(f"SELECT count(*),max({daycol}),count(*) FILTER (WHERE {daycol}=%s),"
           f"count(*) FILTER (WHERE {daycol}>%s),{bad} "
           f"FROM {table} WHERE {daycol}>=%s::date - 29")
    n,latest,current,future,late=conn.execute(query,(today,today,today)).fetchone()
    if (any(type(v) is not int or v<0 for v in (n,current,future))
        or current+future>n or (n==0 and latest is not None)
        or (n>0 and type(latest) is not date)
        or (preopen and (type(late) is not int or not 0<=late<=n))
        or (not preopen and late is not None)):
        raise ValueError("METADATA")
    state=("METADATA_ANOMALY" if future or (preopen and late) else
           "TODAY_ROW_PRESENT" if current else
           "NO_TODAY_ROW")
    return dict(lane=lane,state=state,as_of_kst=today.isoformat(),
                window_calendar_days=30,recent_rows=n,
                latest_day=latest.isoformat() if latest else None,
                today_rows=current,future_rows=future,
                preopen_timestamp_violations=late,
                due_day_verified=False,content_digest_verified=False)

def audit(group,*,env=None,connect=None):
    if group not in GROUPS:
        raise ValueError("SCOPE")
    env=os.environ if env is None else env
    if connect is None:
        import psycopg
        connect=psycopg.connect
    rows=[]
    for spec in GROUPS[group]:
        lane,name,*_=spec
        dsn=env.get(name,"")
        if not isinstance(dsn,str) or direct_candidate(dsn) is None:
            rows.append(dict(lane=lane,state="CONNECTION_UNVERIFIED"))
            continue
        try:
            with connect(dsn,connect_timeout=5,prepare_threshold=None) as conn:
                rows.append(inspect(conn,spec))
        except Exception:
            rows.append(dict(lane=lane,state="READBACK_BLOCKED"))
    complete=all(q["state"] in ("TODAY_ROW_PRESENT","NO_TODAY_ROW") for q in rows)
    return dict(SAFE,scope=group,state="METADATA_READBACK_OK" if complete else "METADATA_REVIEW_REQUIRED",
                lanes=rows,workflow_success_is_not_evidence=True)

if __name__=="__main__":
    if (len(sys.argv)!=2 or sys.argv[1] not in GROUPS or
        os.getenv("GITHUB_REPOSITORY")!="malmalll40-collab/nova-ai-trading-v3" or
        os.getenv("GITHUB_REF")!="refs/heads/main" or
        os.getenv("GITHUB_EVENT_NAME") not in ("push","workflow_dispatch") or
        os.getenv("GITHUB_RUN_ATTEMPT")!="1"):
        raise SystemExit("TRUSTED_MAIN")
    q=audit(sys.argv[1])
    print("NOVA_SRE_EVIDENCE_READBACK",json.dumps(q,allow_nan=False),flush=True)
    if q["state"]!="METADATA_READBACK_OK":
        raise SystemExit(1)
