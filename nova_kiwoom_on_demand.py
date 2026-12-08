"""Explicit owner-authorized, bounded on-demand public stock research.

Disabled unless enabled AND today's date is armed. Separate immutable cache
and durable claim; no polling, automatic retry, order access, live signal
changes, or modification of the previous pilot ledgers. A crash can leave
an active claim, which must be reviewed rather than automatically expired.
"""
import hashlib,json,time
from datetime import datetime,time as walltime
from krx_publication import local,KST
from nova_kiwoom_symbol_research import (KINDS,MAX_BODY,symbol_ok,sessions,load_scope,guard,
    capture,archived_kis,project,read as read_pilot)
from nova_kiwoom_program_pilot import issue_token
from nova_kiwoom_sector_risk_research import META
from nova_render_egress_probe import observe

CLAIMS='public.nova_kiwoom_on_demand_claim_v1'
TABLE='public.nova_kiwoom_on_demand_report_v1'
LOCK=601576230
ARCHIVE_ADMISSION_LOCK=601576221
MAX_SYMBOLS_PER_DAY=6
PAUSE=3
FAILURES=frozenset(('HTTP_REJECTED','PROVIDER_REJECTED','RESPONSE_LIMIT','ROWS','ROW','DATE',
    'FUTURE_ROW','DUPLICATE_OR_NONSESSION','NATIVE_QUANTITY','NATIVE_ACCOUNTING',
    'EXCHANGE_CODE_UNRECOGNIZED','MIXED_EXCHANGE_CODES','MISSING_SESSION','ZERO_OR_UNKNOWN_STRENGTH',
    'NATIVE_NET_MISSING','FUTURE_OR_DUPLICATE','NONSESSION','STRENGTH','RESPONSE','CREDENTIAL_ECHO',
    'PRIVATE_FIELD','CLOCK','REQUEST_SCOPE','OHLCV','INTEGER','DATE_SCOPE','KRX_BAR','DUPLICATE_JSON_KEY'))

def reason(exc):
    # Allowlist only; never expose provider text, request, secrets, or raw body.
    return str(exc) if type(exc) is ValueError and str(exc) in FAILURES else 'TRANSPORT_OR_VALIDATION_UNKNOWN'

def allowed(env,now):
    now=local(now);today=now.date().isoformat()
    return (env.get('NOVA_KIWOOM_ON_DEMAND_ENABLED')=='1'
        and env.get('NOVA_KIWOOM_ON_DEMAND_DATE')==today
        and bool(env.get('NOVA_ACCESS_TOKEN'))
        and walltime(16)<=now.time()<walltime(23,30)
        and env.get('NOVA_PROGRAM_CLOUD_ENABLED')!='1'
        and all(env.get(k)!=today for k in ('NOVA_KIWOOM_AUTH_PROBE_DATE',
            'NOVA_KIWOOM_REMAINING_DATE','NOVA_KIWOOM_UNIVERSE_DATE','NOVA_RENDER_EGRESS_PROBE_DATE')))

def read(dsn,symbol,now):
    if not symbol_ok(symbol):raise ValueError('SYMBOL')
    import psycopg
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute('SET TRANSACTION READ ONLY');guard(c)
        if c.execute('SELECT to_regclass(%s)',(TABLE,)).fetchone()==(None,):return project(None,symbol,now)
        row=c.execute(f"""SELECT r.day,r.asof,r.digest,CASE WHEN octet_length(r.body)<=64000 THEN r.body ELSE NULL END,
            r.stored_at,a.claimed_at FROM {TABLE} r JOIN {CLAIMS} a ON a.day=r.day AND a.symbol=r.symbol
            WHERE r.symbol=%s AND r.asof=a.asof AND a.state='STORED' ORDER BY r.asof DESC,r.stored_at DESC LIMIT 1""",(symbol,)).fetchone()
        return project(row,symbol,now)

def read_latest(dsn,symbol,now):
    a=read_pilot(dsn,symbol,now);b=read(dsn,symbol,now)
    valid=[q for q in (a,b) if q['state']=='STORED_RESEARCH_ONLY']
    return max(valid,key=lambda q:(q['archive_day'],q['stored_at'])) if valid else a

def complete_cache(q,asof):
    states={'strength':'NATIVE_STRENGTH_RESEARCH_ONLY','investor':'NATIVE_INVESTOR_RESEARCH_ONLY',
        'program':'PROGRAM_NATIVE_RESEARCH_ONLY','daily':'DAILY_NUMERICAL_RESEARCH_ONLY'}
    return (q.get('state')=='STORED_RESEARCH_ONLY' and q.get('archive_day')==asof.isoformat()
        and q.get('integrity_verified') is True and all(q.get('reports',{}).get(k,{}).get('state')==v for k,v in states.items()))

def claim(dsn,day,symbol,asof):
    import psycopg
    if not symbol_ok(symbol) or asof>=day:raise ValueError('CLAIM_SCOPE')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c)
        if c.execute('SELECT pg_try_advisory_xact_lock(%s)',(LOCK,)).fetchone()!=(True,):return 'BUSY'
        if c.execute('SELECT pg_try_advisory_xact_lock(%s)',(ARCHIVE_ADMISSION_LOCK,)).fetchone()!=(True,):return 'COLLECTION_BUSY'
        if c.execute("SELECT to_regclass('nova_krx_daily_v1.run')").fetchone()!=(None,) and c.execute("SELECT 1 FROM nova_krx_daily_v1.run WHERE status='RUNNING' LIMIT 1").fetchone():return 'COLLECTION_BUSY'
        if c.execute("SELECT to_regclass('nova_aae_etf_daily_v1.attempt')").fetchone()!=(None,) and c.execute("SELECT 1 FROM nova_aae_etf_daily_v1.attempt WHERE state='CLAIMED' LIMIT 1").fetchone():return 'COLLECTION_BUSY'
        if c.execute('SELECT pg_database_size(current_database())').fetchone()[0]+16*1024*1024+MAX_BODY>350*1024*1024:return 'STORAGE_GUARD'
        c.execute(f"""CREATE TABLE IF NOT EXISTS {CLAIMS}(day date NOT NULL,symbol text NOT NULL,asof date NOT NULL,
            state text NOT NULL CHECK(state IN ('CLAIMED','STORED','FAILED')),
            claimed_at timestamptz NOT NULL DEFAULT clock_timestamp(),PRIMARY KEY(day,symbol))""")
        if c.execute(f"SELECT 1 FROM {CLAIMS} WHERE state='CLAIMED' LIMIT 1").fetchone():return 'BUSY'
        if c.execute(f'SELECT 1 FROM {CLAIMS} WHERE day=%s AND symbol=%s',(day,symbol)).fetchone():return 'ALREADY_CLAIMED'
        if c.execute(f'SELECT count(*) FROM {CLAIMS} WHERE day=%s',(day,)).fetchone()[0]>=MAX_SYMBOLS_PER_DAY:return 'DAILY_BUDGET'
        # No unbounded retries. Claim is committed before the first token request.
        c.execute(f"INSERT INTO {CLAIMS}(day,symbol,asof,state) VALUES(%s,%s,%s,'CLAIMED')",(day,symbol,asof))
        return 'CLAIMED'

def mark_failed(dsn,day,symbol):
    import psycopg
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c);c.execute(f"UPDATE {CLAIMS} SET state='FAILED' WHERE day=%s AND symbol=%s AND state='CLAIMED'",(day,symbol))

def store(dsn,day,symbol,asof,reports,credentials):
    import psycopg
    if set(reports)!=set(KINDS):raise ValueError('REPORT_SCOPE')
    body=json.dumps(reports,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    if not 0<len(body)<=MAX_BODY or any(v.encode() in body for v in credentials):raise ValueError('BODY')
    digest=hashlib.sha256(body).hexdigest()
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c)
        row=c.execute(f"SELECT asof,claimed_at,clock_timestamp() FROM {CLAIMS} WHERE day=%s AND symbol=%s AND state='CLAIMED' FOR UPDATE",(day,symbol)).fetchone()
        if not row or row[0]!=asof or not 0<=(row[2]-row[1]).total_seconds()<=180:raise ValueError('CLAIM')
        if c.execute('SELECT pg_database_size(current_database())').fetchone()[0]+16*1024*1024+len(body)>350*1024*1024:raise ValueError('STORAGE_GUARD')
        # Reuse the same projection validation before persisting any report.
        project((day,asof,digest,body,row[2],row[1]),symbol,row[2])
        c.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE}(day date NOT NULL,symbol text NOT NULL,asof date NOT NULL,
            digest text NOT NULL,body bytea NOT NULL CHECK(octet_length(body)<=64000),
            stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),PRIMARY KEY(day,symbol))""")
        c.execute(f'INSERT INTO {TABLE}(day,symbol,asof,digest,body) VALUES(%s,%s,%s,%s,%s)',(day,symbol,asof,digest,body))
        changed=c.execute(f"UPDATE {CLAIMS} SET state='STORED' WHERE day=%s AND symbol=%s AND state='CLAIMED'",(day,symbol))
        if changed.rowcount!=1:raise ValueError('CLAIM')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute('SET TRANSACTION READ ONLY');guard(c)
        got=c.execute(f'SELECT digest,body FROM {TABLE} WHERE day=%s AND symbol=%s',(day,symbol)).fetchone()
        if not got or got[0]!=digest or bytes(got[1])!=body:raise ValueError('READBACK')
    return digest

def collect(session,env,symbol,now,*,scope=load_scope,cache=read_latest,check_ip=observe,claim_once=claim,
            save_once=store,fail_once=mark_failed,clock=lambda:datetime.now(KST),sleep=time.sleep):
    now=local(now)
    q=dict(META,symbol=symbol,state='DISABLED',token_calls=0,quote_calls=0,stored=False)
    if not allowed(env,now):return q
    if not symbol_ok(symbol):return dict(q,state='INVALID_SYMBOL')
    key=env.get('KIWOOM_APP_KEY','').strip();secret=env.get('KIWOOM_APP_SECRET','').strip();dsn=env.get('DATABASE_URL','').strip()
    if not all((key,secret,dsn,env.get('NOVA_KIWOOM_REGISTERED_IP'))):return dict(q,state='CONFIG_MISSING')
    try:
        days=sessions(now);members=scope(dsn,days)
        if symbol not in members:return dict(q,state='UNKNOWN_SYMBOL')
        cached=cache(dsn,symbol,now)
        if complete_cache(cached,days[-1]):
            return dict(q,state='CACHE_HIT',stored=True)
        ip=check_ip(session)
        if ip.get('status')!='OBSERVED' or ip.get('ipv4')!=env.get('NOVA_KIWOOM_REGISTERED_IP') or not ip.get('in_reported_ranges'):
            return dict(q,state='REGISTERED_IP_MISMATCH')
        if not allowed(env,clock()) or sessions(clock())!=days:return dict(q,state='PUBLICATION_BOUNDARY')
        state=claim_once(dsn,now.date(),symbol,days[-1])
        if state!='CLAIMED':return dict(q,state=state)
    except Exception:return dict(q,state='PREFLIGHT_UNAVAILABLE')
    done=False
    try:
        q['token_calls']=1
        token=issue_token(session,key,secret);creds=(key,secret,token)
        reports={}
        for k in KINDS:
            if q['quote_calls']:sleep(PAUSE)
            if not allowed(env,clock()) or sessions(clock())!=days:return dict(q,state='PUBLICATION_BOUNDARY')
            q['quote_calls']+=1
            try:
                kis=archived_kis(dsn,symbol,days,clock()) if k=='daily' else None
                reports[k]=capture(session,token,k,symbol,days,members,clock,creds,kis)
            except Exception as exc:
                reports[k]=dict(META,kind=k,symbol=symbol,state='QUERY_OR_VALIDATION_FAILED',reason=reason(exc))
                # A provider rejection may be quota or authorization. Do not
                # continue issuing requests after an HTTP/provider rejection.
                if reports[k]['reason'] in ('HTTP_REJECTED','PROVIDER_REJECTED','TRANSPORT_OR_VALIDATION_UNKNOWN'):
                    for missing in KINDS:
                        if missing not in reports:reports[missing]=dict(META,kind=missing,symbol=symbol,state='QUERY_OR_VALIDATION_FAILED',reason='SKIPPED_AFTER_FAILURE')
                    break
        digest=save_once(dsn,now.date(),symbol,days[-1],reports,creds);done=True
        return dict(q,state='RESEARCH_REPORT_READBACK',stored=True,digest=digest,
            results={k:{'state':v['state'],'reason':v.get('reason')} for k,v in reports.items()})
    except Exception:return dict(q,state='AUTH_OR_STORE_UNCONFIRMED')
    finally:
        if not done:
            try:fail_once(dsn,now.date(),symbol)
            except Exception:pass
