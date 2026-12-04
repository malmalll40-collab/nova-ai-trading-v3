"""Read-only reviewed PPS date projections. Missing data is never a negative signal."""
import json
from datetime import date
from research_energy_pro.pps_publish import TABLE,PIN,checked_day,sha

def checked_record(day,body,h,pin):
    if pin!=PIN or not isinstance(body,str) or not 2<=len(body.encode())<=262144 or sha(body)!=h:raise ValueError('PPS digest')
    d=checked_day(json.loads(body))
    if d['day']!=day:raise ValueError('PPS day identity')
    return d

def load_days(cur,days):
    if len(days)>90 or days!=sorted(set(days)):raise ValueError('PPS window')
    if not days:return []
    try:
        with cur.connection.transaction():
            cur.execute(f'SELECT day,body,sha256,source_sha256 FROM {TABLE} WHERE day=ANY(%s::date[]) ORDER BY day',([date.fromisoformat(d) for d in days],))
            rows=cur.fetchall()
    except Exception:return []
    valid=[]
    for day,b,h,pin in rows:
        try:
            d=checked_record(day.strftime('%Y%m%d'),b,h,pin)
            if d['day'] in days:valid.append(d)
        except Exception:continue
    # Independently anchored prospective rows are kept separate from the frozen replay.
    fresh=[d for d in days if '20261207'<=d<='20261229']
    if fresh:
        from research_energy_pro.pps_forward_publish import TABLE as FORWARD_TABLE,checked_record as checked_forward
        try:
            with cur.connection.transaction():
                cur.execute(f'SELECT day,body,sha256,receipt_sha256,artifact_created_at FROM {FORWARD_TABLE} WHERE day=ANY(%s::date[]) ORDER BY day',([date.fromisoformat(d) for d in fresh],))
                forward=cur.fetchall()
            for day,b,h,pin,stamp in forward:
                try:
                    d=checked_forward(day.strftime('%Y%m%d'),b,h,pin,stamp)
                    if d['day'] in fresh:valid.append(d)
                except Exception:continue
        except Exception:pass
    return sorted(valid,key=lambda d:d['day'])

def search_events(days,mapping):
    coverage=set();events={}
    for d in days:
        day=d['day']
        for k,lane in mapping.items():
            if d['counts'][lane]['unknown']==0:coverage.add((day,k))
        for r in d['rows']:
            for k,lane in mapping.items():
                if (day,k) in coverage and lane in r['pps_lanes']:
                    events.setdefault((day,r['symbol']),set()).add(k)
    return coverage,events

def window_signals(cur,symbol,dates):
    """Optional date-only annotations for the exact returned archived daily bars."""
    import re
    if not re.fullmatch(r'[0-9A-Z]{6}\.K[SQ]',symbol) or len(dates)>241 or dates!=sorted(set(dates)):raise ValueError('chart scope')
    days=[date.fromisoformat(d).strftime('%Y%m%d') for d in dates]
    projections=[]
    for i in range(0,len(days),60):projections.extend(load_days(cur,days[i:i+60]))
    covered=[d['day'] for d in projections if all(m['unknown']==0 for m in d['counts'].values())]
    rows=[]
    for d in projections:
        if d['day'] not in covered:continue
        for r in d['rows']:
            if r['symbol']==symbol and r['pps_lanes']:
                rows.append(dict(day=d['day'],lanes=r['pps_lanes'],features=r['features'],score=r['score']))
    return dict(status='READY' if len(covered)==len(days) and days else 'PARTIAL' if covered else 'UNAVAILABLE',
                symbol=symbol,covered_days=covered,rows=rows,research_only=True,price_verified=False,orders_enabled=False)

def self_test():
    from nova_signal_search import PPS_LANES,combine,arguments
    from research_energy_pro.pps_publish import LANES
    from research_energy_pro.selector import canonical
    day='20261203'
    counts={k:dict(base=1,ready=1,qualified=int(k!='core_eligible_scope'),unknown=0) for k in LANES}
    f=dict(p20=.8,p120=.55,atr_pct=.03,vr=1.2,dist_atr=.5,peer_rs=.8)
    d=dict(day=day,eligible_count=1,scope_count=1,counts=counts,rows=[dict(code='000001',symbol='000001.KS',lanes=list(LANES),pps_lanes=list(LANES[:3]),status='READY',features=f,score=4)])
    b=canonical(d);p=checked_record(day,b,sha(b),PIN)
    c,e=search_events([p],PPS_LANES)
    assert len(c)==4 and e[(day,'000001.KS')]=={'pps_atr','pps_energy','pps_pro'}
    assert combine([day],('pps_atr','pps_pro'),'all','all',c,e)['rows'][0]['symbol']=='000001.KS'
    assert combine([day],('pps_core',),'any','all',c,e)['status']=='READY'
    assert combine([day],('pps_atr',),'any','all',set(),{})['status']=='INCOMPLETE'
    assert arguments('pps_atr,pro','any','all','2026-12-03',30)[0]==('pro','pps_atr')
    for bad in [(day,b,'0'*64,PIN),(day,b,sha(b),'0'*64),('20261202',b,sha(b),PIN)]:
        try:checked_record(*bad)
        except ValueError:pass
        else:raise AssertionError('invalid record')
    from unittest.mock import patch
    with patch(__name__+'.load_days',return_value=[p]):
        w=window_signals(None,'000001.KS',['2026-12-02','2026-12-03'])
        assert w['status']=='PARTIAL' and w['covered_days']==[day] and w['rows'][0]['lanes']==list(LANES[:3])
        assert w['price_verified'] is False and w['orders_enabled'] is False
        w=window_signals(None,'000001.KQ',['2026-12-03'])
        assert w['status']=='READY' and not w['rows']
    with patch(__name__+'.load_days',return_value=[]):
        assert window_signals(None,'000001.KS',['2026-12-03'])['status']=='UNAVAILABLE'
    print('PPS_DISPLAY_SEARCH_AND_CHART_SYNTHETIC_OK')
if __name__=='__main__':self_test()
