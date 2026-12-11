"""External SRE evening watchdog: dry-run default, no data/provider/order writes.

This bypasses GitHub cron delivery only; the Actions API and runner remain
dependencies. No direct audit runner invocation outside its original workflow.
A durable Neon claim means even an ambiguous dispatch is never retried.
"""
import argparse,json,os
from datetime import datetime,time,timedelta,timezone
from urllib.parse import urlencode
from krx_publication import KST,local
from nova_sre_night_audit import PRIMARY,BACKUP,decide,api_get
from nova_sre_krx_watchdog import github,ACTIVE

ROLE="nova_sre_night_claim_writer"
TABLE="nova_sre_night_v2.claim"
SAFETY=dict(provider_calls=0,orders_enabled=False,signal_authorized=False,
            observation_write=False,independent_observation_verified=False,
            claim_release=False,automatic_retry=False)
def window(now):
    now=local(now)
    return time(22,35)<=now.time()<time(23,20)
def result(lane,state,*,requested=False,claim_written=False,now=None):
    return dict(version="SRE_INDEPENDENT_NIGHT_V2",lane=lane,state=state,
                checked_kst=local(now).isoformat() if now else None,
                dispatch_requested=requested,claim_written=claim_written,**SAFETY)

def dispatched_window(expected_day,now,mode,is_session):
    """Receiver-side guard, distinct from the sender's shorter window."""
    now=local(now)
    return (mode=="outcomes" and expected_day==now.date().isoformat()
            and "2026-12-11"<=expected_day<="2026-12-30"
            and time(22,35)<=now.time()<time(23,45)
            and is_session(now.date()))

def inspect(lane,now,token,is_session):
    def get(path,query):return api_get(path,query,token)
    # Explicit global active-run check, including runs older than decide's
    # lookback. Unknown/incomplete status is a hold, not permission.
    for wf in (PRIMARY[lane],BACKUP):
        meta=github(token,"/actions/workflows/"+wf)
        if meta.get("state")!="active" or meta.get("path")!=".github/workflows/"+wf:
            return "WORKFLOW_UNAVAILABLE"
        for status in sorted(ACTIVE):
            q=get("actions/workflows/"+wf+"/runs",dict(branch="main",status=status,per_page=1))
            n=q.get("total_count")
            if type(n) is not int or n<0:raise ValueError("ACTIVE_INVENTORY")
            if n:return "ACTIVE_RUN_HOLD"
    return decide(lane,now,-1,get,is_session)

def claim(dsn,lane,now):
    import psycopg
    from psycopg.conninfo import conninfo_to_dict
    cfg=conninfo_to_dict(dsn)
    if cfg.get("dbname")!="nova_research" or cfg.get("user")!=ROLE or not cfg.get("password") or not cfg.get("host","").endswith(".neon.tech") or "," in cfg["host"] or cfg.get("hostaddr") or cfg.get("sslmode") not in ("require","verify-ca","verify-full"):
        raise ValueError("CLAIM_CONFIG")
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute("SET LOCAL statement_timeout='5s'")
        c.execute("SET LOCAL lock_timeout='2s'")
        if c.execute("SELECT current_database(),current_user").fetchone()!=("nova_research",ROLE):raise ValueError("CLAIM_IDENTITY")
        if c.execute("""SELECT rolcanlogin AND NOT(rolinherit OR rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
             AND NOT EXISTS(SELECT 1 FROM pg_auth_members WHERE member=r.oid)
             AND has_schema_privilege(current_user,'nova_sre_night_v2','USAGE')
             AND NOT has_schema_privilege(current_user,'nova_sre_night_v2','CREATE')
             AND has_table_privilege(current_user,'nova_sre_night_v2.claim','SELECT')
             AND NOT has_any_column_privilege(current_user,'nova_sre_night_v2.claim','UPDATE')
             AND NOT has_table_privilege(current_user,'nova_sre_night_v2.claim','DELETE,TRUNCATE,TRIGGER,REFERENCES')
             AND (SELECT array_agg(attname::text ORDER BY attname::text) FROM pg_attribute WHERE attrelid='nova_sre_night_v2.claim'::regclass AND attnum>0 AND NOT attisdropped AND has_column_privilege(current_user,attrelid,attnum,'INSERT'))=ARRAY['day','lane']::text[]
             AND NOT EXISTS(SELECT 1 FROM pg_class t JOIN pg_namespace n ON n.oid=t.relnamespace WHERE n.nspname NOT IN ('pg_catalog','information_schema','nova_sre_night_v2') AND left(n.nspname,8)<>'pg_toast' AND t.relkind IN ('r','p','v','m','f') AND (has_table_privilege(current_user,t.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES') OR has_any_column_privilege(current_user,t.oid,'SELECT,INSERT,UPDATE,REFERENCES')))
             FROM pg_roles r WHERE rolname=current_user""").fetchone()!=(True,):
            raise ValueError("CLAIM_PERMISSIONS")
        actual=local(c.execute("SELECT clock_timestamp()").fetchone()[0])
        if not window(actual) or actual.date()!=now.date() or abs((actual-local(now)).total_seconds())>30:
            raise ValueError("CLAIM_CLOCK")
        row=c.execute(f"INSERT INTO {TABLE}(day,lane) VALUES(%s,%s) ON CONFLICT DO NOTHING RETURNING lane",(actual.date(),lane)).fetchone()
    # Only successful commit permits dispatch. The unique key survives host loss.
    return row==(lane,)

def run(lane,*,dispatch=False,env=None,clock=None,is_session=None,observer=inspect,claimant=claim,sender=github):
    if lane not in PRIMARY:raise ValueError("LANE")
    env=os.environ if env is None else env
    clock=clock or (lambda:datetime.now(KST))
    now=local(clock())
    def out(state,requested=False,written=False):return result(lane,state,requested=requested,claim_written=written,now=now)
    if not window(now):return out("OUTSIDE_INDEPENDENT_WINDOW")
    # Current reviewed cohort only. Extension needs a separately reviewed calendar.
    if not "2026-12-11"<=now.date().isoformat()<="2026-12-30":return out("CALENDAR_EXTENSION_REQUIRED")
    if is_session is None:
        from nova_atr_reviewed_calendar import reviewed_sessions
        is_session=lambda d:d in reviewed_sessions(d-timedelta(days=7),d)
    token=env.get("NOVA_SRE_NIGHT_ACTIONS_TOKEN")
    if not token:return out("ACTIONS_CREDENTIAL_NOT_READY")
    try:
        if not is_session(now.date()):return out("NON_SESSION")
        state=observer(lane,now,token,is_session)
        if state!="NO_RECEIPT_READ_ONLY_FALLBACK":return out(state)
        if not dispatch or env.get("NOVA_SRE_NIGHT_DISPATCH_ENABLED")!="1":
            return out("DRY_RUN_AUDIT_MISSING")
        dsn=env.get("NOVA_SRE_NIGHT_CLAIM_DSN")
        if not dsn:return out("CLAIM_CREDENTIAL_NOT_READY")
        fresh=local(clock())
        if fresh.date()!=now.date() or not window(fresh):return out("WINDOW_CLOSED")
        if not claimant(dsn,lane,fresh):return out("DURABLE_CLAIM_EXISTS")
    except Exception:
        # Claim transaction outcome can be ambiguous; do not retry.
        return out("READ_OR_CLAIM_UNCONFIRMED",written=None)
    try:
        fresh=local(clock())
        if fresh.date()!=now.date() or not window(fresh):return out("CLAIMED_WINDOW_CLOSED",written=True)
        state=observer(lane,fresh,token,is_session)
        if state!="NO_RECEIPT_READ_ONLY_FALLBACK":return out("CLAIMED_"+state,written=True)
        fresh=local(clock())
        if fresh.date()!=now.date() or not window(fresh):return out("CLAIMED_WINDOW_CLOSED",written=True)
        ok=sender(token,"/actions/workflows/"+PRIMARY[lane]+"/dispatches",{"ref":"main","inputs":{"mode":"outcomes","sre_day":now.date().isoformat()}})
        return out("DISPATCH_ACCEPTED_NOT_AUDIT" if ok is True else "DISPATCH_UNCONFIRMED",True,True)
    except Exception:
        return out("CLAIMED_RESULT_UNCONFIRMED",None,True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("lane",choices=tuple(PRIMARY));p.add_argument("--dispatch",action="store_true");a=p.parse_args()
    print(json.dumps(run(a.lane,dispatch=a.dispatch),allow_nan=False),flush=True)
