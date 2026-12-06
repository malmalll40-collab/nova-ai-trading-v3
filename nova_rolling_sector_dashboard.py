"""Manual read-only rolling index research over the existing official archive.
No new provider calls, DB writes, index constituent inference or strategy changes.
"""
from datetime import date, timedelta, datetime
from statistics import median
from decimal import Decimal
from krx_publication import local, latest_published
from krx_calendar_verified import get_krx_session_dates
from nova_sector_krx_archive_audit import audit, SERVICES, safe_reason

VERSION='NOVA-ROLLING-INDEX-RESEARCH-V1'
BASE=date(2026,11,26)
MAX_DAYS=21

def expected(now):
    now=local(now)
    if now.date()<BASE:return []
    sessions=get_krx_session_dates(now.date()-timedelta(days=100),now.date())
    latest=latest_published(now,sessions)
    return [d.strftime('%Y%m%d') for d in sessions if latest and BASE<=d<=latest][-MAX_DAYS:]

def summary(days,daily,rejected,now):
    if days!=sorted(set(days)) or len(days)>MAX_DAYS or not set(daily)<=set(days) or not set(rejected)<=set(days) or set(daily)&set(rejected):
        raise ValueError('SCOPE')
    # Only the contiguous suffix ending at the most recent eligible session.
    # Never bridge a missing/rejected day or silently use stale data.
    tail=[]
    for d in reversed(days):
        if d not in daily:break
        tail.insert(0,d)
    markets={}
    for m in SERVICES:
        horizons={}
        for n in (1,5,20):
            if len(tail)<n+1:
                horizons[str(n)]={'state':'INSUFFICIENT_CONTIGUOUS_HISTORY','required_sessions':n+1}
                continue
            window=tail[-n-1:]
            frames=[daily[d][m]['valid'] for d in window]
            keys=set.intersection(*(set(f) for f in frames))
            keys-=set().union(*(set(daily[d][m]['quarantine']) for d in window))
            broad_names={'코스피','KOSPI'} if m=='KOSPI' else {'코스닥','KOSDAQ'}
            broad=[k for k in keys if k[1] in broad_names]
            if len(broad)!=1:raise ValueError('BENCHMARK')
            b=broad[0]
            def ret(k):return (frames[-1][k]/frames[0][k]-1)*100
            benchmark=ret(b);values=[ret(k)-benchmark for k in sorted(keys-{b})]
            horizons[str(n)]={'state':'READY','indices':len(values),'outperforming':sum(v>0 for v in values),
                              'underperforming':sum(v<0 for v in values),'equal':sum(v==0 for v in values),
                              'median_excess_pp':round(float(median(values)),6) if values else None,
                              'benchmark_return_pct':round(float(benchmark),6)}
        markets[m]=horizons
    return {'version':VERSION,'queried_at':local(now).isoformat(),'latest_eligible_day':days[-1] if days else None,
            'latest_verified_day':max(daily,default=None),'expected_sessions':len(days),'verified_sessions':len(daily),
            'contiguous_latest_sessions':len(tail),'missing_days':[d for d in days if d not in daily],
            'rejected_days':rejected,'markets':markets,
            'scope':'NONBENCHMARK_KRX_INDICES_NOT_VERIFIED_SECTORS',
            'membership_verified':False,'program_data_verified':False,'program_status':'NOT_COLLECTED',
            'provider_calls':0,'storage_written':False,'research_only':True,'live_promotion_authorized':False,'orders_enabled':False}

def read_dashboard(dsn,now):
    import psycopg
    days=expected(now);daily={};rejected={}
    with psycopg.connect(dsn,connect_timeout=5) as db,db.cursor() as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        cur.execute("SET LOCAL statement_timeout='8s'")
        cur.execute('SELECT day,body,digest,stock_rows,summary FROM nova_krx_daily_v1.daily WHERE day=ANY(%s) ORDER BY day',(days,))
        for row in cur:
            try:daily[row[0]]=audit(row,allowed_days=days)
            except (ValueError,KeyError,TypeError,OSError,EOFError) as exc:rejected[row[0]]=safe_reason(exc)
    return summary(days,daily,rejected,now)
