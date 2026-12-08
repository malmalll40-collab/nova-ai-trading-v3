"""Prepare bounded forward research decisions, not live signals.
No collector or scheduler; caller must provide independently verified archive
inputs. Store is a timestamped observation, not provider provenance proof.
"""
from datetime import date,datetime,timedelta
from hashlib import sha256
import json
import pandas as pd
from krx_publication import local,KST,split_sessions
from krx_calendar_verified import get_krx_calendar,get_krx_session_dates
from engine import Config,WARMUP,feature_frame,decide
from signal_quality import quality_gate
from nova_official_contiguous_segments import segments
from nova_official_panel_breadth import breadth,bucket
from nova_official_swing_input import FIELDS
VERSION='NOVA-BREADTH-FORWARD-V1'
FIRST=date(2026,12,9)
SEED_START='20240403'
POLICY_REF='4871953e8d023bdfb327c66965f4ccbe5e184c60'
PANEL=tuple("""000210.KS 000320.KS 000590.KS 000660.KS 000670.KS 001290.KS 003090.KS 004250.KS 005380.KS 005930.KS 008370.KQ 008870.KS 011200.KS 011320.KQ 012210.KQ 014990.KS 017670.KS 018250.KS 020560.KS 024840.KQ 025620.KS 028300.KQ 033250.KS 034830.KS 036120.KQ 037350.KQ 038870.KQ 039490.KS 040160.KQ 042520.KQ 043650.KQ 044450.KS 049520.KQ 055490.KS 058470.KQ 068290.KS 071090.KS 072130.KS 086520.KQ 088280.KQ 096770.KS 098070.KQ 104540.KQ 105550.KQ 117580.KS 140070.KQ 153890.KQ 196170.KQ 222110.KQ 238200.KQ 247540.KQ 279570.KS 321550.KQ 373220.KS 389260.KQ 419540.KQ 460860.KS 460930.KQ 476080.KQ 950160.KQ""".split())
MAX_SESSIONS=60
MAX_BYTES=65536
TABLE='public.nova_breadth_forward_snapshot_v1'
LOCK=601576230
DB_GUARD=350*1024*1024
HEADROOM=16*1024*1024

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()

def digest(value):return sha256(canonical(value)).hexdigest()

def schedule(now):
    now=local(now)
    days=get_krx_session_dates(FIRST-timedelta(days=10),FIRST+timedelta(days=150))
    forward=[d for d in days if d>=FIRST][:MAX_SESSIONS]
    if len(forward)!=MAX_SESSIONS:raise ValueError('CALENDAR')
    target=next((d for d in forward if d==now.date()),None)
    if target is None:raise ValueError('OUTSIDE_ENTRY_WINDOW')
    prev=days[days.index(target)-1]
    if prev not in split_sessions(now,days)[0]:raise ValueError('NOT_PUBLISHED')
    opened=local(get_krx_calendar(target).session_open(target.isoformat()).to_pydatetime())
    if now>=opened:raise ValueError('ENTRY_ALREADY_OPEN')
    return prev.strftime('%Y%m%d'),opened

def prepare(history,days,*,now):
    now=local(now);asof,opened=schedule(now)
    if not days or days[0]!=SEED_START or days[-1]!=asof or days!=sorted(set(days)) or len(days)>720 or set(history)!=set(PANEL):
        raise ValueError('INPUT_SCOPE')
    # Check exact reviewed calendar, including the two existing exceptional closures.
    from nova_official_swing_input import REVIEWED_CLOSURES
    expected=[d.strftime('%Y%m%d') for d in get_krx_session_dates(date.fromisoformat(SEED_START),date.fromisoformat(asof)) if d.strftime('%Y%m%d') not in REVIEWED_CLOSURES]
    if list(days)!=expected:raise ValueError('INPUT_CALENDAR')
    if any(set(rows)-set(days) for rows in history.values()):raise ValueError('FUTURE_OR_UNKNOWN_DAY')
    input_sha=digest({s:[history[s].get(d) for d in days] for s in PANEL})
    peers=breadth(history,days,PANEL);cfg=Config.for_mode('스윙');out=[]
    for s in PANEL:
        row=dict(symbol=s,state='UNAVAILABLE',baseline=False,exclude_weak=False,mixed_only=False,breadth='UNAVAILABLE')
        gs=segments(history[s],days)
        if gs and gs[-1][-1]==asof and len(gs[-1])>=WARMUP:
            g=gs[-1]
            f=feature_frame(pd.DataFrame([history[s][d][:5] for d in g],columns=FIELDS,index=pd.to_datetime(g,format='%Y%m%d')),'스윙')
            if len(f)!=len(g):raise ValueError('FRAME')
            n,r=peers[s[-3:]][asof]
            state=bucket(n-1,r-int(history[s][asof][3]>history[s][g[-21]][3]))
            raw=decide(f,cfg);buy=quality_gate(f,cfg,raw_signal=raw.signal)['strict_signal']=='BUY'
            row.update(state='EVALUATED',breadth=state,baseline=buy,
                       exclude_weak=buy and state in ('MIXED_BREADTH','HIGH_BREADTH'),
                       mixed_only=buy and state=='MIXED_BREADTH')
        out.append(row)
    return dict(version=VERSION,policy_ref=POLICY_REF,panel_sha256=digest(PANEL),input_sha256=input_sha,
                first_day=days[0],asof=asof,entry_day=opened.date().isoformat(),entry_open=opened.isoformat(),
                prepared_at=now.isoformat(),rows=out,research_only=True,source_verified=False,
                independent_provenance_verified=False,signal_authorized=False,orders_enabled=False)

def persist(dsn,history,days,*,now):
    """Explicit opt-in caller only. Never backdate a DB observation.
    Does not establish source provenance; a verified archive loader is required
    before any stored decision can qualify as a prospective research observation.
    """
    import psycopg
    snapshot=prepare(history,days,now=now);body=canonical(snapshot);h=sha256(body).hexdigest()
    prepared=local(datetime.fromisoformat(snapshot['prepared_at']))
    opened=local(datetime.fromisoformat(snapshot['entry_open']))
    if len(body)>MAX_BYTES:raise ValueError('BODY_LIMIT')
    def guard(c):
        c.execute("SET LOCAL statement_timeout='5s'")
        c.execute("SET LOCAL lock_timeout='3s'")
        if c.execute('SELECT current_database()').fetchone()!=('nova_research',):raise ValueError('DB_SCOPE')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c)
        if c.execute('SELECT pg_try_advisory_xact_lock(%s)',(LOCK,)).fetchone()!=(True,):raise ValueError('STORE_BUSY')
        clock=c.execute('SELECT clock_timestamp()').fetchone()[0]
        if not prepared<=clock<opened or (clock-prepared).total_seconds()>120:raise ValueError('CLOCK_OR_LATE')
        if c.execute('SELECT pg_database_size(current_database())').fetchone()[0]+len(body)+HEADROOM>DB_GUARD:raise ValueError('STORAGE_GUARD')
        c.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
            entry_day date PRIMARY KEY, digest text NOT NULL CHECK(length(digest)=64),
            body bytea NOT NULL CHECK(octet_length(body)<=65536),
            stored_at timestamptz NOT NULL DEFAULT clock_timestamp())""")
        if c.execute(f'SELECT count(*) FROM {TABLE}').fetchone()[0]>=MAX_SESSIONS:raise ValueError('PILOT_CAP')
        stored=c.execute(f'INSERT INTO {TABLE}(entry_day,digest,body) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING RETURNING stored_at',(opened.date(),h,body)).fetchone()
        if not stored:raise ValueError('IMMUTABLE_DAY_EXISTS')
        if not prepared<=stored[0]<opened:raise ValueError('LATE_INSERT')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c)
        got=c.execute(f'SELECT digest,body,stored_at FROM {TABLE} WHERE entry_day=%s',(opened.date(),)).fetchone()
        if not got or got[0]!=h or bytes(got[1])!=body or not prepared<=got[2]<opened:raise ValueError('READBACK_MISMATCH')
    return dict(state='SNAPSHOT_READBACK_OK',entry_day=snapshot['entry_day'],digest=h,
                source_verified=False,prospective_qualified=False,signal_authorized=False,orders_enabled=False)
