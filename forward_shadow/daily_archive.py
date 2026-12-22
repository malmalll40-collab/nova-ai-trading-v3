"""Independent, append-only official KRX daily archive. No trading or training.
Original 3-year archive stays immutable. Scheduled ingestion uses the existing
provider credentials, validates all four responses, and records gaps separately.
"""
from contextlib import contextmanager
from datetime import date, datetime, time as walltime, timedelta
import gzip
import hashlib
import json
import os
import threading
import time
from zoneinfo import ZoneInfo
import requests
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from forward_shadow import collector as c
from krx_calendar_verified import get_krx_calendar
from krx_publication import split_sessions,request_slot,local

KST=ZoneInfo('Asia/Seoul')
BASE=date(2026,11,25)
BASE_COUNTS={'KOSPI':935,'KOSDAQ':1837}
NS='nova_krx_daily_v1'
RUN_BUDGET_SECONDS=420
RUN_LOCK=601576111
ETF_ADMISSION_LOCK=601576221 # same durable admission mutex as ETF pilot/catch-up
GUARD=256*1024*1024
HEADROOM=16*1024*1024
MAX_RAW=64*1024*1024
LOCK=601576110
LOCAL=threading.Lock()
router=APIRouter(prefix='/api/research/daily-archive')

def expected_days(end):
    if end<=BASE:return []
    start=BASE+timedelta(days=1)
    out=[]
    for year in range(start.year,end.year+1):
        a=max(start,date(year,1,1));b=min(end,date(year,12,31))
        cal=get_krx_calendar(a)
        if cal.first_session.date()>a or cal.last_session.date()<b:
            cal=get_krx_calendar(b)
        if cal.first_session.date()>a or cal.last_session.date()<b:
            raise ValueError('CALENDAR_RANGE')
        out.extend(x.strftime('%Y%m%d') for x in cal.sessions_in_range(a.isoformat(),b.isoformat()))
    if out!=sorted(set(out)):raise ValueError('CALENDAR_INVALID')
    return out

def gaps(expected,saved):
    return [d for d in expected if d not in saved]

def publication_scope(now):
    now=local(now)
    sessions=[date.fromisoformat(d) for d in expected_days(now.date())]
    eligible,deferred=split_sessions(now,sessions)
    return sessions,[d.strftime('%Y%m%d') for d in eligible],[d.strftime('%Y%m%d') for d in deferred]

def archive_request_slot(now,sessions):
    # Keep the frozen publication policy unchanged. Only this collector's
    # existing evening recovery opportunity gets a separate durable slot.
    now=local(now)
    stamp=request_slot(now,sessions)
    if stamp and now.time()>=walltime(19,30):
        return now.date().isoformat()+'-published-evening'
    return stamp

def slot(now):
    sessions,_,_=publication_scope(now)
    return archive_request_slot(now,sessions)

def admission_state():
    # Scope the intraday relaxation to this completed-day KRX archive only.
    # Keep the existing exact job set, verified calendar and zero active load/errors.
    from forward_shadow import scheduler
    from research_operational_activation import historical_eligible
    from ops_preflight import JOBS,TERMINAL
    try:
        s=scheduler.snapshot()
        if historical_eligible(s):return 'READY'
        if s.get('calendar_verified') is not True or s.get('krx_regular_status') not in ('OPEN','CLOSED'):
            return 'CALENDAR_UNVERIFIED'
        jobs=s['jobs']
        if set(jobs)!=set(JOBS) or 'UNKNOWN' in jobs.values() or s.get('window_overflow') is not False:
            return 'TELEMETRY_UNVERIFIED'
        keys=('foreground_active','physical_active','research_active','recent_provider_errors')
        load=s['kis_load']
        if any(type(load.get(k)) is not int or load[k]<0 for k in keys):return 'TELEMETRY_UNVERIFIED'
        if any(v not in TERMINAL for v in jobs.values()):return 'JOB_BUSY'
        if load['recent_provider_errors']:return 'RECENT_PROVIDER_ERRORS'
        if any(load[k] for k in keys):return 'KIS_ACTIVE'
    except Exception:pass
    return 'SNAPSHOT_UNAVAILABLE'

def archive_admitted():
    return admission_state()=='READY'

def await_idle(stamp,sessions,*,clock=lambda:datetime.now(KST),sleep=time.sleep):
    # Only local snapshots before claim. No DB transaction, provider or external retry.
    for check in range(7):
        reason=admission_state()
        if archive_request_slot(clock(),sessions)!=stamp:return 'SLOT_CHANGED'
        if reason not in ('JOB_BUSY','KIS_ACTIVE','RECENT_PROVIDER_ERRORS') or check==6:
            return reason
        sleep(5)

def legacy_no_call(stamp,previous_slot,elapsed,summary):
    # The reviewed 2026-12-04 15:19:58 incident ended in 0.124 seconds.
    # Old code slept >=5s after every successful call; provider failures were
    # separately classified. No broad reopening of uninstrumented failures.
    return (stamp==previous_slot=='2026-12-04-published-late'
            and elapsed is not None and 0<=elapsed<5
            and summary.get('error')=='ADMISSION_BLOCKED'
            and summary.get('added_days')==[] and summary.get('provider_failure') is None
            and summary.get('missing_days')==['20261203'])

def evening_recovery_allowed(previous):
    # New evening claim cannot bypass a prior ambiguous/storage/auth failure.
    # A clean completion may be a no-op; an explicitly completed network
    # failure or clean partial may be recovered under the original checks.
    if previous is None:return True
    state,summary=previous
    if not isinstance(summary,dict):return False
    if state in ("COMPLETE","PARTIAL"):
        return summary.get("error") is None
    failure=summary.get("provider_failure")
    return (state=="FAILED" and summary.get("error")=="PROVIDER_RESPONSE_UNAVAILABLE"
            and isinstance(failure,dict) and failure.get("category")=="NETWORK_ERROR"
            and type(summary.get("provider_calls_attempted")) is int
            and summary["provider_calls_attempted"]>0
            and isinstance(summary.get("missing_days"),list) and bool(summary["missing_days"]))

def resume_slot(stamp, previous, identity, retry_used=False, admission_retry_used=False, legacy_zero=False):
    # Continue clean partials. A finished provider-read failure can receive one
    # additional authenticated attempt per slot; never retry RUNNING or other errors.
    if previous is None:return stamp
    state,summary=previous
    if state=='PARTIAL' and isinstance(summary,dict) and summary.get('error') is None and summary.get('missing_days'):
        return stamp+'-resume-'+identity
    if (not retry_used and state=='FAILED' and isinstance(summary,dict)
            and evening_recovery_allowed(previous)):
        return stamp+'-resume-provider-retry'
    if (not admission_retry_used and state=='FAILED' and isinstance(summary,dict)
            and summary.get('error')=='ADMISSION_BLOCKED' and summary.get('missing_days')
            and summary.get('added_days')==[] and summary.get('provider_failure') is None
            and ((type(summary.get('provider_calls_attempted')) is int and summary['provider_calls_attempted']==0) or legacy_zero)):
        return stamp+'-resume-admission-retry'
    return None

def encode(payloads):
    raw=c.canonical({s:json.loads(b) for s,b in payloads.items()})
    if not 0<len(raw)<=MAX_RAW:raise ValueError('BUNDLE_SIZE')
    return gzip.compress(raw,compresslevel=4,mtime=0),hashlib.sha256(raw).hexdigest()

def verify(packed,digest,day):
    import io
    with gzip.GzipFile(fileobj=io.BytesIO(packed)) as f:raw=f.read(MAX_RAW+1)
    if not 0<len(raw)<=MAX_RAW or hashlib.sha256(raw).hexdigest()!=digest:
        raise ValueError('BUNDLE_HASH')
    p=json.loads(raw)
    if set(p)!=set(c.SERVICES):raise ValueError('BUNDLE_SERVICES')
    for service,body in p.items():c.parse_payload(c.canonical(body),day)
    return p

@contextmanager
def tx(dsn):
    import psycopg
    with psycopg.connect(dsn,connect_timeout=8) as db,db.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout='20s'")
        cur.execute("SET LOCAL lock_timeout='3s'")
        yield cur

def setup(cur):
    cur.execute(f'CREATE SCHEMA IF NOT EXISTS {NS}')
    cur.execute(f"""CREATE TABLE IF NOT EXISTS {NS}.daily
        (day text PRIMARY KEY, body bytea NOT NULL, digest text NOT NULL,
         stock_rows integer NOT NULL CHECK(stock_rows>0), summary jsonb NOT NULL,
         stored_at timestamptz NOT NULL DEFAULT now())""")
    cur.execute(f"""CREATE TABLE IF NOT EXISTS {NS}.run
        (slot text PRIMARY KEY, identity text UNIQUE NOT NULL,
         started_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
         status text NOT NULL, summary jsonb)""")

def status(cur,days,deferred=()):
    cur.execute(f'SELECT day,stock_rows,summary FROM {NS}.daily ORDER BY day')
    rows=cur.fetchall()
    saved={d:m for d,n,m in rows if d in days}
    missing=gaps(days,saved)
    unexpected=sorted({d for d,n,m in rows}-set(days)-set(deferred))
    for d,n,m in rows:
        if m.get('day')!=d or set(m.get('market_counts',{}))!={'KOSPI','KOSDAQ'} or sum(m['market_counts'].values())!=n:
            raise ValueError('SAVED_METADATA')
    return {'base_through':BASE.isoformat(),'expected_sessions':len(days),
        'stored_sessions':len(saved),'added_stock_rows':sum(n for d,n,_ in rows if d in saved),
        'latest_day':max(saved,default=BASE.strftime('%Y%m%d')),
        'missing_days':missing,'unexpected_days':unexpected,'not_yet_published_days':list(deferred),
        'calendar_basis':'XKRX; not independently verified',
        'training_ready':False,'orders_enabled':False},saved

def budget(cur,extra):
    cur.execute('SELECT pg_try_advisory_xact_lock(%s)',(LOCK,))
    if cur.fetchone()!=(True,):raise ValueError('ARCHIVE_BUSY')
    cur.execute('SELECT pg_database_size(current_database())')
    if cur.fetchone()[0]+extra+HEADROOM>GUARD:raise ValueError('STORAGE_GUARD')

def collection_clear(cur):
    """Serialize both directions of archive admission until claim commit.
    A persisted active claim is never expired automatically.
    """
    cur.execute('SELECT pg_try_advisory_xact_lock(%s)',(ETF_ADMISSION_LOCK,))
    if cur.fetchone()!=(True,):return False
    cur.execute(f"SELECT 1 FROM {NS}.run WHERE status='RUNNING' LIMIT 1")
    if cur.fetchone() is not None:return False
    cur.execute("SELECT to_regclass('nova_aae_etf_daily_v1.attempt')")
    if cur.fetchone()[0] is not None:
        cur.execute("SELECT 1 FROM nova_aae_etf_daily_v1.attempt WHERE state='CLAIMED' LIMIT 1")
        if cur.fetchone() is not None:return False
    return True

def run(dsn,key,identity,now,admit,*,preclaim=None):
    sessions,days,deferred=publication_scope(now)
    stamp=archive_request_slot(now,sessions)
    if not stamp:return {'state':'OUTSIDE_WINDOW','not_yet_published_days':deferred,'orders_enabled':False}
    if not dsn or not key:raise ValueError('CONFIGURATION_MISSING')
    # Do not consume a durable slot when busy before any collection.
    reason=preclaim(stamp,sessions) if preclaim else 'READY'
    if reason=='READY' and not admit():reason='LOCAL_BUSY'
    if reason!='READY':
        return {'state':'ADMISSION_DEFERRED','reason':reason,'provider_calls_attempted':0,'orders_enabled':False}
    with tx(dsn) as cur:
        setup(cur)
        cur.execute('SELECT pg_advisory_xact_lock(%s)',(RUN_LOCK,))
        if not collection_clear(cur):
            return {'state':'ADMISSION_DEFERRED','reason':'ARCHIVE_OR_ETF_ACTIVE','orders_enabled':False}
        cur.execute(f"SELECT status,summary,slot,EXTRACT(EPOCH FROM finished_at-started_at) FROM {NS}.run WHERE slot=%s OR slot LIKE %s ORDER BY started_at DESC LIMIT 1",(stamp,stamp+'-resume-%'))
        row=cur.fetchone()
        previous=row[:2] if row else None
        if stamp.endswith('-published-evening') and row is None:
            cur.execute(f'SELECT status,summary FROM {NS}.run WHERE slot LIKE %s OR slot LIKE %s ORDER BY started_at DESC LIMIT 1', (stamp[:10]+'-published-early%',stamp[:10]+'-published-late%'))
            if not evening_recovery_allowed(cur.fetchone()):
                report,_=status(cur,days,deferred)
                return dict(report,state='EVENING_RECOVERY_BLOCKED',provider_calls_attempted=0)
        legacy_zero=bool(row and row[0]=='FAILED' and isinstance(row[1],dict) and legacy_no_call(stamp,row[2],row[3],row[1]))
        cur.execute(f'SELECT 1 FROM {NS}.run WHERE slot=%s',(stamp+'-resume-provider-retry',))
        provider_used=cur.fetchone() is not None
        cur.execute(f'SELECT 1 FROM {NS}.run WHERE slot=%s',(stamp+'-resume-admission-retry',))
        stamp=resume_slot(stamp,previous,identity,retry_used=provider_used,admission_retry_used=cur.fetchone() is not None,legacy_zero=legacy_zero)
        if stamp is None:
            report,_=status(cur,days,deferred)
            return dict(report,state='ALREADY_ATTEMPTED',provider_calls_attempted=0)
        cur.execute(f"INSERT INTO {NS}.run(slot,identity,status) VALUES (%s,%s,'RUNNING') ON CONFLICT DO NOTHING",(stamp,identity))
        if cur.rowcount!=1:
            report,_=status(cur,days,deferred)
            return dict(report,state='ALREADY_ATTEMPTED',provider_calls_attempted=0)
    added=[];error=None;provider_failure=None;active_day=None;active_service=None;provider_calls_attempted=0;deadline=time.monotonic()+RUN_BUDGET_SECONDS
    try:
        with tx(dsn) as cur:before,saved=status(cur,days,deferred)
        if before['unexpected_days']:raise ValueError('CALENDAR_CONFLICT')
        with requests.Session() as session:
            for day in before['missing_days']:
                active_day=day;active_service=None
                # No fixed session cap. Yield cleanly before the HTTP deadline.
                if time.monotonic()>=deadline:break
                if not admit():raise ValueError('ADMISSION_BLOCKED')
                with tx(dsn) as cur:budget(cur,2*1024*1024)
                prior=max((d for d in saved if d<day),default=None)
                counts=saved[prior]['market_counts'] if prior else BASE_COUNTS
                payloads={}
                for service in c.SERVICES:
                    if not admit():raise ValueError('ADMISSION_BLOCKED')
                    active_service=service
                    provider_calls_attempted+=1
                    payloads[service]=c.get_payload(session,service,day,key)
                    time.sleep(5)
                _,summary=c.convert(payloads,day,counts)
                packed,digest=encode(payloads)
                verify(packed,digest,day)
                n=sum(summary['market_counts'].values())
                with tx(dsn) as cur:
                    budget(cur,len(packed))
                    cur.execute(f'INSERT INTO {NS}.daily(day,body,digest,stock_rows,summary) VALUES (%s,%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING',
                        (day,packed,digest,n,json.dumps(summary)))
                    inserted=cur.rowcount==1
                    cur.execute(f'SELECT body,digest FROM {NS}.daily WHERE day=%s',(day,))
                    got=cur.fetchone()
                    if not got or got[1]!=digest:raise ValueError('IMMUTABLE_DAY_CONFLICT')
                    verify(bytes(got[0]),got[1],day)
                if inserted:added.append(day)
                saved[day]=summary
    except Exception as exc:
        if isinstance(exc,c.ProviderUnavailable) and active_service in c.SERVICES and active_day in days:
            provider_failure={'day':active_day,'service':active_service,'category':exc.category}
            if exc.transport is not None:provider_failure['transport']=exc.transport
        allowed={'CALENDAR_CONFLICT','ADMISSION_BLOCKED','ARCHIVE_BUSY','STORAGE_GUARD','PROVIDER_RESPONSE_UNAVAILABLE','IMMUTABLE_DAY_CONFLICT'}
        error=str(exc) if isinstance(exc,ValueError) and str(exc) in allowed else 'VALIDATION_OR_STORAGE_FAILED'
    with tx(dsn) as cur:
        report,_=status(cur,days,deferred)
        state='PARTIAL' if report['missing_days'] else 'COMPLETE'
        if error:state='FAILED'
        report.update(state=state,added_days=added,error=error,provider_failure=provider_failure,provider_calls_attempted=provider_calls_attempted)
        cur.execute(f'UPDATE {NS}.run SET status=%s,finished_at=now(),summary=%s::jsonb WHERE slot=%s',
                    (state,json.dumps(report),stamp))
    return report

@router.post('/scheduled')
@router.post('/scheduled-v2')
@router.post('/scheduled-v3')
def scheduled(request:Request):
    from . import daily_oidc
    if os.getenv('NOVA_DAILY_ARCHIVE_ENABLED')!='1':raise HTTPException(503,'DAILY_ARCHIVE_DISABLED')
    auth=request.headers.get('Authorization','')
    if not auth.startswith('Bearer '):raise HTTPException(401,'UNAUTHORIZED')
    try:identity=daily_oidc.authenticate(auth[7:])
    except ValueError:raise HTTPException(401,'UNAUTHORIZED') from None
    if not LOCAL.acquire(blocking=False):raise HTTPException(409,'DAILY_ARCHIVE_BUSY')
    try:
        dsn=os.getenv('DATABASE_URL','').strip()
        report=run(dsn,os.getenv('KRX_API_KEY','').strip(),identity,datetime.now(KST),archive_admitted,preclaim=await_idle)
        if report.get('state')=='ADMISSION_DEFERRED':
            from ops_diagnostics import emit
            emit('daily_archive_admission',report)
            return JSONResponse(report,headers={'Cache-Control':'no-store'})
        # Optional bounded diagnostic only after the archive transaction commits.
        if report.get('added_days'):
            try:
                from nova_hybrid_archive_reconcile import after_collection
                report['hybrid_reconciliation']=after_collection(dsn,report,datetime.now(KST),archive_admitted)
            except Exception:
                report['hybrid_reconciliation']={'state':'RECONCILIATION_UNAVAILABLE','orders_enabled':False}
        try:
            from research_energy_pro.archive_stage_bridge import after_collection as sync_stage
            report['stage_sync']=sync_stage(dsn,report,datetime.now(KST),archive_admitted)
        except Exception as exc:
            from nova_sre import stage_failure
            report['stage_sync']={'state':'STAGE_SYNC_UNAVAILABLE','orders_enabled':False,'diagnostic':stage_failure(exc,'BRIDGE_IMPORT_OR_CALL')}
        return JSONResponse(report,headers={'Cache-Control':'no-store'})
    except Exception:raise HTTPException(503,'DAILY_ARCHIVE_UNAVAILABLE') from None
    finally:LOCAL.release()

def safe_provider_failure(value):
    required={'day','service','category'}
    if not isinstance(value,dict) or not required<=set(value)<=required|{'transport'}:return None
    day=value['day'];service=value['service'];category=value['category']
    if not isinstance(day,str) or len(day)!=8 or not day.isascii() or not day.isdigit():return None
    if not isinstance(service,str) or service not in c.SERVICES:return None
    if not isinstance(category,str) or category not in set(c.ProviderUnavailable.STATES.values())|{'UNKNOWN_PROVIDER_STATE'}:return None
    result={'day':day,'service':service,'category':category}
    transport=value.get('transport')
    if category=='NETWORK_ERROR' and isinstance(transport,str) and transport in c.TRANSPORT_FAILURES:
        result['transport']=transport
    return result

@router.get('/status')
def read_status(request:Request):
    from research_krx_archive_api import auth
    auth(request)
    try:
        now=datetime.now(KST)
        _,days,deferred=publication_scope(now)
        with tx(os.getenv('DATABASE_URL','').strip()) as cur:
            setup(cur)
            report,_=status(cur,days,deferred)
            cur.execute(f'SELECT status,started_at,finished_at,summary FROM {NS}.run ORDER BY started_at DESC LIMIT 1')
            last=cur.fetchone()
        report['last_run']=None if last is None else {'status':last[0],'started_at':last[1].isoformat(),'finished_at':last[2].isoformat() if last[2] else None,
            'provider_failure':safe_provider_failure((last[3] or {}).get('provider_failure'))}
        return JSONResponse(report,headers={'Cache-Control':'no-store'})
    except Exception:raise HTTPException(503,'DAILY_ARCHIVE_UNAVAILABLE') from None
