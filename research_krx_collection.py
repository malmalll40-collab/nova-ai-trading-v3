"""Private KRX collection, independent of KIS adjusted data.
Owner-enabled private research. A verified pilot can authorize either the
legacy bounded pass or one finite full-history run. No raw response logging, no orders or live model use. Successful
provider access plus strict cohort schema is required before storage.
Uncertain dispatched claims remain held; no automatic repeat on errors.
"""
from contextlib import contextmanager
from datetime import date,datetime
import json
import os
import threading
import time
import requests
from urllib3.exceptions import ReadTimeoutError, NameResolutionError, NewConnectionError, ProxyError
from socket import gaierror
from market_scanner import classify_krx_response
from research_history_checkpoint import execute
from research_krx_snapshot import SERVICES,TABLE,initialize,import_snapshot,coverage,manifest
from research_krx_access_probe import MAX_BYTES,PARSE_CODES
from research_history_status import START,END
from nova_v574_data_audit import session_dates,KST
from nova_v576_expanded_coverage import corrected_sessions
from research_operational_activation import historical_eligible

PILOT=date(2026,11,20)
ORDER=('kospi_dd_trd','kosdaq_dd_trd','stk_bydd_trd','ksq_bydd_trd')
URLS={s:'https://data-dbg.krx.co.kr/svc/apis/'+('idx/' if s in ORDER[:2] else 'sto/')+s for s in ORDER}
FLAG='NOVA_KRX_PRIVATE_COLLECTION'
PILOT_MODE='pilot-20261120-v1'
BATCH_MODE='bounded-history-v1'
FULL_MODE='single-history-v1'
MODES=(PILOT_MODE,BATCH_MODE,FULL_MODE)
# Fixed manifest: at most 729 sessions x four approved daily services.
# This is a run cap, NOT a claim of remaining account-wide daily quota.
MAX_FULL_CALLS=2916
CLAIMS='nova_krx_collection_claim_v1'
MAX_BATCH_CALLS=12
LOCK=601576049
PACE=5
BASE={'research_only':True,'adjustment_verified':False,'training_ready':False,
      'strategy_adoption':'HOLD','orders_enabled':False,'provider_quota_verified':False}

class CollectorStore:
    def __init__(self,dsn,sessions,connect=None):
        if connect is None:
            import psycopg
            connect=psycopg.connect
        self.dsn=dsn;self.connect=connect;self.sessions=tuple(sessions)
        self.dataset=manifest(self.sessions)[0]
    @contextmanager
    def tx(self):
        with self.connect(self.dsn,connect_timeout=5) as db:
            with db.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '8s'")
                cur.execute("SET LOCAL lock_timeout = '2s'")
                yield cur
    def setup(self):
        with self.tx() as cur:
            assert initialize(cur,'postgresql',self.sessions)==self.dataset
            cur.execute(f"""CREATE TABLE IF NOT EXISTS {CLAIMS} (
                dataset TEXT NOT NULL, service TEXT NOT NULL, day TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('CLAIMED','STORED','FAILED')),
                claimed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
                PRIMARY KEY(dataset,service,day))""")
    def status(self):
        with self.tx() as cur:
            info=coverage(cur,'postgresql',self.dataset)
            cur.execute(f'SELECT service,day,state FROM {CLAIMS} WHERE dataset=%s',(self.dataset,))
            claims=cur.fetchall()
            cur.execute(f'SELECT service,day FROM {TABLE} WHERE dataset=%s',(self.dataset,))
            saved=set(cur.fetchall())
            for service,stamp,state in claims:
                if service not in ORDER or date.fromisoformat(stamp) not in self.sessions:
                    raise ValueError('KRX_CLAIM_CORRUPT')
                if (state=='STORED')!=((service,stamp) in saved):
                    raise ValueError('KRX_CLAIM_STORAGE_MISMATCH')
            return info,saved,{(s,d) for s,d,state in claims if state!='STORED'}
    def claim(self,service,day):
        if service not in ORDER or day not in self.sessions:raise ValueError('KRX_INVALID_REQUEST')
        with self.tx() as cur:
            # Transaction-scoped global lock works on pooler; no session
            # affinity assumption. Never dispatch while another claim held.
            cur.execute('SELECT pg_advisory_xact_lock(%s)',(LOCK,))
            cur.execute(f"SELECT 1 FROM {CLAIMS} WHERE dataset=%s AND state IN ('CLAIMED','FAILED') LIMIT 1",(self.dataset,))
            if cur.fetchone():return False
            cur.execute(f'SELECT 1 FROM {TABLE} WHERE dataset=%s AND service=%s AND day=%s',(self.dataset,service,day.isoformat()))
            if cur.fetchone():return False
            cur.execute(f"INSERT INTO {CLAIMS}(dataset,service,day,state) VALUES (%s,%s,%s,'CLAIMED') ON CONFLICT DO NOTHING",(self.dataset,service,day.isoformat()))
            return cur.rowcount==1
    def fail(self,service,day):
        with self.tx() as cur:
            cur.execute(f"UPDATE {CLAIMS} SET state='FAILED' WHERE dataset=%s AND service=%s AND day=%s AND state='CLAIMED'",(self.dataset,service,day.isoformat()))
            if cur.rowcount!=1:raise ValueError('KRX_CLAIM_LOST')
    def save(self,service,day,payload,*,authorized):
        with self.tx() as cur:
            cur.execute(f"SELECT state FROM {CLAIMS} WHERE dataset=%s AND service=%s AND day=%s FOR UPDATE",(self.dataset,service,day.isoformat()))
            if cur.fetchone()!=('CLAIMED',):raise ValueError('KRX_CLAIM_LOST')
            n=import_snapshot(cur,'postgresql',self.dataset,service,day,payload,authorized=authorized)
            if n!=len(SERVICES[service]):raise ValueError('KRX_UNEXPECTED_DUPLICATE')
            cur.execute(f"UPDATE {CLAIMS} SET state='STORED' WHERE dataset=%s AND service=%s AND day=%s AND state='CLAIMED'",(self.dataset,service,day.isoformat()))
            if cur.rowcount!=1:raise ValueError('KRX_CLAIM_LOST')
            return n

TRANSPORT_FAILURES = frozenset({
    'CONNECT_TIMEOUT', 'READ_TIMEOUT', 'TRANSFER_DEADLINE',
    'TLS_ERROR', 'CONNECTION_ERROR', 'REQUEST_ERROR',
    'DNS_ERROR', 'CONNECT_FAILED', 'PROXY_ERROR',
})


def transport_failure(exc):
    if isinstance(exc, requests.ConnectTimeout):
        return 'CONNECT_TIMEOUT'
    if isinstance(exc, requests.ReadTimeout) or (
            isinstance(exc, requests.ConnectionError)
            and any(isinstance(arg, ReadTimeoutError) for arg in exc.args)):
        return 'READ_TIMEOUT'
    if isinstance(exc, requests.exceptions.SSLError):
        return 'TLS_ERROR'
    if isinstance(exc, requests.ConnectionError):
        # requests/urllib3 may wrap the actual transport failure in reason,
        # args or exception chains. Inspect only types, never exception text.
        pending=[exc];seen=set();nodes=[]
        while pending and len(nodes)<32:
            item=pending.pop()
            if not isinstance(item,BaseException) or id(item) in seen:continue
            seen.add(id(item));nodes.append(item)
            pending.extend(x for x in (item.__cause__,item.__context__,getattr(item,'reason',None),*item.args)
                           if isinstance(x,BaseException))
        if any(isinstance(x,(requests.exceptions.ProxyError,ProxyError)) for x in nodes):return 'PROXY_ERROR'
        if any(isinstance(x,(NameResolutionError,gaierror)) for x in nodes):return 'DNS_ERROR'
        if any(isinstance(x,ReadTimeoutError) for x in nodes):return 'READ_TIMEOUT'
        if any(isinstance(x,NewConnectionError) for x in nodes):return 'CONNECT_FAILED'
        return 'CONNECTION_ERROR'
    return 'REQUEST_ERROR'


def read_one(session,key,service,day):
    status,payload,_=read_one_diagnostic(session,key,service,day)
    return status,payload


def read_one_diagnostic(session,key,service,day,*,read_timeout=14):
    if service not in URLS:raise ValueError('KRX_INVALID_SERVICE')
    try:
        with session.get(URLS[service],params={'basDd':day.strftime('%Y%m%d')},
            headers={'AUTH_KEY':key,'Accept':'application/json'},
            timeout=(5,read_timeout),allow_redirects=False,stream=True) as resp:
            if resp.status_code in (401,403,429):
                return classify_krx_response(resp.status_code,None,'kospi')['state'],None,None
            chunks=[];size=0;deadline=time.monotonic()+25
            for chunk in resp.iter_content(chunk_size=65536):
                size+=len(chunk)
                if size>MAX_BYTES:return 'RESPONSE_TOO_LARGE',None,None
                if time.monotonic()>deadline:return 'NETWORK_ERROR',None,'TRANSFER_DEADLINE'
                chunks.append(chunk)
            try:p=json.loads(b''.join(chunks))
            except (ValueError,UnicodeError):p=None
            # Same KRX response envelope for both stock and index endpoints;
            # only use the classifier state, not its stock-specific labels.
            r=classify_krx_response(resp.status_code,p,'kospi')
            if r['state']!='success':return r['state'],None,None
            if not isinstance(p,dict) or not isinstance(p.get('OutBlock_1'),list):
                return 'provider_error',None,None
            return 'success',p,None
    except requests.RequestException as exc:
        return 'NETWORK_ERROR',None,transport_failure(exc)

def plan(sessions,saved,mode):
    days=tuple(sessions)
    if PILOT not in days or mode not in MODES:raise ValueError('KRX_PLAN_INVALID')
    first=[(s,PILOT) for s in ORDER if (s,PILOT.isoformat()) not in saved]
    if mode==FULL_MODE and first:raise ValueError('KRX_PILOT_REQUIRED')
    if first or mode==PILOT_MODE:return first
    tasks=[(s,d) for d in reversed(days) if d!=PILOT for s in ORDER if (s,d.isoformat()) not in saved]
    if mode==FULL_MODE:
        if len(days)*len(ORDER)>MAX_FULL_CALLS:raise ValueError('KRX_FULL_RUN_LIMIT')
        return tasks
    return tasks[:MAX_BATCH_CALLS]

def collect(store,session,key,mode,ready,wait,emit,*,before_claim=None):
    def stop(reason):
        emit('krx_collection_stop',{**BASE,'reason':reason})
    if not ready() or not key or mode not in MODES:
        return stop('ADMISSION_BLOCKED')
    store.setup()
    info,saved,held=store.status()
    emit('krx_collection_coverage',{**BASE,**info})
    if held:return stop('UNRESOLVED_CLAIM')
    try:tasks=plan(store.sessions,saved,mode)
    except ValueError as exc:
        reason=str(exc)
        return stop(reason if reason in ('KRX_PILOT_REQUIRED','KRX_FULL_RUN_LIMIT') else 'KRX_PLAN_INVALID')
    emit('krx_collection_plan',{**BASE,'mode':mode,'remaining_calls':len(tasks),
                               'single_run':mode==FULL_MODE})
    for i,(service,day) in enumerate(tasks):
        if before_claim is not None and not before_claim():return stop('FOREGROUND_OR_WINDOW_BUSY')
        if not ready():return stop('FOREGROUND_OR_WINDOW_BUSY')
        if not store.claim(service,day):return stop('SHARED_CLAIM_BLOCKED')
        if not ready():return stop('WINDOW_CHANGED_AFTER_CLAIM')
        state,payload=read_one(session,key,service,day)
        result={**BASE,'service':service,'day':day.isoformat(),'status':state,'new_rows':0}
        if state!='success':
            store.fail(service,day)
            emit('krx_collection_result',result)
            return stop('PROVIDER_OR_TRANSPORT_STOP')
        try:
            # Exact service and day, actual successful provider response,
            # explicitly enabled private collection only. No default True.
            n=store.save(service,day,payload,authorized=lambda s,d:
                mode in MODES and state=='success' and (s,d)==(service,day))
        except ValueError as exc:
            # save transaction rolled back, uncertain claim remains held
            code=str(exc)
            emit('krx_collection_result',{**result,'status':code if code in PARSE_CODES else 'CHECKPOINT_REJECTED'})
            return stop('SCHEMA_OR_CHECKPOINT_REJECTED')
        emit('krx_collection_result',{**result,'status':'STORED','new_rows':n})
        if i+1<len(tasks) and wait(PACE):return stop('STOP_REQUESTED')
    info,_,_=store.status()
    emit('krx_collection_coverage',{**BASE,**info})
    return stop('FULL_RUN_COMPLETE' if mode==FULL_MODE and info.get('status')=='COVERAGE_COMPLETE' else
                'FULL_RUN_EXHAUSTED' if mode==FULL_MODE else 'BOUNDED_PASS_COMPLETE')

def collection_eligible(s, mode):
    """Completed historical dates only; both modes use idle admission.
    Calls remain sequential and bounded, with a durable claim before I/O.
    """
    if mode not in MODES:return False
    recent=s.get('kis_load',{}).get('physical_attempts_60s')
    return type(recent) is int and recent==0 and historical_eligible(s)

PILOT_IDLE_CHECKS=11
PILOT_IDLE_POLL_SECONDS=30

def admission_reasons(s, mode):
    # Fixed codes only; do not log the raw snapshot or provider data.
    from ops_preflight import JOBS,TERMINAL
    if not isinstance(s,dict):return ['SNAPSHOT_UNAVAILABLE']
    reasons=[]
    if s.get('calendar_verified') is not True:reasons.append('CALENDAR_UNVERIFIED')
    if mode in MODES and s.get('krx_regular_status') not in ('OPEN','CLOSED'):
        reasons.append('MARKET_STATUS_UNKNOWN')
    jobs=s.get('jobs') or {}
    if set(jobs)!=set(JOBS) or any(v not in TERMINAL for v in jobs.values()):
        reasons.append('JOB_BUSY_OR_UNKNOWN')
    if s.get('window_overflow') is not False:reasons.append('TELEMETRY_OVERFLOW_OR_UNKNOWN')
    load=s.get('kis_load') or {}
    counters=['foreground_active','physical_active','research_active','recent_provider_errors']
    if mode in MODES:counters.append('physical_attempts_60s')
    for key in counters:
        if type(load.get(key)) is not int or load[key]!=0:
            reasons.append(key.upper())
    if mode not in MODES:reasons.append('INVALID_MODE')
    return reasons

def await_admission(stop,snapshot,mode,wait,emit):
    """Poll local readiness only before any DB claim or provider request.
    No automatic retry of dispatched, failed, or uncertain KRX calls.
    """
    checks=PILOT_IDLE_CHECKS if mode in MODES else 1
    for attempt in range(1,checks+1):
        if stop.is_set():return False
        try:
            s=snapshot()
            reasons=admission_reasons(s,mode)
            clear=not reasons and collection_eligible(s,mode)
            if not clear and not reasons:reasons=['ADMISSION_UNVERIFIED']
        except Exception:
            clear=False;reasons=['SNAPSHOT_UNAVAILABLE']
        emit('krx_collection_admission',{**BASE,'mode':mode,'check':attempt,
            'max_checks':checks,'status':'READY' if clear else 'BLOCKED','reasons':reasons})
        if clear:return True
        if attempt<checks and wait(PILOT_IDLE_POLL_SECONDS):return False
    return False

def worker(stop,snapshot,dsn,key,mode,*,wait=None,store_factory=CollectorStore,session_factory=requests.Session,emit=None):
    if emit is None:
        from ops_diagnostics import emit
    wait=wait or stop.wait
    def ready():
        try:return not stop.is_set() and collection_eligible(snapshot(),mode)
        except Exception:return False
    if wait(120):return
    if not dsn or not key:
        return emit('krx_collection_stop',{**BASE,'reason':'CONFIGURATION_MISSING'})
    if not await_admission(stop,snapshot,mode,wait,emit):
        return emit('krx_collection_stop',{**BASE,'reason':'ADMISSION_BLOCKED'})
    try:
        days,_=corrected_sessions(session_dates(START,END),START,END)
        if days[-1]>=datetime.now(KST).date():
            return emit('krx_collection_stop',{**BASE,'reason':'HISTORY_NOT_COMPLETED'})
        store=store_factory(dsn,days)
        with session_factory() as session:
            # Poll only local readiness between requests; no extra KRX calls.
            # A held or failed durable claim is never retried automatically.
            before=(lambda:ready() or await_admission(stop,snapshot,mode,wait,emit)) if mode==FULL_MODE else None
            collect(store,session,key,mode,ready,wait,emit,before_claim=before)
    except Exception:
        emit('krx_collection_stop',{**BASE,'reason':'COLLECTION_OR_CHECKPOINT_FAILED'})

def start_if_enabled(stop,snapshot):
    mode=os.getenv(FLAG)
    if mode not in MODES:return False
    threading.Thread(target=worker,args=(stop,snapshot,os.getenv('DATABASE_URL','').strip(),
        os.getenv('KRX_API_KEY','').strip(),mode),daemon=True,name='nova-krx-private-collector').start()
    return True
