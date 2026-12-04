"""Bounded PPS date/code display projection from the frozen historical replay.
No outcomes, orders, live ranking, database writes, or independent receipt claims.
"""
import math
from datetime import date
from research_energy_pro.pps import PROTOCOL,PARAMS,flags,digest
from research_energy_pro.selector import select

VERSION='NOVA-PPS-DISPLAY-V1'
LANES=('atr','energy','pro','core_eligible_scope')
KEYS=('p20','p120','atr_pct','vr','dist_atr','peer_rs')
START='20240701'
SKIP={'20261130'} # feature-only date, not a selection date

def project(base,panel,days,source_sha):
    if len(source_sha)!=64 or any(c not in '0123456789abcdef' for c in source_sha):raise ValueError('source hash')
    lookup=panel.set_index(['day','code'])
    if not lookup.index.is_unique:raise ValueError('duplicate PPS feature')
    groups={d:f for d,f in base.groupby('day',sort=True)}
    records=[]
    for d in days:
        if d<START or d in SKIP or d not in groups:continue
        rows=groups[d].to_dict('records')
        if not rows:continue
        for r in rows:
            if not math.isfinite(r['range_ratio']):r['range_ratio']=None
        s=select(d,rows);sets={k:set(s[k]) for k in LANES[:3]}
        counts={k:dict(base=0,ready=0,qualified=0,unknown=0) for k in LANES}
        hits=[]
        for r in rows:
            c=r['code']
            lanes=[k for k in LANES[:3] if c in sets[k]]
            if r['core']:lanes.append('core_eligible_scope')
            if not lanes:continue
            f=lookup.loc[(d,c)].to_dict() if (d,c) in lookup.index else None
            q=flags(f)
            passed=[]
            for k in lanes:
                m=counts[k];m['base']+=1
                if q['status']=='UNAVAILABLE':m['unknown']+=1;continue
                m['ready']+=1
                if q['core_pps' if k=='core_eligible_scope' else 'selected_pps']:
                    m['qualified']+=1;passed.append(k)
            # Keep all selected candidates for ordinary-vs-PPS comparison.
            # For core-only scope emit qualified or unknown, not all nonhits.
            if not any(k in lanes for k in LANES[:3]) and not passed and q['status']=='READY':continue
            if f is None or f['market'] not in ('KOSPI','KOSDAQ'):
                symbol=None
            else:
                symbol=c+('.KS' if f['market']=='KOSPI' else '.KQ')
            hits.append(dict(code=c,symbol=symbol,lanes=lanes,pps_lanes=passed,
                             status=q['status'],features=None if q['status']!='READY' else {k:float(f[k]) for k in KEYS},
                             score=q['score']))
        records.append(dict(day=d,eligible_count=s['eligible_count'],scope_count=s['scope_count'],
                            counts=counts,rows=sorted(hits,key=lambda r:r['code'])))
    payload=dict(version=VERSION,protocol=PROTOCOL,parameters=PARAMS,source_sha256=source_sha,
                 source_cutoff=days[-1],first_day=START,feature_only_days=sorted(SKIP),
                 research_only=True,historical_only=True,price_verified=False,calendar_verified=False,
                 inventory_verified=False,prospective_receipt=False,orders_enabled=False,
                 decision_changed=False,ai_lane_status='NOT_AVAILABLE',days=records)
    return dict(payload=payload,sha256=digest(payload))

def self_test():
    import pandas as pd
    day='20261203'
    r=dict(day=day,code='000001',core=True,turnover_log=100.,atr_pct=.03,compression=.8,ret5=.02,range_ratio=.5,cmf_value=.2,ret20=.2)
    base=pd.DataFrame([r,dict(r,code='000002'),dict(r,code='000003',core=False)])
    f=dict(day=day,code='000001',market='KOSPI',p20=.8,p120=.55,atr_pct=.03,vr=1.2,dist_atr=.5,peer_rs=.8)
    panel=pd.DataFrame([f,dict(f,code='000002',p120=float('nan'))])
    out=project(base,panel,['20261202',day],'a'*64)
    p=out['payload'];assert digest(p)==out['sha256'] and len(p['days'])==1
    d=p['days'][0];assert d['counts']['atr']==dict(base=2,ready=1,qualified=1,unknown=1)
    assert d['rows'][0]['pps_lanes']==['atr','energy','pro']
    assert d['rows'][1]['status']=='UNAVAILABLE' and d['rows'][1]['features'] is None
    assert d['counts']['core_eligible_scope']['qualified']==0
    assert project(base.assign(day='20261130'),panel,['20261130'],'a'*64)['payload']['days']==[]
    assert project(base.assign(core=False),panel,[day],'a'*64)['payload']['days'][0]['rows']==[]
    assert project(base.assign(core=False),panel,[day],'a'*64)['payload']['days'][0]['counts']['atr']['base']==0
    assert not p['price_verified'] and not p['decision_changed'] and not p['orders_enabled']
    print('PPS_DISPLAY_PROJECTION_SYNTHETIC_OK')
if __name__=='__main__':self_test()
