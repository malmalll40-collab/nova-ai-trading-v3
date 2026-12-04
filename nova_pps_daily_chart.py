"""Bounded private PPS history for a single daily chart, not a live signal."""
import re
from datetime import date,timedelta
from research_krx_archive import tx
from nova_pps_display import load_days

MAX_CALENDAR_DAYS=370
FIRST=date(2024,7,1)
LAST=date(2026,12,29)

def args(symbol,start,end):
    if not isinstance(symbol,str) or not re.fullmatch(r'[0-9A-Z]{6}\.K[SQ]',symbol):raise ValueError('symbol')
    a,b=date.fromisoformat(start),date.fromisoformat(end)
    if a.isoformat()!=start or b.isoformat()!=end or b<a or (b-a).days>=MAX_CALENDAR_DAYS:raise ValueError('range')
    return symbol,a,b

def project(symbol,a,b,projections):
    rows=[];covered=[];last=''
    for d in projections:
        day=d['day']
        if day<=last or not a<=date.fromisoformat(day)<=b:raise ValueError('coverage')
        last=day
        if any(m['unknown'] for m in d.get('counts',{}).values()):continue
        covered.append(day)
        for r in d['rows']:
            if r['symbol']==symbol and r['pps_lanes']:
                rows.append(dict(day=day,lanes=r['pps_lanes'],features=r['features'],score=r['score']))
    return dict(version='NOVA-PPS-DAILY-CHART-V1',status='AVAILABLE' if covered else 'UNAVAILABLE',
                symbol=symbol,start=a.isoformat(),end=b.isoformat(),covered_days=covered,rows=rows,
                source_cutoff=LAST.isoformat(),latest_verified_day=date.fromisoformat(covered[-1]).isoformat() if covered else None,research_only=True,price_verified=False,orders_enabled=False)

def read_history(dsn,symbol,start,end):
    symbol,a,b=args(symbol,start,end)
    lo,hi=max(a,FIRST),min(b,LAST)
    if lo>hi:return project(symbol,a,b,[])
    days=[(lo+timedelta(days=i)).strftime('%Y%m%d') for i in range((hi-lo).days+1)]
    projections=[]
    with tx(dsn) as cur:
        cur.execute("SET LOCAL statement_timeout='5s'")
        for i in range(0,len(days),90):projections.extend(load_days(cur,days[i:i+90]))
    return project(symbol,a,b,projections)

def self_test():
    sym,a,b=args('005930.KS','2026-12-01','2026-12-04')
    d={'day':'20261203','rows':[{'symbol':sym,'pps_lanes':['atr'],'features':{'p120':.5},'score':3},{'symbol':'005930.KQ','pps_lanes':['pro'],'features':{},'score':4}]}
    p=project(sym,a,b,[d])
    assert p['covered_days']==['20261203'] and len(p['rows'])==1 and p['rows'][0]['lanes']==['atr']
    assert p['price_verified'] is False and p['orders_enabled'] is False
    assert project(sym,a,b,[])['status']=='UNAVAILABLE'
    for x in [('005930','2026-12-01','2026-12-04'),(sym,'2026-12-04','2026-12-01'),(sym,'2024-01-01','2026-12-04')]:
        try:args(*x)
        except ValueError:pass
        else:raise AssertionError('invalid range')
    print('PPS_DAILY_CHART_API_SYNTHETIC_OK')
if __name__=='__main__':self_test()
