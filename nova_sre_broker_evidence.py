"""Read-only broker incident comparison. A Kiwoom receipt never proves KIS completion."""
import hashlib,json
from datetime import date,datetime
from research_kis_quota_recovery_audit import classify,FIELDS

KIS_TABLE="public.nova_kis_shared_quota_v1"
KIWOOM_CLAIMS="public.nova_kiwoom_remaining_repeat_claim_v1"
KIWOOM_REPORTS="public.nova_kiwoom_remaining_repeat_report_v1"
MAX_BODY=200000

def kiwoom_receipt(row,now):
    day,attempt,claimed,observed,stored,digest,body=row
    if type(attempt) is not int or not 2<=attempt<=10 or type(day) is not date:
        return "INVALID"
    if observed is None and stored is None and digest is None and body is None:
        return "MISSING"
    try:
        if not claimed<=observed<=stored<=now or len(body)>MAX_BODY or len(body)==0:
            return "INVALID"
        raw=bytes(body)
        if hashlib.sha256(raw).hexdigest()!=digest:
            return "INVALID"
        from krx_publication import local
        if any(local(t).date()!=day for t in (claimed,observed,stored)):
            return "INVALID"
        q=json.loads(raw)
        if not isinstance(q,dict):return "INVALID"
        depth=q.get("depth",{})
        trades=q.get("trades",{})
        if not isinstance(depth,dict) or not isinstance(trades,dict):return "INVALID"
        if depth.get("state")=="DEPTH_SNAPSHOT_RESEARCH_ONLY" and trades.get("state")=="OBSERVED_EVENT_WINDOW_RESEARCH_ONLY" and trades.get("stream_connected") is True:
            return "DEPTH_AND_EVENT_RECEIPT"
        if depth.get("state")=="DEPTH_SNAPSHOT_RESEARCH_ONLY" and trades.get("state")=="CONNECTED_INSUFFICIENT_VALID_EVENTS" and trades.get("stream_connected") is True:
            return "DEPTH_ONLY_RECEIPT"
        return "OTHER_TERMINAL_REPORT"
    except (ValueError,TypeError,AttributeError,OverflowError):
        return "INVALID"

def compare(kis_rows,columns,kiwoom_rows,now,policy_cap):
    kis=classify(kis_rows,now=now,columns=columns)
    counts=dict.fromkeys(("DEPTH_AND_EVENT_RECEIPT","DEPTH_ONLY_RECEIPT","OTHER_TERMINAL_REPORT","MISSING","INVALID"),0)
    seen=set()
    for row in kiwoom_rows:
        key=(row[0],row[1])
        if key in seen:raise ValueError("DUPLICATE_KIWOOM_ATTEMPT")
        seen.add(key)
        counts[kiwoom_receipt(row,now)]+=1
    cap=policy_cap if type(policy_cap) is int and 1<=policy_cap<=100 else None
    action="PRESERVE_KIS_CLAIMS_REQUIRE_BOUND_TERMINAL_EVIDENCE"
    if kis["state"]=="NO_UNFINISHED_OBSERVED":
        action="VERIFY_ACCOUNT_ENTITLEMENT_AND_ALL_CONSUMER_COVERAGE"
    return dict(version="SRE_V0_4",state="BROKER_EVIDENCE_COMPARISON",kis=kis,
        kiwoom_receipt_counts=counts,internal_policy_cap=cap,
        unfinished_slots=len(kis_rows),internal_unfinished_cap_reached=cap is not None and len(kis_rows)>=cap,
        action=action,kiwoom_evidence_applies_to_kis=False,account_quota_verified=False,
        recovery_authorized=False,claim_release=False,provider_calls=0,db_write=False,orders_enabled=False,signal_authorized=False)

def inspect(dsn,day,*,connect=None):
    if type(day) is not date:raise ValueError("EXPLICIT_DAY")
    if connect is None:
        from psycopg import connect
    with connect(dsn,connect_timeout=5) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='5s'")
        if db.execute("SELECT current_database()").fetchone()!=("neondb",):raise ValueError("SOURCE_DATABASE")
        now=db.execute("SELECT clock_timestamp()").fetchone()[0]
        from krx_publication import local
        if day>local(now).date():raise ValueError("FUTURE_DAY")
        cols={x[0] for x in db.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='nova_kis_shared_quota_v1'").fetchall()}
        if not {"kind","finished_at"}<=cols:raise ValueError("KIS_SCHEMA")
        selected=[f for f in FIELDS if f in cols]
        rows=db.execute("SELECT "+",".join(selected)+" FROM "+KIS_TABLE+" WHERE finished_at IS NULL LIMIT 101").fetchall()
        if len(rows)>100:raise ValueError("KIS_AUDIT_CAP")
        cap=db.execute("SELECT cap FROM public.nova_kis_shared_policy_v1 WHERE singleton=1").fetchone()
        krows=db.execute(f"""SELECT c.day,c.attempt,c.claimed_at,r.observed_at,r.stored_at,r.digest,
            CASE WHEN octet_length(r.body)<=200000 THEN r.body ELSE NULL END
            FROM {KIWOOM_CLAIMS} c LEFT JOIN {KIWOOM_REPORTS} r USING(day,attempt)
            WHERE c.day=%s ORDER BY c.attempt LIMIT 10""",(day,)).fetchall()
        if len(krows)>9:raise ValueError("KIWOOM_AUDIT_CAP")
        return dict(compare([dict(zip(selected,r)) for r in rows],cols,krows,now,cap[0] if cap else None),review_day=day.isoformat())

if __name__=="__main__":
    import argparse,os
    p=argparse.ArgumentParser();p.add_argument("--day",required=True,type=date.fromisoformat);a=p.parse_args()
    try:print(json.dumps(inspect(os.environ["DATABASE_URL"],a.day),allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(state="BROKER_AUDIT_BLOCKED",error_type=type(exc).__name__,recovery_authorized=False,provider_calls=0,orders_enabled=False)))
        raise SystemExit(1) from None
