"""Offline, read-only exploratory projection of stored 0B/depth observations.

Frozen descriptive labels, not a buy rule or calibrated probability. No
provider calls, DB writes, order execution or production scoring.
"""
from datetime import datetime
from decimal import Decimal
import hashlib,json
from krx_publication import local

VERSION='NOVA-KIWOOM-MICROSTRUCTURE-FEATURES-V1'
SYMBOL='005930.KS'
MAX_BODY=200000
MIN_EVENTS=20
MAX_SEPARATION_SECONDS=30

def number(value):
    if type(value) not in (str,int):raise ValueError('NUMBER')
    try:d=Decimal(value)
    except Exception:raise ValueError('NUMBER') from None
    if not d.is_finite():raise ValueError('NUMBER')
    return d

def quantity(value):
    if type(value) is not int or value<0:raise ValueError('QUANTITY')
    return value

def quant(d):
    return str(d.quantize(Decimal('.0001')))

def base():
    return dict(version=VERSION,symbol=SYMBOL,research_only=True,signal_authorized=False,
        orders_enabled=False,provider_calls=0,db_write=False,unit_verified=False,
        complete_stream_verified=False,performance_established=False,
        independent_outcomes=0,thresholds_validated=False)

def project(*,day,attempt,claimed,observed,stored,digest,body,now):
    if type(attempt) is not int or not 1<=attempt<=5:raise ValueError('ATTEMPT')
    if not all(isinstance(x,datetime) and x.tzinfo is not None for x in (claimed,observed,stored,now)):raise ValueError('CLOCK')
    if not claimed<=observed<=stored<=now or local(observed).date()!=day or local(claimed).date()!=day:raise ValueError('CLOCK')
    body=bytes(body)
    if not 0<len(body)<=MAX_BODY or hashlib.sha256(body).hexdigest()!=digest:raise ValueError('DIGEST')
    q=json.loads(body)
    d,t=q.get('depth',{}),q.get('trades',{})
    r=dict(base(),day=day.isoformat(),attempt=attempt,stored_at=local(stored).isoformat(),integrity_verified=True)
    if d.get('state')!='DEPTH_SNAPSHOT_RESEARCH_ONLY' or t.get('state')!='OBSERVED_EVENT_WINDOW_RESEARCH_ONLY':
        return dict(r,state='INSUFFICIENT_EVIDENCE')
    if d.get('symbol')!=SYMBOL or t.get('symbol')!=SYMBOL or t.get('session_day')!=day.isoformat():raise ValueError('SCOPE')
    if any(v.get('provider')!='KIWOOM' or v.get('research_only') is not True or v.get('orders_enabled') is not False or v.get('signal_authorized') is not False for v in (d,t)):raise ValueError('RESEARCH_SCOPE')
    if t.get('stream_connected') is not True or quantity(t.get('events'))<MIN_EVENTS or quantity(t.get('gap_transitions'))!=0 or quantity(t.get('invalid_events'))!=0:
        return dict(r,state='INSUFFICIENT_EVIDENCE')
    times=[datetime.fromisoformat(x) for x in (d['observed_at'],t['first_observed_at'],t['last_observed_at'])]
    if any(x.tzinfo is None for x in times):raise ValueError('CLOCK')
    if not claimed<=times[0]<=times[1]<=times[2]<=observed or (times[2]-times[0]).total_seconds()>MAX_SEPARATION_SECONDS:raise ValueError('WINDOW')
    b,a=quantity(d['bid_total10_native']),quantity(d['ask_total10_native'])
    buy,sell=quantity(t['observed_buy_native']),quantity(t['observed_sell_native'])
    if b+a<=0 or buy+sell<=0 or type(t.get('observed_net_native')) is not int or t['observed_net_native']!=buy-sell:raise ValueError('ACCOUNTING')
    strength=t['strength_observation']
    if quantity(strength['observations'])!=t['events']:raise ValueError('STRENGTH_COUNT')
    first,last=number(strength['first_native_pct']),number(strength['last_native_pct'])
    if min(first,last)<=0:raise ValueError('STRENGTH')
    book=Decimal(b-a)/(b+a);flow=Decimal(buy-sell)/(buy+sell)
    if abs(book-number(d['depth_imbalance']))>Decimal('.0001') or abs(Decimal(buy)/(buy+sell)-number(t['observed_buy_fraction']))>Decimal('.0001'):raise ValueError('ACCOUNTING')
    # These are descriptive sign-alignment categories, not thresholds
    # optimized on this observation and not future return predictions.
    if book>0 and flow>0 and last>100:label='ALIGNED_POSITIVE'
    elif book<0 and flow<0 and last<100:label='ALIGNED_NEGATIVE'
    else:label='MIXED'
    return dict(r,state='FEATURE_OBSERVED_RESEARCH_ONLY',alignment=label,
        depth_imbalance=quant(book),trade_imbalance=quant(flow),strength_native_pct=str(last),
        strength_change_native_points=quant(last-first),observed_events=t['events'],
        window_seconds=(times[2]-times[1]).total_seconds(),
        cross_feature_lag_seconds=(times[1]-times[0]).total_seconds(),
        book_is_resting_not_executed=True,forward_return_available=False)

def read(dsn,now,day):
    import psycopg
    from nova_kiwoom_remaining_pilot import CLAIMS,REPORTS,REPEAT_CLAIMS,REPEAT_REPORTS
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        c.execute("SET LOCAL statement_timeout='5s'")
        if c.execute('SELECT current_database()').fetchone()!=('neondb',):raise ValueError('DB_SCOPE')
        records=[]
        if all(c.execute('SELECT to_regclass(%s)',(name,)).fetchone()!=(None,) for name in (CLAIMS,REPORTS)):
            records.extend(c.execute(f"""SELECT 1,c.claimed_at,r.observed_at,r.stored_at,r.digest,r.body FROM {CLAIMS} c JOIN {REPORTS} r USING(day,phase) WHERE c.day=%s AND c.phase='intraday' AND octet_length(r.body)<=%s""",(day,MAX_BODY)).fetchall())
        if all(c.execute('SELECT to_regclass(%s)',(name,)).fetchone()!=(None,) for name in (REPEAT_CLAIMS,REPEAT_REPORTS)):
            records.extend(c.execute(f"""SELECT c.attempt,c.claimed_at,r.observed_at,r.stored_at,r.digest,r.body FROM {REPEAT_CLAIMS} c JOIN {REPEAT_REPORTS} r USING(day,attempt) WHERE c.day=%s AND octet_length(r.body)<=%s ORDER BY c.attempt LIMIT 5""",(day,MAX_BODY)).fetchall())
        if len(records)>5 or len({r[0] for r in records})!=len(records):raise ValueError('ATTEMPT_SCOPE')
        rows=[project(day=day,attempt=a,claimed=c,observed=o,stored=s,digest=h,body=b,now=now) for a,c,o,s,h,b in records]
        return dict(base(),state='DESCRIPTIVE_ONLY',rows=rows,observations=len(rows),
            valid_observations=sum(r['state']=='FEATURE_OBSERVED_RESEARCH_ONLY' for r in rows),
            independent_sample_sufficient=False)

if __name__=='__main__':
    import os
    from krx_publication import KST
    now=datetime.now(KST)
    try:print(json.dumps(read(os.environ['DATABASE_URL'],now,now.date()),allow_nan=False))
    except Exception:
        print(json.dumps(dict(base(),state='READBACK_BLOCKED')))
        raise SystemExit(1) from None
