"""Read-only queue preflight. No provider traffic, credential disclosure or writes."""
import json, os
from datetime import date
from nova_program_history_cloud import SYMBOLS, windows
QUERY="SELECT symbol,earliest_date,asof,receipt_count,state FROM nova_program_research_v1.history_queue_v1"
def check(rows,days,env):
    expected={(s,date.fromisoformat(w[-1])):date.fromisoformat(w[0]) for s in SYMBOLS for w in days}
    if len(expected)!=120:raise ValueError("CALENDAR_SIZE")
    seen=set()
    recorded=pending=review=0
    for s,start,end,n,state in rows:
        k=(s,end)
        if k not in expected or expected[k]!=start or k in seen:
            raise ValueError("QUEUE_IDENTITY")
        seen.add(k)
        if state=="SUMMARY_RECORDED" and n==1:recorded+=1
        elif state=="PENDING" and n==0:pending+=1
        else:review+=1
    if seen!=set(expected):raise ValueError("QUEUE_INCOMPLETE")
    gates={k:env.get(k)=="1" for k in ("NOVA_PROGRAM_CLOUD_ENABLED","NOVA_PROGRAM_PRIVATE_SUMMARY_GRANT","NOVA_PROGRAM_EGRESS_AUTHORIZED")}
    credentials_configured=all(bool(env.get(k)) for k in ("KIWOOM_APP_KEY","KIWOOM_APP_SECRET"))
    return dict(total_windows=120,summary_recorded=recorded,pending=pending,review_required=review,
                config_flags=gates,credentials_configured=credentials_configured,
                configuration_ready=not review and all(gates.values()) and credentials_configured,
                actual_provider_connection_verified=False,provider_calls=0,research_only=True,
                orders_enabled=False,live_promotion_authorized=False)
def preflight(conn,env):
    return check(conn.execute(QUERY).fetchall(),windows(),env)
def main():
    import psycopg
    try:
        with psycopg.connect(os.environ["DATABASE_URL"],autocommit=False,connect_timeout=8) as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            print(json.dumps(preflight(conn,os.environ)))
    except Exception as e:
        print("PREFLIGHT_STOPPED:",type(e).__name__)
        raise SystemExit(2) from None
if __name__=="__main__":main()
