"""Fail-closed freshness for current recommendations, separate from research.
All dates are exchange-session labels, not last request timestamps. No quotes,
secrets, or provider payloads are exposed. The calendar is XKRX (not a claim of
independent exchange-calendar reconciliation).
"""
from datetime import datetime, time as walltime
import os
import re
import threading
import time
from zoneinfo import ZoneInfo
from krx_calendar_verified import get_krx_calendar, previous_completed_date
from market_sessions import SPECIAL_HOURS

KST=ZoneInfo('Asia/Seoul')
BASE='20261125'
CACHE_LOCK=threading.Lock()
_cache={}

def clock(now=None):
    dt=now or datetime.now(KST)
    if dt.tzinfo is None:raise ValueError('TIMEZONE_REQUIRED')
    return dt.astimezone(KST)

def auto_source(env=None):
    env=os.environ if env is None else env
    return 'fsc' if not env.get('KRX_API_KEY','').strip() and env.get('FSC_STOCK_API_KEY','').strip() else 'krx'

def targets(now=None):
    try:
        local=clock(now);day=local.date()
        cal=get_krx_calendar(day)
        session=bool(cal.is_session(day.isoformat()))
        close=walltime.fromisoformat(SPECIAL_HOURS.get(day.isoformat(),('09:00','15:30',''))[1])
        completed=previous_completed_date(cal,day,session,local.time()>=close)
        # Publication cutoffs are conservative policy, not proof of publication.
        krx=previous_completed_date(cal,day,session,local.time()>=max(close,walltime(18,30)))
        prior=previous_completed_date(cal,day,session,False)
        if session and local.time()<walltime(13):
            prior=cal.previous_session(prior.isoformat()).date()
        fmt=lambda d:d.strftime('%Y%m%d')
        return {'calendar_verified':True,'completed':fmt(completed),'krx':fmt(krx),'fsc':fmt(prior)}
    except Exception:
        return {'calendar_verified':False,'completed':None,'krx':None,'fsc':None}

def published_sessions(source,now=None,count=10):
    t=targets(now)
    first=t.get(source)
    if not first:return ()
    day=datetime.strptime(first,'%Y%m%d').date()
    try:
        cal=get_krx_calendar(day)
        out=[first]
        for _ in range(count-1):
            day=cal.previous_session(day.isoformat()).date()
            out.append(day.strftime('%Y%m%d'))
        return tuple(out)
    except Exception:return ()

def assess(result,source,now=None):
    t=targets(now);actual=(result or {}).get('data_date')
    if not isinstance(actual,str) or not re.fullmatch(r'\d{8}',actual):actual=None
    target=t['completed'];expected=t.get(source)
    if not t['calendar_verified'] or not expected:state='CALENDAR_UNKNOWN'
    elif actual is None:state='NO_RESULT'
    elif actual==target and actual==expected:state='CURRENT'
    elif actual>target:state='DATE_INVALID'
    elif expected!=target:state='WAIT_PUBLICATION'
    else:state='STALE'
    return {'state':state,'basis_day':actual,'latest_completed_day':target,
            'provider_expected_day':expected,'source':source,
            'expected_by_source':{k:t[k] for k in ('krx','fsc')},
            'calendar_verified':t['calendar_verified'],
            'allow_current_buy':state=='CURRENT',
            'refresh_due':bool(target and expected==target and actual and actual<target),
            'checked_at':clock(now).isoformat(timespec='seconds')}

def project(result,source,now=None):
    if not isinstance(result,dict):return result
    f=assess(result,source,now)
    out=dict(result,freshness_guard=f)
    if not f['allow_current_buy']:
        # Do not expose stale lists through API, dashboard or pattern overlay.
        # Diagnostic counts and source date remain visible.
        out.update(recommendations=[],recommended_count=0,interest_candidates=[],
                   interest_count=0,interest_eligible_total=0,interest_only=False,
                   signal_pattern_research=None,
                   scan_assessment={'status':'DATA_LIMITED','reason':'FRESHNESS_HOLD'},
                   freshness_hold=True)
    else:out['freshness_hold']=False
    return out

def cache_allowed(result,source,now=None):
    return assess(result,source,now)['allow_current_buy']

def archive_status(now=None,*,dsn=None,connect=None):
    """Read only aggregate daily archive; 60-second cache avoids poll load."""
    local=clock(now);target=targets(local)['completed']
    dsn=os.getenv('DATABASE_URL','').strip() if dsn is None else dsn
    def report(latest=None,missing=None,state='UNAVAILABLE'):
        return {'state':state,'latest_day':latest,'expected_day':target,
                'missing_days':missing,'affects_recommendation':False}
    if not dsn or not target:return report()
    key=(dsn,target)
    with CACHE_LOCK:
        old=_cache.get(key)
        if old and time.monotonic()-old[0]<60:return dict(old[1])
    try:
        if connect is None:
            import psycopg
            connect=psycopg.connect
        from forward_shadow.daily_archive import expected_days
        with connect(dsn,connect_timeout=3) as db,db.cursor() as cur:
            cur.execute('SET TRANSACTION READ ONLY')
            cur.execute("SET LOCAL statement_timeout='3s'")
            cur.execute("SELECT to_regclass('nova_krx_daily_v1.daily'),to_regclass('nova_krx_archive_v1.manifest')")
            daily,base=cur.fetchone()
            if not base:raise ValueError('BASE_UNKNOWN')
            cur.execute("SELECT 1 FROM nova_krx_archive_v1.manifest LIMIT 1")
            if not cur.fetchone():raise ValueError('BASE_UNKNOWN')
            saved=set()
            if daily:
                cur.execute("SELECT day FROM nova_krx_daily_v1.daily WHERE day<=%s",(target,))
                saved={x[0] for x in cur.fetchall()}
        expected=expected_days(datetime.strptime(target,'%Y%m%d').date())
        missing=[d for d in expected if d not in saved]
        latest=max(saved,default=BASE)
        data=report(latest,len(missing),'BEHIND' if missing else 'CURRENT')
    except Exception:data=report()
    with CACHE_LOCK:
        _cache.clear();_cache[key]=(time.monotonic(),data)
    return dict(data)
