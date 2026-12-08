"""Read-only ETF fixed catch-up capacity diagnostic.

This is not a collector, schedule extension, retry authorization or data
integrity certificate. Expired slots cannot be recovered by changing clocks.
"""
from datetime import date,datetime,time
from krx_publication import local
from forward_shadow.etf_catchup import CATCHUP_SESSIONS,MAX_PER_SESSION,RECOVERY_SESSION,REVIEW_SESSIONS
from nova_aae_max_stock_append import DAYS
from forward_shadow.etf_daily import CONTINUOUS_START

def assess(now,stored,attempts,verified_sessions):
    now=local(now);today=now.strftime('%Y%m%d')
    base=dict(state='UNCONFIRMED',provider_calls=0,db_write=False,activation_authorized=False,
        orders_enabled=False,signal_authorized=False,receipt_content_verified=False,
        schedule_execution_guaranteed=False,continuous_start=CONTINUOUS_START)
    if not isinstance(stored,(list,tuple)) or list(stored)!=sorted(set(stored)):
        raise ValueError('STORED_IDENTITY')
    if any(type(x) is not str or date.fromisoformat(x).strftime('%Y%m%d')!=x for x in stored):
        raise ValueError('STORED_DATE')
    sessions=set(verified_sessions)
    prefix=[d for d in stored if d<=DAYS[-1]]
    if prefix!=list(DAYS[:len(prefix)]):
        return dict(base,state='PREFIX_GAP_REVIEW_REQUIRED')
    missing=list(DAYS[len(prefix):])
    if not missing:
        return dict(base,state='PREFIX_METADATA_COMPLETE',missing_prefix_days=[],capacity_shortfall=0,
            continuous_content_verification_required=True)
    if not prefix or attempts.get('20261207')!='STORED':
        return dict(base,state='ORIGINAL_PILOT_UNCONFIRMED',missing_prefix_days=missing)
    if any(v=='CLAIMED' for v in attempts.values()) or any(attempts.get(d)=='FAILED' for d in REVIEW_SESSIONS):
        return dict(base,state='CLAIM_OR_FAILURE_REVIEW_REQUIRED',missing_prefix_days=missing)
    slots=[]
    for d in CATCHUP_SESSIONS:
        if d not in sessions or d in attempts or d<today:continue
        if d==today and now.time()>=time(22):continue
        slots.append(d)
    cap=len(slots)*MAX_PER_SESSION
    short=max(0,len(missing)-cap)
    return dict(base,state='RECOVERY_PLAN_REQUIRED' if short else 'EXISTING_CAPACITY_SUFFICIENT',
        missing_prefix_days=missing,remaining_fixed_session_days=slots,max_remaining_requests=cap,
        max_requests_per_session=MAX_PER_SESSION,capacity_shortfall=short,
        minimum_additional_sessions=(short+MAX_PER_SESSION-1)//MAX_PER_SESSION,
        optional_recovery_session=RECOVERY_SESSION,optional_recovery_requires_explicit_enable=True,
        continuous_prefix_gate_blocks_now=True)

def read(dsn,now):
    import psycopg
    from krx_calendar_verified import get_krx_session_dates
    sessions=[d.strftime('%Y%m%d') for d in get_krx_session_dates(date.fromisoformat(DAYS[0]),date.fromisoformat(CONTINUOUS_START))]
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        c.execute("SET LOCAL statement_timeout='5s'")
        if c.execute('SELECT current_database()').fetchone()!=('neondb',):raise ValueError('DB_SCOPE')
        stored=[r[0] for r in c.execute('SELECT day FROM nova_aae_etf_daily_v1.daily ORDER BY day').fetchall()]
        rows=c.execute('SELECT session_day,state FROM nova_aae_etf_daily_v1.attempt ORDER BY session_day').fetchall()
        if len(dict(rows))!=len(rows):raise ValueError('ATTEMPT_IDENTITY')
        return assess(now,stored,dict(rows),sessions)

if __name__=='__main__':
    import argparse,json,os
    from datetime import datetime
    from krx_publication import KST
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--read-only',action='store_true');args=p.parse_args()
    if not args.read_only:p.error('Explicit --read-only required')
    try:print(json.dumps(read(os.environ['DATABASE_URL'],datetime.now(KST)),allow_nan=False))
    except Exception:raise SystemExit('ETF_RECOVERY_READINESS_UNAVAILABLE') from None
