"""Offline, read-only bridge for the price pilot. No API calls or signal changes."""
from datetime import date, datetime, time
from decimal import Decimal
import hashlib
import json
import re

from nova_hybrid_price_pilot import evaluate
from forward_shadow.daily_archive import verify
from forward_shadow.collector import SERVICES, canonical, convert
from recommendation_freshness import targets, clock
from krx_calendar_verified import get_krx_calendar

LIMIT=60
RAW_LIMIT=240

def regular_rows(rows,day):
    if len(rows)>RAW_LIMIT:raise ValueError('OBSERVATION_LIMIT')
    accepted={};conflicts=set()
    for digest,key,raw in rows:
        if not isinstance(raw,str) or len(raw)>4096 or hashlib.sha256(raw.encode()).hexdigest()!=digest:
            raise ValueError('KIS_DIGEST')
        p=json.loads(raw)
        symbol=p.get('symbol')
        if p.get('day')!=day or p.get('basis')!='KIS_REGULAR_MINUTE' or p.get('fingerprint')!=key or not re.fullmatch('[0-9a-f]{64}',key):
            raise ValueError('KIS_IDENTITY')
        if not isinstance(symbol,str) or not re.fullmatch('[0-9]{6}[.]K[SQ]',symbol):
            continue
        from kis_daily_archive import valid_regular
        if not valid_regular(p.get('ohlcv')):
            raise ValueError('KIS_BAR')
        if symbol in accepted and accepted[symbol]['ohlcv']!=p['ohlcv']:
            conflicts.add(symbol)
        accepted[symbol]=p
    return {k:v for k,v in accepted.items() if k not in conflicts},sorted(conflicts)

def read_observations(cur,day):
    # Select a deterministic, bounded symbol sample, but read ALL records for
    # each selected symbol so a truncated revision cannot hide a conflict.
    cur.execute("""SELECT id,lookup_key,payload FROM public.nova_kis_regular_v542
        WHERE payload::jsonb->>'day'=%s AND payload::jsonb->>'symbol' IN (
          SELECT payload::jsonb->>'symbol' FROM public.nova_kis_regular_v542
          WHERE payload::jsonb->>'day'=%s
          AND payload::jsonb->>'symbol' ~ '^[0-9]{6}[.]K[SQ]
    body,digest,summary,n=record
    counts=summary.get('market_counts',{})
    if summary.get('source')!='KRX_OFFICIAL' or summary.get('complete') is not True or summary.get('day')!=day or set(counts)!={'KOSPI','KOSDAQ'} or sum(counts.values())!=n:
        raise ValueError('KRX_METADATA')
    p=verify(bytes(body),digest,day)
    _,manifest=convert({k:canonical(v) for k,v in p.items()},day,counts)
    if any(manifest[k]!=summary.get(k) for k in ('sha256','response_sha256','market_counts','index_close')):
        raise ValueError('KRX_READBACK')
    found={}
    fields={'Open':'TDD_OPNPRC','High':'TDD_HGPRC','Low':'TDD_LWPRC','Close':'TDD_CLSPRC','shares':'LIST_SHRS','delta':'CMPPREVDD_PRC','Volume':'ACC_TRDVOL'}
    for service,(kind,market) in SERVICES.items():
        if kind!='sto':continue
        for r in p[service]['OutBlock_1']:
            symbol=r['ISU_CD']+('.KS' if market=='KOSPI' else '.KQ')
            if symbol not in wanted:continue
            if symbol in found:raise ValueError('KRX_DUPLICATE')
            out={}
            for k,v in fields.items():
                x=Decimal(str(r[v]).replace(',',''))
                if not x.is_finite() or x!=x.to_integral_value():raise ValueError('KRX_NUMERIC')
                out[k]=int(x)
            found[symbol]=dict(day=date.fromisoformat(day).isoformat(),symbol=symbol,**out)
    return found

def preview(cur,now):
    moment=clock(now)
    t=targets(moment)
    if not t['calendar_verified'] or not t['completed']:raise ValueError('CALENDAR')
    target=date.fromisoformat(t['completed'])
    if target==moment.date() and moment.time()<time(18):raise ValueError('SETTLEMENT')
    cal=get_krx_calendar(target)
    sessions=[target.isoformat()]
    for _ in range(5):
        sessions.insert(0,cal.previous_session(sessions[0]).date().isoformat())
    regular,conflicts=read_observations(cur,sessions[-1])
    histories={s:[] for s in regular}
    missing=[]
    for d in sessions[:-1] if regular else ():
        day=date.fromisoformat(d).strftime('%Y%m%d')
        cur.execute("SELECT body,digest,summary,stock_rows FROM nova_krx_daily_v1.daily WHERE day=%s AND octet_length(body)<=2000000",(day,))
        row=cur.fetchone()
        if not row:missing.append(d);continue
        for symbol,h in history_rows(row,day,regular).items():histories[symbol].append(h)
    results=[evaluate(s,sessions,histories[s],r) for s,r in sorted(regular.items())]
    return dict(version='NOVA-HYBRID-ARCHIVE-PREVIEW-V1',day=sessions[-1],sessions=sessions,
                observed_symbols=len(regular)+len(conflicts),sample_cap=LIMIT,sample_cap_reached=len(regular)+len(conflicts)>=LIMIT,conflicts=conflicts,missing_archive_days=missing,
                rows=results,ready=sum(r['status']=='PRICE_PREVIEW_ONLY' for r in results),
                marketwide=False,selection_authorized=False,orders_enabled=False,db_write=False,provider_calls=0)

def run(dsn,now=None):
    import psycopg
    with psycopg.connect(dsn,connect_timeout=5) as db,db.cursor() as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        cur.execute("SET LOCAL statement_timeout='5s'")
        return preview(cur,now)

if __name__=='__main__':
    import argparse,os
    p=argparse.ArgumentParser()
    p.add_argument('--preview',action='store_true',required=True)
    p.parse_args()
    try:print(json.dumps(run(os.environ['DATABASE_URL']),allow_nan=False))
    except Exception as e:
        print('HYBRID_PREVIEW_BLOCKED',type(e).__name__)
        raise SystemExit(1) from None

          GROUP BY 1 ORDER BY 1 LIMIT %s)
        ORDER BY id LIMIT %s""",(day,day,LIMIT,RAW_LIMIT+1))
    observations,conflicts=regular_rows(cur.fetchall(),day)
    if len(observations)+len(conflicts)>LIMIT:raise ValueError('SYMBOL_LIMIT')
    return observations,conflicts

def history_rows(record,day,wanted):
    body,digest,summary,n=record
    counts=summary.get('market_counts',{})
    if summary.get('source')!='KRX_OFFICIAL' or summary.get('complete') is not True or summary.get('day')!=day or set(counts)!={'KOSPI','KOSDAQ'} or sum(counts.values())!=n:
        raise ValueError('KRX_METADATA')
    p=verify(bytes(body),digest,day)
    _,manifest=convert({k:canonical(v) for k,v in p.items()},day,counts)
    if any(manifest[k]!=summary.get(k) for k in ('sha256','response_sha256','market_counts','index_close')):
        raise ValueError('KRX_READBACK')
    found={}
    fields={'Open':'TDD_OPNPRC','High':'TDD_HGPRC','Low':'TDD_LWPRC','Close':'TDD_CLSPRC','shares':'LIST_SHRS','delta':'CMPPREVDD_PRC','Volume':'ACC_TRDVOL'}
    for service,(kind,market) in SERVICES.items():
        if kind!='sto':continue
        for r in p[service]['OutBlock_1']:
            symbol=r['ISU_CD']+('.KS' if market=='KOSPI' else '.KQ')
            if symbol not in wanted:continue
            if symbol in found:raise ValueError('KRX_DUPLICATE')
            out={}
            for k,v in fields.items():
                x=Decimal(str(r[v]).replace(',',''))
                if not x.is_finite() or x!=x.to_integral_value():raise ValueError('KRX_NUMERIC')
                out[k]=int(x)
            found[symbol]=dict(day=date.fromisoformat(day).isoformat(),symbol=symbol,**out)
    return found

def preview(cur,now):
    moment=clock(now)
    t=targets(moment)
    if not t['calendar_verified'] or not t['completed']:raise ValueError('CALENDAR')
    target=date.fromisoformat(t['completed'])
    if target==moment.date() and moment.time()<time(18):raise ValueError('SETTLEMENT')
    cal=get_krx_calendar(target)
    sessions=[target.isoformat()]
    for _ in range(5):
        sessions.insert(0,cal.previous_session(sessions[0]).date().isoformat())
    cur.execute("SELECT id,lookup_key,payload FROM public.nova_kis_regular_v542 WHERE payload::jsonb->>'day'=%s ORDER BY id LIMIT %s",(sessions[-1],LIMIT+1))
    regular,conflicts=regular_rows(cur.fetchall(),sessions[-1])
    histories={s:[] for s in regular}
    missing=[]
    for d in sessions[:-1] if regular else ():
        day=date.fromisoformat(d).strftime('%Y%m%d')
        cur.execute("SELECT body,digest,summary,stock_rows FROM nova_krx_daily_v1.daily WHERE day=%s AND octet_length(body)<=2000000",(day,))
        row=cur.fetchone()
        if not row:missing.append(d);continue
        for symbol,h in history_rows(row,day,regular).items():histories[symbol].append(h)
    results=[evaluate(s,sessions,histories[s],r) for s,r in sorted(regular.items())]
    return dict(version='NOVA-HYBRID-ARCHIVE-PREVIEW-V1',day=sessions[-1],sessions=sessions,
                observed_symbols=len(regular)+len(conflicts),conflicts=conflicts,missing_archive_days=missing,
                rows=results,ready=sum(r['status']=='PRICE_PREVIEW_ONLY' for r in results),
                marketwide=False,selection_authorized=False,orders_enabled=False,db_write=False,provider_calls=0)

def run(dsn,now=None):
    import psycopg
    with psycopg.connect(dsn,connect_timeout=5) as db,db.cursor() as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        cur.execute("SET LOCAL statement_timeout='5s'")
        return preview(cur,now)

if __name__=='__main__':
    import argparse,os
    p=argparse.ArgumentParser()
    p.add_argument('--preview',action='store_true',required=True)
    p.parse_args()
    try:print(json.dumps(run(os.environ['DATABASE_URL']),allow_nan=False))
    except Exception as e:
        print('HYBRID_PREVIEW_BLOCKED',type(e).__name__)
        raise SystemExit(1) from None
