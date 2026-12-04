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
    return valid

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
    print('PPS_DISPLAY_SEARCH_SYNTHETIC_OK')
if __name__=='__main__':self_test()
