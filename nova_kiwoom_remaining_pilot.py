"""Explicit bounded read-only Kiwoom pilot for remaining four features.
Fixed date/phase pairs only, including Dec 10 and 11 intraday rechecks. Separate immutable claims and summaries,
no mutation of prior strength evidence, no automatic retry or orders.
"""
import hashlib,json,time as clock
from datetime import date,datetime,time
from krx_publication import local,KST
from krx_calendar_verified import get_krx_calendar
from nova_kiwoom_program_pilot import issue_token,post,PROGRAM_PATH,INVESTOR_PATH
from nova_kiwoom_evidence_bundle import capture,verify,decode
from nova_kiwoom_microstructure_research import profile_snapshot,depth_snapshot,trade_event,summarize_events,trade_field_formats
from nova_kiwoom_sector_risk_research import META
SYMBOL='005930.KS'
PROFILE={'mrkt_tp':'001','prps_cnctr_rt':'0','cur_prc_entry':'1','prpscnt':'10','cycle_tp':'50','stex_tp':'1'}
PHASES={'daily':date(2026,12,8),'intraday':date(2026,12,9)}
CLAIMS='public.nova_kiwoom_remaining_claim_v1'
REPORTS='public.nova_kiwoom_remaining_report_v1'
WS='wss://api.kiwoom.com:10000/api/websocket'
MAX_BODY=200000
MAX_INTRADAY_ATTEMPTS=10
REPEAT_COOLDOWN_SECONDS=60
REPEAT_CLAIMS='public.nova_kiwoom_remaining_repeat_claim_v1'
REPEAT_REPORTS='public.nova_kiwoom_remaining_repeat_report_v1'
REPEAT_LOCK=601576239

def eligible(phase,now):
    now=local(now)
    if PHASES.get(phase)!=now.date() and not (phase=='intraday' and now.date() in (date(2026,12,10),date(2026,12,11))):return False
    if phase=='daily':return time(16)<=now.time()<time(23,30)
    # Bounded Dec 10/11 rechecks: any verified regular session time.
    # Keep the historical Dec 9 window and immutable daily claim unchanged.
    if now.date()==date(2026,12,9) and not (time(9,10)<=now.time()<time(9,40)):return False
    cal=get_krx_calendar(now.date());d=now.date().isoformat()
    return cal.is_session(d) and cal.session_open(d).to_pydatetime()<=now<cal.session_close(d).to_pydatetime()

def guard(c):
    c.execute("SET LOCAL statement_timeout='5s'");c.execute("SET LOCAL lock_timeout='3s'")
    if c.execute('SELECT current_database()').fetchone()!=('neondb',):raise ValueError('DB_SCOPE')

def claim(dsn,phase,now):
    import psycopg
    if not eligible(phase,now):raise ValueError('PHASE')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c)
        if c.execute('SELECT pg_database_size(current_database())').fetchone()[0]+16*1024*1024>350*1024*1024:raise ValueError('STORAGE_GUARD')
        c.execute(f"CREATE TABLE IF NOT EXISTS {CLAIMS}(day date NOT NULL,phase text NOT NULL CHECK(phase IN ('daily','intraday')),claimed_at timestamptz NOT NULL DEFAULT clock_timestamp(),PRIMARY KEY(day,phase))")
        return c.execute(f'INSERT INTO {CLAIMS}(day,phase) VALUES(%s,%s) ON CONFLICT DO NOTHING RETURNING day',(now.date(),phase)).fetchone() is not None

def save(dsn,phase,now,reports,credentials):
    import psycopg
    body=json.dumps(reports,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    if len(body)>MAX_BODY or any(v.encode() in body for v in credentials):raise ValueError('BODY_GUARD')
    h=hashlib.sha256(body).hexdigest()
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c)
        claimed=c.execute(f'SELECT claimed_at,clock_timestamp() FROM {CLAIMS} WHERE day=%s AND phase=%s',(now.date(),phase)).fetchone()
        if not claimed or not claimed[0]<=now<=claimed[1] or (claimed[1]-now).total_seconds()>180:raise ValueError('CLAIM_CLOCK')
        c.execute(f'CREATE TABLE IF NOT EXISTS {REPORTS}(day date NOT NULL,phase text NOT NULL,observed_at timestamptz NOT NULL,digest text NOT NULL,body bytea NOT NULL CHECK(octet_length(body)<=200000),stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),PRIMARY KEY(day,phase))')
        if c.execute(f'INSERT INTO {REPORTS}(day,phase,observed_at,digest,body) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING day',(now.date(),phase,now,h,body)).fetchone() is None:raise ValueError('DUPLICATE')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c);q=c.execute(f'SELECT digest,body,stored_at FROM {REPORTS} WHERE day=%s AND phase=%s',(now.date(),phase)).fetchone()
        if not q or q[0]!=h or bytes(q[1])!=body or q[2]<now:raise ValueError('READBACK')
    return h

def repeat_allowed(previous,now):
    """Only a completed, intact observation with successful REST and WS
    may admit the next explicit attempt. No retries on provider errors."""
    if not previous:return False
    digest,body,stored=previous
    try:
        body=bytes(body)
        if hashlib.sha256(body).hexdigest()!=digest:return False
        if (now-stored).total_seconds()<REPEAT_COOLDOWN_SECONDS:return False
        r=json.loads(body)
        return (r['depth']['state']=='DEPTH_SNAPSHOT_RESEARCH_ONLY'
            and r['trades']['state'] in ('CONNECTED_INSUFFICIENT_VALID_EVENTS','OBSERVED_EVENT_WINDOW_RESEARCH_ONLY')
            and r['trades'].get('stream_connected') is True)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return False

def repeat_attempt_constraint(c):
    """Upgrade only the known legacy bound; retain all rows, keys and FKs.
    Called under the existing transaction-level repeat admission lock."""
    name='nova_kiwoom_remaining_repeat_claim_v1_attempt_check'
    row=c.execute("SELECT pg_get_expr(conbin,conrelid),convalidated FROM pg_constraint WHERE conrelid=to_regclass(%s) AND conname=%s AND contype='c'",(REPEAT_CLAIMS,name)).fetchone()
    if not row or row[1] is not True:raise ValueError('REPEAT_SCHEMA')
    import re
    expression=re.sub(r'[\s()]','',row[0])
    if expression=='attempt>=2ANDattempt<=10':return
    if expression!='attempt>=2ANDattempt<=5':raise ValueError('REPEAT_SCHEMA')
    # Widen precisely the old check constraint in a single transaction.
    # No data deletion, overwrite or claim release.
    c.execute(f'ALTER TABLE {REPEAT_CLAIMS} ADD CONSTRAINT nova_repeat_attempt_bound_v2 CHECK(attempt BETWEEN 2 AND 10)')
    c.execute(f'ALTER TABLE {REPEAT_CLAIMS} DROP CONSTRAINT {name}')
    c.execute(f'ALTER TABLE {REPEAT_CLAIMS} RENAME CONSTRAINT nova_repeat_attempt_bound_v2 TO {name}')

def claim_repeat(dsn,phase,now,attempt):
    import psycopg
    if phase!='intraday' or type(attempt) is not int or not 2<=attempt<=MAX_INTRADAY_ATTEMPTS or not eligible(phase,now):raise ValueError('PHASE_OR_ATTEMPT')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c)
        if c.execute('SELECT pg_try_advisory_xact_lock(%s)',(REPEAT_LOCK,)).fetchone()!=(True,):return False
        if c.execute('SELECT pg_database_size(current_database())').fetchone()[0]+16*1024*1024>350*1024*1024:raise ValueError('STORAGE_GUARD')
        stamp=c.execute('SELECT clock_timestamp()').fetchone()[0]
        if abs((stamp-now).total_seconds())>30 or not eligible(phase,stamp):return False
        c.execute(f"CREATE TABLE IF NOT EXISTS {REPEAT_CLAIMS}(day date NOT NULL,attempt integer NOT NULL CHECK(attempt BETWEEN 2 AND 10),claimed_at timestamptz NOT NULL DEFAULT clock_timestamp(),PRIMARY KEY(day,attempt))")
        c.execute(f"CREATE TABLE IF NOT EXISTS {REPEAT_REPORTS}(day date NOT NULL,attempt integer NOT NULL,observed_at timestamptz NOT NULL,digest text NOT NULL,body bytea NOT NULL CHECK(octet_length(body)<=200000),stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),PRIMARY KEY(day,attempt),FOREIGN KEY(day,attempt) REFERENCES {REPEAT_CLAIMS}(day,attempt))")
        repeat_attempt_constraint(c)
        if attempt==2:
            previous=c.execute(f"SELECT r.digest,r.body,r.stored_at FROM {REPORTS} r JOIN {CLAIMS} c USING(day,phase) WHERE r.day=%s AND r.phase='intraday'",(now.date(),)).fetchone()
        else:
            previous=c.execute(f"SELECT r.digest,r.body,r.stored_at FROM {REPEAT_REPORTS} r JOIN {REPEAT_CLAIMS} c USING(day,attempt) WHERE r.day=%s AND r.attempt=%s",(now.date(),attempt-1)).fetchone()
        if not repeat_allowed(previous,stamp):return False
        # Never admit a second active claim or skip/reuse an attempt.
        if c.execute(f"SELECT 1 FROM {REPEAT_CLAIMS} c LEFT JOIN {REPEAT_REPORTS} r USING(day,attempt) WHERE c.day=%s AND r.attempt IS NULL LIMIT 1",(now.date(),)).fetchone():return False
        return c.execute(f"INSERT INTO {REPEAT_CLAIMS}(day,attempt) VALUES(%s,%s) ON CONFLICT DO NOTHING RETURNING attempt",(now.date(),attempt)).fetchone() is not None

def save_repeat(dsn,phase,now,reports,credentials,attempt):
    import psycopg
    if phase!='intraday' or type(attempt) is not int or not 2<=attempt<=MAX_INTRADAY_ATTEMPTS:raise ValueError('ATTEMPT')
    body=json.dumps(reports,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    if len(body)>MAX_BODY or any(v.encode() in body for v in credentials):raise ValueError('BODY_GUARD')
    h=hashlib.sha256(body).hexdigest()
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c)
        claimed=c.execute(f'SELECT claimed_at,clock_timestamp() FROM {REPEAT_CLAIMS} WHERE day=%s AND attempt=%s',(now.date(),attempt)).fetchone()
        if not claimed or not claimed[0]<=now<=claimed[1] or (claimed[1]-now).total_seconds()>180:raise ValueError('CLAIM_CLOCK')
        if c.execute(f'INSERT INTO {REPEAT_REPORTS}(day,attempt,observed_at,digest,body) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING day',(now.date(),attempt,now,h,body)).fetchone() is None:raise ValueError('DUPLICATE')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c);q=c.execute(f'SELECT digest,body,stored_at FROM {REPEAT_REPORTS} WHERE day=%s AND attempt=%s',(now.date(),attempt)).fetchone()
        if not q or q[0]!=h or bytes(q[1])!=body or q[2]<now:raise ValueError('READBACK')
    return h

def request(session,token,kind):
    if kind=='profile':path,api,body=INVESTOR_PATH,'ka10025',PROFILE.copy()
    elif kind=='depth':path,api,body=PROGRAM_PATH,'ka10004',{'stk_cd':'005930'}
    else:raise ValueError('KIND')
    raw,_=post(session,path,body,{'authorization':'Bearer '+token,'api-id':api,'cont-yn':'N','next-key':''})
    if token.encode() in raw:raise ValueError('CREDENTIAL_ECHO')
    obj=decode(raw);now=datetime.now(KST)
    if kind=='profile':
        # Empty result is a valid screen outcome, not a full stock profile.
        if obj.get('prps_cnctr')==[]:
            q=dict(META,state='SCREEN_EMPTY',api_id=api,symbol=SYMBOL,rows=[],coverage_verified=False,complete_histogram=False)
        else:q=profile_snapshot(obj,symbol=SYMBOL,observed_at=now,cycle_days=50,requested_market='KOSPI')
    else:q=depth_snapshot(obj,symbol=SYMBOL,observed_at=now,session_day=now.date())
    return dict(q,observed_at=now.isoformat(),response_sha256=hashlib.sha256(raw).hexdigest(),response_bytes=len(raw))

def chart_observation(events,invalid):
    """Separate chart readiness from trade-side accounting; never imply a
    complete feed or browser latency from this short observation window."""
    report=dict(META,state='CHART_SNAPSHOT_INSUFFICIENT',valid_snapshots=len(events),
        invalid_snapshots=invalid,complete_stream_verified=False,ui_latency_verified=False)
    if events:
        from statistics import median
        ages=[(datetime.fromisoformat(e['observed_at'])-datetime.fromisoformat(e['trade_time'])).total_seconds() for e in events]
        report.update(first_trade_time=events[0]['trade_time'],last_trade_time=events[-1]['trade_time'],
            latest_bar=events[-1]['bar'],median_timestamp_age_seconds=round(median(ages),3),
            max_timestamp_age_seconds=round(max(ages),3))
    if len(events)>=2:report['state']='CHART_SNAPSHOT_SEQUENCE_OBSERVED'
    return report

def minute_observation(events,session):
    """Reuse only accepted individual trade events; a short observation
    cannot establish an entire 5/15-minute candle or provider completeness."""
    from nova_kiwoom_minute_research import aggregate
    report=dict(META,state='MINUTE_OBSERVATION_INSUFFICIENT',accepted_events=len(events),
        complete_stream_verified=False,complete_candle_verified=False,additional_provider_calls=0)
    if not events:return report
    try:
        views={str(n):aggregate(events,symbol=SYMBOL,session=session,minutes=n) for n in (5,15)}
    except (ValueError,TypeError,KeyError):
        return dict(report,state='MINUTE_OBSERVATION_VALIDATION_FAILED')
    return dict(report,state='MINUTE_WINDOWS_OBSERVED',windows=views)

TRADE_REJECTION_CODES=frozenset(('EVENT','VENUE_OR_PHASE','SESSION_DAY','TIME','REGULAR_TIME','STALE_OR_FUTURE','PRICE','CUMULATIVE_VOLUME','NATIVE_INTEGER','NATIVE_DECIMAL','TRADE_ACCOUNTING','STRENGTH','EVENT_SEQUENCE','EVENT_SCOPE','SIGNED_VOLUME','PARTIAL_TRADE_FIELDS','TRADE_FIELD_CONFLICT','PILOT_SYMBOL','NATIVE_INTEGER_FID_10','NATIVE_INTEGER_FID_13','NATIVE_INTEGER_FID_15','NATIVE_INTEGER_FID_1314','NATIVE_INTEGER_FID_1315','NATIVE_INTEGER_FID_1316','NATIVE_DECIMAL_FID_228'))

def trade_rejection_code(exc):
    # Only fixed local categories; never persist raw exceptions or payloads.
    return str(exc) if isinstance(exc,ValueError) and str(exc) in TRADE_REJECTION_CODES else 'OTHER_VALIDATION_FAILURE'

def websocket_sample(token):
    from websockets.sync.client import connect
    end=clock.monotonic()+20;events=[];invalid=0;frames=0;chart_events=[];chart_invalid=0
    from collections import Counter
    reject_counts=Counter();volume_sources=Counter();optional_statuses=Counter();field_formats={}
    from nova_kiwoom_chart_stream import parse_event,advances
    from market_sessions import krx_session
    with connect(WS,open_timeout=5,close_timeout=2,max_size=65536,max_queue=8) as ws:
        def send(x):ws.send(json.dumps(x,separators=(',',':')))
        def recv():
            nonlocal frames
            while frames<100:
                remaining=end-clock.monotonic()
                if remaining<=0:raise TimeoutError()
                raw=ws.recv(timeout=remaining);frames+=1
                q=decode(raw.encode() if isinstance(raw,str) else raw)
                if q.get('trnm')=='PING':send(q);continue
                return q
            raise TimeoutError()
        send({'trnm':'LOGIN','token':token});q=recv()
        if q.get('trnm')!='LOGIN' or q.get('return_code')!=0:raise ValueError('LOGIN')
        send({'trnm':'REG','grp_no':'1','refresh':'0','data':[{'item':['005930'],'type':['0B']}]})
        q=recv()
        if q.get('trnm')!='REG' or q.get('return_code')!=0:raise ValueError('REG')
        try:
            while len(events)<20 and clock.monotonic()<end:
                q=recv()
                if q.get('trnm')!='REAL' or not isinstance(q.get('data'),list):continue
                for event in q['data']:
                    now=datetime.now(KST)
                    for fid,kind in trade_field_formats(event).items():
                        field_formats.setdefault(fid,Counter())[kind]+=1
                    # Inspect the same incoming public 0B message, independently
                    # of trade-side fields, without a second network request.
                    if len(chart_events)<20:
                        try:
                            v=parse_event(event,SYMBOL,now,krx_session(now))
                            if not advances(chart_events[-1] if chart_events else None,v):raise ValueError('CHART_SEQUENCE')
                            chart_events.append(v)
                        except (ValueError,TypeError,KeyError):chart_invalid+=1
                    try:
                        v=trade_event(event,symbol=SYMBOL,observed_at=now,session_day=now.date())
                        if events:summarize_events([events[-1],v])
                        events.append(v);volume_sources[v['volume_source']]+=1
                        optional_statuses[v['optional_trade_fields_status']]+=1
                        if len(events)>=20:break
                    except (ValueError,TypeError,KeyError) as exc:
                        invalid+=1;reject_counts[trade_rejection_code(exc)]+=1
        except TimeoutError:pass
        finally:
            try:send({'trnm':'REMOVE','grp_no':'1','refresh':'1','data':[{'item':['005930'],'type':['0B']}]})
            except Exception:pass
    chart=chart_observation(chart_events,chart_invalid)
    # Reconstruct the verified session from the last accepted observation,
    # not from a later wall clock that might already be outside the session.
    session=krx_session(datetime.fromisoformat(events[-1]['observed_at'])) if events else {}
    minute=minute_observation(events,session)
    diagnostics=dict(trade_rejection_counts=dict(reject_counts),trade_volume_sources=dict(volume_sources),optional_trade_field_statuses=dict(optional_statuses),trade_field_format_counts={k:dict(v) for k,v in field_formats.items()})
    if events:
        diagnostics['strength_observation']=dict(first_native_pct=events[0]['strength_native_pct'],last_native_pct=events[-1]['strength_native_pct'],observations=len(events),unit_verified=False)
    if len(events)<2:return dict(META,**diagnostics,state='CONNECTED_INSUFFICIENT_VALID_EVENTS',events=len(events),invalid_events=invalid,stream_connected=True,chart_observation=chart,minute_observation=minute)
    return dict(summarize_events(events),**diagnostics,stream_connected=True,invalid_events=invalid,first_observed_at=events[0]['observed_at'],last_observed_at=events[-1]['observed_at'],chart_observation=chart,minute_observation=minute)

def run(session,observed,env,now,claim_once=claim,save_once=save,repeat_claim=claim_repeat,repeat_save=save_repeat):
    now=local(now);phase=env.get('NOVA_KIWOOM_REMAINING_PHASE')
    q=dict(META,state='DISABLED',token_calls=0,rest_calls=0,websocket_connections=0,stored=False)
    if env.get('NOVA_KIWOOM_REMAINING_DATE')!=now.date().isoformat() or not eligible(phase,now):return q
    raw_attempt=env.get('NOVA_KIWOOM_REMAINING_ATTEMPT','1')
    if raw_attempt not in tuple(str(n) for n in range(1,MAX_INTRADAY_ATTEMPTS+1)) or (phase!='intraday' and raw_attempt!='1'):return dict(q,state='ATTEMPT_INVALID')
    attempt=int(raw_attempt)
    q.update(attempt=attempt,max_attempts=MAX_INTRADAY_ATTEMPTS if phase=='intraday' else 1)
    if observed.get('status')!='OBSERVED' or observed.get('ipv4')!=env.get('NOVA_KIWOOM_REGISTERED_IP') or not observed.get('in_reported_ranges'):return dict(q,state='REGISTERED_IP_MISMATCH')
    key=env.get('KIWOOM_APP_KEY','').strip();secret=env.get('KIWOOM_APP_SECRET','').strip();dsn=env.get('DATABASE_URL','').strip()
    if not all((key,secret,dsn)):return dict(q,state='CONFIG_MISSING')
    try:
        if attempt==1:
            if not claim_once(dsn,phase,now):return dict(q,state='ALREADY_CLAIMED')
        elif not repeat_claim(dsn,phase,now,attempt):return dict(q,state='REPEAT_NOT_ADMITTED')
    except Exception:return dict(q,state='CLAIM_UNAVAILABLE')
    q['token_calls']=1
    try:token=issue_token(session,key,secret)
    except Exception as exc:return dict(q,state='AUTH_RATE_LIMITED' if isinstance(exc,ValueError) and str(exc)=='HTTP_RATE_LIMITED' else 'AUTH_FAILED')
    reports={}
    def safe(k,fn):
        try:
            reports[k]=fn()
            return True
        except Exception as exc:
            reports[k]=dict(META,state='HTTP_RATE_LIMITED' if isinstance(exc,ValueError) and str(exc)=='HTTP_RATE_LIMITED' else 'QUERY_OR_VALIDATION_FAILED')
            return False
    if phase=='daily':
        def investor():
            bundle=capture(session,token,kind='investor',symbol=SYMBOL,clock=lambda:datetime.now(KST))
            return dict(verify(bundle,cutoff=datetime.now(KST)),response_sha256=bundle['response_sha256'],response_bytes=bundle['response_bytes'])
        q['rest_calls']=1
        if safe('investor',investor):
            clock.sleep(3)
            q['rest_calls']=2;safe('profile',lambda:request(session,token,'profile'))
        else:
            reports['profile']=dict(META,state='SKIPPED_PRIOR_QUERY_FAILED')
    else:
        q['rest_calls']=1
        if safe('depth',lambda:request(session,token,'depth')):
            q['websocket_connections']=1;safe('trades',lambda:websocket_sample(token))
        else:
            reports['trades']=dict(META,state='SKIPPED_PRIOR_QUERY_FAILED')
    q['results']={k:v['state'] for k,v in reports.items()}
    q['provider_sequence_stopped']=any(v=='SKIPPED_PRIOR_QUERY_FAILED' for v in q['results'].values())
    try:
        observed_at=datetime.now(KST)
        if attempt==1:h=save_once(dsn,phase,observed_at,reports,(key,secret,token))
        else:h=repeat_save(dsn,phase,observed_at,reports,(key,secret,token),attempt)
        return dict(q,state='RESEARCH_REPORT_READBACK',stored=True,digest=h)
    except Exception:return dict(q,state='STORE_UNCONFIRMED')
