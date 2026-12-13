"""Isolated official ETF daily pilot. No stock changes, live signals or orders."""
import gzip,hashlib,io,json,re,threading,time,os
from datetime import datetime
from decimal import Decimal,InvalidOperation
from fastapi import APIRouter,HTTPException,Request
from fastapi.responses import JSONResponse
from forward_shadow import daily_archive as stock
from forward_shadow import collector as c
from research_krx_access_probe import MAX_BYTES
import requests
NS='nova_aae_etf_daily_v1'
URL='https://data-dbg.krx.co.kr/svc/apis/etp/etf_bydd_trd'
BASE_COUNT=1191
MAX_RAW=8*1024*1024
LOCK=601576221
LOCAL=threading.Lock()
router=APIRouter(prefix='/api/research/etf-daily')
INTS=('TDD_CLSPRC','CMPPREVDD_PRC','TDD_OPNPRC','TDD_HGPRC','TDD_LWPRC','ACC_TRDVOL','ACC_TRDVAL','MKTCAP','INVSTASST_NETASST_TOTAMT','LIST_SHRS')
FIELDS={'BAS_DD','ISU_CD','ISU_NM',*INTS,'NAV','IDX_IND_NM','OBJ_STKPRC_IDX','CMPPREVDD_IDX','FLUC_RT','FLUC_RT_IDX'}
def require(ok,reason):
    if not ok:raise ValueError(reason)
def integer(x):
    s=str(x).replace(',','').strip();require(re.fullmatch(r'[+-]?\d+',s),'ETF_INTEGER');return int(s)
def decimal(x):
    try:v=Decimal(str(x).replace(',','').strip())
    except InvalidOperation:raise ValueError('ETF_DECIMAL') from None
    require(v.is_finite(),'ETF_DECIMAL');return v
def validate(payload,day,prior_count):
    require(isinstance(payload,dict) and isinstance(payload.get('OutBlock_1'),list),'ETF_SCHEMA')
    rows=payload['OutBlock_1'];n=len(rows)
    require(0<n<=10000 and .9*prior_count<=n<=1.1*prior_count,'ETF_COUNT')
    seen=set();traded=0;nav_count=0;index_count=0
    for r in rows:
        require(isinstance(r,dict) and FIELDS<=set(r) and r['BAS_DD']==day,'ETF_DATE_SCHEMA')
        code=r['ISU_CD'];require(isinstance(code,str) and re.fullmatch(r'[0-9A-Z]{6}',code) and code not in seen,'ETF_CODE')
        require(isinstance(r['ISU_NM'],str) and bool(r['ISU_NM'].strip()),'ETF_NAME');seen.add(code)
        x={k:integer(r[k]) for k in INTS};require(all(v>=0 for k,v in x.items() if k!='CMPPREVDD_PRC'),'ETF_NEGATIVE')
        p,o,h,l,v,s,cap=(x[k] for k in ('TDD_CLSPRC','TDD_OPNPRC','TDD_HGPRC','TDD_LWPRC','ACC_TRDVOL','LIST_SHRS','MKTCAP'))
        if v>0:
            require(0<l<=min(o,p)<=max(o,p)<=h and s>0,'ETF_TRADED_BAR');traded+=1
        if p>0 and s>0:require(cap==p*s,'ETF_CAP')
        # Unknown NAV/index fields are retained, not filled or treated as zero.
        for key in ('NAV','OBJ_STKPRC_IDX'):
            val=r[key]
            if val is None or str(val).strip() in ('','-','N/A'):continue
            q=decimal(val);require(q>=0,'ETF_NEGATIVE_DECIMAL')
            if key=='NAV':nav_count+=q>0
            elif isinstance(r['IDX_IND_NM'],str) and r['IDX_IND_NM'].strip():index_count+=q>0
    require(traded>0,'ETF_NO_TRADING')
    return dict(day=day,rows=n,traded=traded,positive_nav=nav_count,positive_named_index=index_count,source='KRX_OFFICIAL',inventory_verified=False,publication_verified=False,training_ready=False,orders_enabled=False)
def encode(payload):
    b=c.canonical(payload);require(0<len(b)<=MAX_RAW,'ETF_SIZE');return gzip.compress(b,compresslevel=4,mtime=0),hashlib.sha256(b).hexdigest()
def verify(packed,h,day,prior):
    with gzip.GzipFile(fileobj=io.BytesIO(packed)) as f:b=f.read(MAX_RAW+1)
    require(0<len(b)<=MAX_RAW and hashlib.sha256(b).hexdigest()==h,'ETF_HASH')
    return validate(json.loads(b),day,prior)
def fetch(session,key,day):
    from market_scanner import classify_krx_response
    try:
        with session.get(URL,params={'basDd':day},headers={'AUTH_KEY':key,'Accept':'application/json'},timeout=(5,25),allow_redirects=False,stream=True) as r:
            b=bytearray();deadline=time.monotonic()+25
            for chunk in r.iter_content(chunk_size=65536):
                b.extend(chunk)
                if len(b)>MAX_BYTES:raise c.ProviderUnavailable('RESPONSE_TOO_LARGE')
                if time.monotonic()>deadline:raise c.ProviderUnavailable('NETWORK_ERROR')
            try:p=json.loads(b)
            except (ValueError,UnicodeError):p=None
            state=classify_krx_response(r.status_code,p,'kospi')['state']
            if state!='success':raise c.ProviderUnavailable(state)
            return p
    except requests.RequestException:raise c.ProviderUnavailable('NETWORK_ERROR') from None
def setup(cur):
    cur.execute(f'CREATE SCHEMA IF NOT EXISTS {NS}')
    cur.execute(f"""CREATE TABLE IF NOT EXISTS {NS}.daily (
      day text PRIMARY KEY CHECK(day ~ '^[0-9]{{8}}$'),body bytea NOT NULL,digest text NOT NULL,
      rows integer NOT NULL CHECK(rows>0),prior_count integer NOT NULL CHECK(prior_count>0),
      summary jsonb NOT NULL,stored_at timestamptz NOT NULL DEFAULT now())""")
    cur.execute(f"""CREATE TABLE IF NOT EXISTS {NS}.attempt (
      session_day text PRIMARY KEY,identity text UNIQUE NOT NULL,target_day text NOT NULL,
      state text NOT NULL CHECK(state IN ('CLAIMED','STORED','FAILED')),
      error text,created_at timestamptz NOT NULL DEFAULT now())""")
def plan(days,saved):
    require(days==sorted(set(days)) and set(saved)<=set(days),'ETF_CALENDAR')
    return [d for d in days if d not in saved]
def status(cur,days):
    cur.execute(f'SELECT day,rows,summary FROM {NS}.daily ORDER BY day')
    saved={}
    for d,n,q in cur.fetchall():
        require(q.get('day')==d and q.get('rows')==n and q.get('source')=='KRX_OFFICIAL','ETF_METADATA');saved[d]=n
    missing=plan(days,saved)
    return dict(base_through='20261125',latest_day=max(saved,default='20261125'),stored_sessions=len(saved),stored_rows=sum(saved.values()),missing_days=missing,inventory_verified=False,training_ready=False,orders_enabled=False),saved
CONTINUOUS_START='20261210'
def continuous_admission(cur,days,saved):
    """Read-only under the shared admission lock; never repair old gaps."""
    from forward_shadow import etf_catchup as b
    if list(saved)!=days[:len(saved)] or not set(b.DAYS)<=set(saved):
        return 'CONTINUOUS_PREFIX_INCOMPLETE'
    cur.execute(f"SELECT 1 FROM {NS}.attempt WHERE session_day=ANY(%s) AND state='FAILED' LIMIT 1",(list(b.REVIEW_SESSIONS),))
    if cur.fetchone():return 'CONTINUOUS_CATCHUP_FAILED'
    cur.execute(f'SELECT state,target_day,error FROM {NS}.attempt WHERE session_day=%s',(b.PILOT_SESSION,))
    pilot=cur.fetchone()
    cur.execute(f'SELECT day,body,digest,rows,prior_count,summary FROM {NS}.daily WHERE day=ANY(%s) ORDER BY day',(list(b.DAYS),))
    try:
        prefix,_=b.verified_prefix(pilot,cur.fetchall())
        require(prefix==list(b.DAYS),'CONTINUOUS_PREFIX')
        latest=max(saved)
        if latest not in b.DAYS:
            cur.execute(f'SELECT body,digest,rows,prior_count,summary FROM {NS}.daily WHERE day=%s',(latest,))
            row=cur.fetchone()
            require(row is not None and row[2]==saved[latest] and row[3]==saved[days[days.index(latest)-1]],'CONTINUOUS_PRIOR')
            require(verify(bytes(row[0]),row[1],latest,row[3])==row[4],'CONTINUOUS_READBACK')
    except Exception:return 'CONTINUOUS_PREFIX_UNVERIFIED'
    return None

def run(dsn,key,identity,now,admit,request=fetch,*,continuous=False):
    sessions,days,deferred=stock.publication_scope(now)
    base=dict(orders_enabled=False,training_ready=False,provider_calls_attempted=0,not_yet_published_days=deferred)
    # Completed-day data only. Start after the 08:35 stock archive slot,
    # retain cross-process admission and the one durable claim per session.
    stamp=stock.request_slot(now,sessions)
    local=now.astimezone(stock.KST)
    if not stamp or (local.hour,local.minute)<(8,45) or local.hour>=22:return dict(base,state='OUTSIDE_WINDOW')
    if local.strftime('%Y%m%d')>=CONTINUOUS_START and not continuous:return dict(base,state='CONTINUOUS_DISABLED')
    if not dsn or not key:raise ValueError('ETF_CONFIGURATION')
    if not admit():return dict(base,state='ADMISSION_DEFERRED')
    session_day=now.astimezone(stock.KST).strftime('%Y%m%d')
    with stock.tx(dsn) as cur:
        setup(cur)
        cur.execute('SELECT pg_try_advisory_xact_lock(%s)',(LOCK,))
        if cur.fetchone()!=(True,):return dict(base,state='BUSY')
        before,saved=status(cur,days)
        if continuous:
            reason=continuous_admission(cur,days,saved)
            if reason:return dict({**base,**before},state=reason)
        if not before['missing_days']:return dict({**base,**before},state='COMPLETE')
        # No retry after a durable claim, and at most one ETF request per exchange day.
        cur.execute(f"SELECT 1 FROM {NS}.attempt WHERE session_day=%s OR state='CLAIMED' OR error IN ('AUTH_DENIED','RATE_LIMITED') LIMIT 1",(session_day,))
        if cur.fetchone():return dict({**base,**before},state='HELD_OR_ALREADY_ATTEMPTED')
        # Never dispatch while existing daily archive job is marked running.
        cur.execute("SELECT to_regclass('nova_krx_daily_v1.run')")
        if cur.fetchone()[0]:
            cur.execute("SELECT 1 FROM nova_krx_daily_v1.run WHERE status='RUNNING' LIMIT 1")
            if cur.fetchone():return dict(base,state='STOCK_COLLECTION_BUSY')
        stock.budget(cur,2*1024*1024)
        day=before['missing_days'][0];prior=max((d for d in saved if d<day),default=None);count=saved[prior] if prior else BASE_COUNT
        cur.execute(f"INSERT INTO {NS}.attempt(session_day,identity,target_day,state) VALUES(%s,%s,%s,'CLAIMED') ON CONFLICT DO NOTHING",(session_day,identity,day))
        if cur.rowcount!=1:return dict(base,state='HELD_OR_ALREADY_ATTEMPTED')
    called=0;error=None
    try:
        if not admit():raise ValueError('ADMISSION_BLOCKED')
        with requests.Session() as s:
            called=1;payload=request(s,key,day)
        summary=validate(payload,day,count);packed,h=encode(payload)
        require(verify(packed,h,day,count)==summary,'ETF_READBACK')
        with stock.tx(dsn) as cur:
            stock.budget(cur,len(packed))
            cur.execute(f'INSERT INTO {NS}.daily(day,body,digest,rows,prior_count,summary) VALUES(%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING',(day,packed,h,summary['rows'],count,json.dumps(summary)))
            cur.execute(f'SELECT body,digest,prior_count FROM {NS}.daily WHERE day=%s',(day,))
            got=cur.fetchone();require(got is not None and got[1]==h and got[2]==count and verify(bytes(got[0]),h,day,count)==summary,'ETF_IMMUTABLE_CONFLICT')
            cur.execute(f"UPDATE {NS}.attempt SET state='STORED' WHERE session_day=%s AND state='CLAIMED'",(session_day,));require(cur.rowcount==1,'ETF_CLAIM_LOST')
        # Independent transaction verifies committed bytes.
        with stock.tx(dsn) as cur:
            cur.execute(f'SELECT body,digest,prior_count FROM {NS}.daily WHERE day=%s',(day,))
            got=cur.fetchone();require(got is not None and got[1]==h and verify(bytes(got[0]),h,day,got[2])==summary,'ETF_POSTCOMMIT')
    except Exception as exc:
        error=exc.category if isinstance(exc,c.ProviderUnavailable) else 'VALIDATION_OR_STORAGE_FAILED'
        with stock.tx(dsn) as cur:cur.execute(f"UPDATE {NS}.attempt SET state='FAILED',error=%s WHERE session_day=%s AND state='CLAIMED'",(error,session_day))
    with stock.tx(dsn) as cur:after,_=status(cur,days)
    return dict(after,state='FAILED' if error else ('PARTIAL' if after['missing_days'] else 'COMPLETE'),error=error,provider_calls_attempted=called,not_yet_published_days=deferred,added_day=day if not error else None)
def catchup_dispatch(now,identity,env):
    """Explicit fixed-date routing; never fall back to ordinary pilot on catch-up days."""
    from forward_shadow import etf_catchup
    t=now.astimezone(stock.KST)
    day=t.strftime('%Y%m%d')
    if '20261214'<=day<='20261230' and env.get('NOVA_ETF_ROLLING_RECOVERY_ENABLED')=='1':
        result=etf_catchup.run(env.get('DATABASE_URL','').strip(),env.get('KRX_API_KEY','').strip(),
                               identity,stock.archive_admitted,rolling=True)
        return dict(result,rolling_recovery=True)
    if day==etf_catchup.RECOVERY_SESSION and 20<=t.hour<22 and env.get('NOVA_ETF_PREFIX_RECOVERY_ENABLED')=='1':
        if env.get('NOVA_ETF_FIXED_CATCHUP_ENABLED')!='1':
            return dict(state='BLOCKED_RESEARCH_ONLY',reason='CATCHUP_DISABLED',provider_calls_attempted=0,added_days=[],orders_enabled=False,activation_authorized=False,recovery_slot=True)
        result=etf_catchup.run(env.get('DATABASE_URL','').strip(),env.get('KRX_API_KEY','').strip(),identity,stock.archive_admitted,recovery=True)
        return dict(result,recovery_slot=True)
    if day not in etf_catchup.CATCHUP_SESSIONS:return None
    if env.get('NOVA_ETF_FIXED_CATCHUP_ENABLED')!='1':
        return dict(state='BLOCKED_RESEARCH_ONLY',reason='CATCHUP_DISABLED',provider_calls_attempted=0,added_days=[],orders_enabled=False,activation_authorized=False)
    return etf_catchup.run(env.get('DATABASE_URL','').strip(),env.get('KRX_API_KEY','').strip(),identity,stock.archive_admitted)

@router.post('/pilot-v1')
def pilot(request:Request):
    from forward_shadow import etf_daily_oidc
    if os.getenv('NOVA_ETF_DAILY_PILOT_ENABLED')!='1':raise HTTPException(503,'ETF_DAILY_DISABLED')
    auth=request.headers.get('Authorization','')
    if not auth.startswith('Bearer '):raise HTTPException(401,'UNAUTHORIZED')
    try:identity=etf_daily_oidc.authenticate(auth[7:])
    except ValueError:raise HTTPException(401,'UNAUTHORIZED') from None
    try:report=catchup_dispatch(datetime.now(stock.KST),identity,os.environ)
    except Exception:raise HTTPException(503,'ETF_CATCHUP_UNAVAILABLE') from None
    if report is not None:return JSONResponse(report,headers={'Cache-Control':'no-store'})
    if not LOCAL.acquire(blocking=False):raise HTTPException(409,'ETF_DAILY_BUSY')
    try:
        report=run(os.getenv('DATABASE_URL','').strip(),os.getenv('KRX_API_KEY','').strip(),identity,datetime.now(stock.KST),stock.archive_admitted,continuous=os.getenv('NOVA_ETF_CONTINUOUS_ENABLED')=='1')
        return JSONResponse(report,headers={'Cache-Control':'no-store'})
    except Exception:raise HTTPException(503,'ETF_DAILY_UNAVAILABLE') from None
    finally:LOCAL.release()
