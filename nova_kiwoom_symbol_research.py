"""Verified-archive membership, bounded multi-symbol Kiwoom research.
All supported KOSPI/KOSDAQ symbols may be selected, never an unbounded scan.
Only four already observed public REST families. No orders, scoring, fallback
to unverified symbols, or alteration of existing Samsung pilot evidence.
The first expansion is explicitly dated; not an automatic daily collector.
"""
import hashlib,json,re,time
from datetime import date,datetime,timedelta,time as walltime
from krx_publication import local,KST,latest_published
from krx_calendar_verified import get_krx_session_dates
from nova_kiwoom_program_pilot import _transport,issue_token,native_summary,PROGRAM_PATH,INVESTOR_PATH,DAILY_PATH
from nova_kiwoom_strength_pilot import native_strength
from nova_kiwoom_investor_pilot import native_investor
from nova_kiwoom_regular_crosscheck import parse_kiwoom,FIELDS
from nova_kiwoom_evidence_bundle import decode
from nova_kiwoom_sector_risk_research import META

KINDS=('strength','investor','program','daily')
DAY=date(2026,12,8)
CLAIMS='public.nova_kiwoom_universe_claim_v1'
TABLE='public.nova_kiwoom_symbol_research_v1'
MAX_SYMBOLS=2
MAX_BODY=64000

def symbol_ok(s):
    return isinstance(s,str) and re.fullmatch(r'[0-9]{6}[.]K[SQ]',s) is not None

def archive_members(record,day):
    from forward_shadow.daily_archive import verify
    from forward_shadow.collector import SERVICES,canonical,convert
    packed,digest,summary,n=record
    counts=summary.get('market_counts',{})
    if summary.get('source')!='KRX_OFFICIAL' or summary.get('complete') is not True or summary.get('day')!=day or set(counts)!={'KOSPI','KOSDAQ'} or sum(counts.values())!=n:
        raise ValueError('ARCHIVE_METADATA')
    obj=verify(bytes(packed),digest,day)
    _,manifest=convert({k:canonical(v) for k,v in obj.items()},day,counts)
    if any(manifest[k]!=summary.get(k) for k in ('sha256','response_sha256','market_counts','index_close')):
        raise ValueError('ARCHIVE_READBACK')
    members={};codes=set()
    for service,(kind,market) in SERVICES.items():
        if kind!='sto':continue
        for row in obj[service]['OutBlock_1']:
            code=row['ISU_CD'];symbol=code+('.KS' if market=='KOSPI' else '.KQ')
            if not isinstance(code,str) or not re.fullmatch(r'[0-9A-Z]{6}',code) or code in codes:raise ValueError('UNIVERSE_IDENTITY')
            codes.add(code)
            # The existing NOVA search and these Kiwoom adapters support
            # six-digit codes only. Preserve total archive reconciliation
            # while excluding other code formats from network admission.
            if symbol_ok(symbol):members[symbol]=row
    if len(codes)!=n or not members:raise ValueError('UNIVERSE_COUNT')
    return members

def sessions(now):
    now=local(now)
    cal=get_krx_session_dates(now.date()-timedelta(days=40),now.date())
    target=latest_published(now,cal)
    days=[d for d in cal if target is not None and d<=target][-5:]
    if len(days)!=5:raise ValueError('CALENDAR')
    return days

def guard(c):
    c.execute("SET LOCAL statement_timeout='8s'");c.execute("SET LOCAL lock_timeout='3s'")
    if c.execute('SELECT current_database()').fetchone()!=('neondb',):raise ValueError('DB_SCOPE')

def load_scope(dsn,days):
    import psycopg
    day=days[-1].strftime('%Y%m%d')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY');guard(c)
        record=c.execute("SELECT body,digest,summary,stock_rows FROM nova_krx_daily_v1.daily WHERE day=%s AND octet_length(body)<=2000000",(day,)).fetchone()
        if record is None:raise ValueError('ARCHIVE_MISSING')
        return archive_members(record,day)

def select_symbols(raw,members):
    values=raw.split(',') if isinstance(raw,str) and raw else []
    if not 1<=len(values)<=MAX_SYMBOLS or len(set(values))!=len(values) or any(not symbol_ok(v) or v not in members for v in values):
        raise ValueError('SYMBOL_SCOPE')
    return tuple(values)

def request_spec(kind,symbol,days,members):
    if kind not in KINDS or not symbol_ok(symbol) or symbol not in members or len(days)!=5 or list(days)!=sorted(set(days)):
        raise ValueError('REQUEST_SCOPE')
    code=symbol[:6];day=days[-1].strftime('%Y%m%d')
    if kind=='strength':return PROGRAM_PATH,'ka10047',{'stk_cd':code}
    if kind=='investor':return INVESTOR_PATH,'ka10059',{'stk_cd':code,'dt':day,'amt_qty_tp':'2','trde_tp':'0','unit_tp':'1'}
    if kind=='program':return PROGRAM_PATH,'ka90013',{'stk_cd':code,'amt_qty_tp':'2','date':day}
    return DAILY_PATH,'ka11081',{'stk_cd':code,'base_dt':day,'upd_stkpc_tp':'0'}

def daily_compare(obj,symbol,day,row,kis=None):
    from decimal import Decimal
    bar=parse_kiwoom(obj,symbol=symbol[:6],session_date=day)
    fields=dict(open='TDD_OPNPRC',high='TDD_HGPRC',low='TDD_LWPRC',close='TDD_CLSPRC',volume='ACC_TRDVOL')
    krx={}
    for k,v in fields.items():
        n=Decimal(str(row[v]).replace(',',''))
        if not n.is_finite() or n!=n.to_integral_value() or n<=0:raise ValueError('KRX_BAR')
        krx[k]=int(n)
    result=dict(state='DAILY_NUMERICAL_RESEARCH_ONLY',krx_mismatch=[k for k in FIELDS if krx[k]!=bar[k]],
                krx_minus_kiwoom_volume=krx['volume']-bar['volume'],kiwoom=bar,krx=krx,
                kis_available=kis is not None,kis_mismatch=[k for k in FIELDS if kis[k]!=bar[k]] if kis is not None else None,
                session_scope_verified=False)
    return result

def archived_kis(dsn,symbol,days,now):
    from nova_kiwoom_crosscheck_archive_input import run
    try:
        records,_=run(dsn,symbol=symbol,session_date=days[-1],now=now)
        return records.get('KIS')
    except Exception:return None

def check_private(obj,credentials,raw):
    for secret in credentials:
        if not isinstance(secret,str) or not secret or secret.encode() in raw:raise ValueError('CREDENTIAL_ECHO')
    def walk(v):
        if isinstance(v,dict):
            for k,x in v.items():
                if k.lower() in ('token','access_token','refresh_token','appkey','secretkey','authorization','account_no','acnt_no'):
                    raise ValueError('PRIVATE_FIELD')
                walk(x)
        elif isinstance(v,list):
            for x in v:walk(x)
        elif isinstance(v,str) and any(secret in v for secret in credentials):raise ValueError('CREDENTIAL_ECHO')
    walk(obj)

def capture(session,token,kind,symbol,days,members,now,credentials,kis=None):
    path,api,body=request_spec(kind,symbol,days,members)
    if not re.fullmatch(r'[A-Za-z0-9._~+/=-]{1,1000}',token):raise ValueError('TOKEN')
    start=local(now())
    raw,_=_transport(session,path,body,{'authorization':'Bearer '+token,'api-id':api,'cont-yn':'N','next-key':''})
    finish=local(now())
    if finish.date()!=start.date() or not 0<=(finish-start).total_seconds()<=30:raise ValueError('CLOCK')
    obj=decode(raw);check_private(obj,credentials,raw)
    if kind=='strength':q=native_strength(obj,days,start.date())
    elif kind=='investor':q=native_investor(obj,days,start.date())
    elif kind=='program':q=dict(native_summary(obj,days),state='PROGRAM_NATIVE_RESEARCH_ONLY')
    else:q=daily_compare(obj,symbol,days[-1],members[symbol],kis)
    return dict({**q,**META},kind=kind,symbol=symbol,api_id=api,asof=days[-1].isoformat(),
                observed_at=finish.isoformat(),response_symbol_verified=kind=='daily',response_sha256=hashlib.sha256(raw).hexdigest(),response_bytes=len(raw))

def eligible(now):
    now=local(now)
    return now.date()==DAY and walltime(16)<=now.time()<walltime(23,30)

def claim(dsn,now,symbols,asof):
    import psycopg
    if not eligible(now):raise ValueError('DATE')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c)
        if c.execute('SELECT pg_database_size(current_database())').fetchone()[0]+16*1024*1024>350*1024*1024:raise ValueError('STORAGE')
        c.execute(f'CREATE TABLE IF NOT EXISTS {CLAIMS}(day date PRIMARY KEY, symbols text[] NOT NULL, asof date NOT NULL, claimed_at timestamptz NOT NULL DEFAULT clock_timestamp())')
        return c.execute(f'INSERT INTO {CLAIMS}(day,symbols,asof) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING RETURNING day',(now.date(),list(symbols),asof)).fetchone() is not None

def save(dsn,day,symbol,asof,reports,credentials):
    import psycopg
    if not symbol_ok(symbol) or set(reports)!=set(KINDS):raise ValueError('REPORT_SCOPE')
    body=json.dumps(reports,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    if not 0<len(body)<=MAX_BODY or any(v.encode() in body for v in credentials):raise ValueError('BODY')
    digest=hashlib.sha256(body).hexdigest()
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c)
        row=c.execute(f'SELECT symbols,asof,claimed_at,clock_timestamp() FROM {CLAIMS} WHERE day=%s',(day,)).fetchone()
        if not row or symbol not in row[0] or asof!=row[1] or (row[3]-row[2]).total_seconds()>300:raise ValueError('CLAIM')
        for report in reports.values():
            if report.get('state')=='QUERY_OR_VALIDATION_FAILED':continue
            t=datetime.fromisoformat(report['observed_at'])
            if not row[2]<=t<=row[3] or report['symbol']!=symbol or report['asof']!=asof.isoformat():raise ValueError('REPORT_CLOCK')
        c.execute(f'CREATE TABLE IF NOT EXISTS {TABLE}(day date NOT NULL,symbol text NOT NULL,asof date NOT NULL,digest text NOT NULL,body bytea NOT NULL CHECK(octet_length(body)<=64000),stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),PRIMARY KEY(day,symbol))')
        if c.execute(f'INSERT INTO {TABLE}(day,symbol,asof,digest,body) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING day',(day,symbol,asof,digest,body)).fetchone() is None:raise ValueError('IMMUTABLE')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c);got=c.execute(f'SELECT digest,body FROM {TABLE} WHERE day=%s AND symbol=%s',(day,symbol)).fetchone()
        if not got or got[0]!=digest or bytes(got[1])!=body:raise ValueError('READBACK')
    return digest

def run(session,observed,env,now,*,scope=load_scope,claim_once=claim,save_once=save,clock=lambda:datetime.now(KST),sleep=time.sleep):
    now=local(now)
    q=dict(META,state='DISABLED',token_calls=0,quote_calls=0,stored_symbols=0)
    if env.get('NOVA_KIWOOM_UNIVERSE_DATE')!=now.date().isoformat() or not eligible(now):return q
    if observed.get('status')!='OBSERVED' or observed.get('ipv4')!=env.get('NOVA_KIWOOM_REGISTERED_IP') or not observed.get('in_reported_ranges'):return dict(q,state='REGISTERED_IP_MISMATCH')
    key=env.get('KIWOOM_APP_KEY','').strip();secret=env.get('KIWOOM_APP_SECRET','').strip();dsn=env.get('DATABASE_URL','').strip()
    if not all((key,secret,dsn)):return dict(q,state='CONFIG_MISSING')
    try:
        days=sessions(now);members=scope(dsn,days);symbols=select_symbols(env.get('NOVA_KIWOOM_UNIVERSE_SYMBOLS'),members)
        if not claim_once(dsn,now,symbols,days[-1]):return dict(q,state='ALREADY_CLAIMED')
    except Exception:return dict(q,state='SCOPE_OR_CLAIM_UNAVAILABLE')
    q.update(token_calls=1,archive_day=days[-1].isoformat(),universe_count=len(members),six_digit_codes_only=True,selected_symbols=list(symbols),results={})
    try:token=issue_token(session,key,secret)
    except Exception:return dict(q,state='AUTH_FAILED')
    creds=(key,secret,token)
    for symbol in symbols:
        reports={}
        for kind in KINDS:
            if q['quote_calls']:sleep(3)
            if not eligible(clock()) or sessions(clock())!=days:return dict(q,state='PUBLICATION_BOUNDARY')
            q['quote_calls']+=1
            try:
                kis=archived_kis(dsn,symbol,days,clock()) if kind=='daily' else None
                reports[kind]=capture(session,token,kind,symbol,days,members,clock,creds,kis)
            except Exception:reports[kind]=dict(META,state='QUERY_OR_VALIDATION_FAILED',symbol=symbol,kind=kind)
        q['results'][symbol]={k:v['state'] for k,v in reports.items()}
        try:
            save_once(dsn,now.date(),symbol,days[-1],reports,creds);q['stored_symbols']+=1
        except Exception:return dict(q,state='STORE_UNCONFIRMED')
    return dict(q,state='RESEARCH_REPORT_READBACK')

def project(row,symbol,now):
    if not symbol_ok(symbol):raise ValueError('SYMBOL')
    base=dict(META,symbol=symbol,provider_calls=0,reports={},version='NOVA-KIWOOM-SYMBOL-RESEARCH-V1')
    if row is None:return dict(base,state='NO_EVIDENCE')
    day,asof,digest,body,stored,claimed=row
    if body is None or not 0<len(body)<=MAX_BODY or hashlib.sha256(bytes(body)).hexdigest()!=digest or not claimed<=stored<=local(now):
        raise ValueError('REPORT_INTEGRITY')
    reports=json.loads(bytes(body))
    if set(reports)!=set(KINDS):raise ValueError('REPORT_SCOPE')
    for kind,v in reports.items():
        if v.get('symbol')!=symbol or v.get('kind')!=kind or v.get('research_only') is not True or v.get('signal_authorized') is not False or v.get('orders_enabled') is not False:
            raise ValueError('REPORT_IDENTITY')
        if v['state']!='QUERY_OR_VALIDATION_FAILED':
            if v.get('asof')!=asof.isoformat() or not claimed<=datetime.fromisoformat(v['observed_at'])<=stored or not re.fullmatch(r'[a-f0-9]{64}',v.get('response_sha256','')):
                raise ValueError('REPORT_CLOCK')
    return dict(base,state='STORED_RESEARCH_ONLY',archive_day=asof.isoformat(),stored_at=local(stored).isoformat(),integrity_verified=True,reports=reports)

def read(dsn,symbol,now):
    if not symbol_ok(symbol):raise ValueError('SYMBOL')
    import psycopg
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute('SET TRANSACTION READ ONLY');guard(c)
        if c.execute('SELECT to_regclass(%s)',(TABLE,)).fetchone()==(None,):return project(None,symbol,now)
        row=c.execute(f'SELECT r.day,r.asof,r.digest,CASE WHEN octet_length(r.body)<=64000 THEN r.body ELSE NULL END,r.stored_at,a.claimed_at FROM {TABLE} r JOIN {CLAIMS} a ON a.day=r.day WHERE r.symbol=%s AND r.symbol=ANY(a.symbols) AND r.asof=a.asof ORDER BY r.day DESC LIMIT 1',(symbol,)).fetchone()
        return project(row,symbol,now)
