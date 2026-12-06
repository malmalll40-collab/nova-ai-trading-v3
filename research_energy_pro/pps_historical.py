"""Retrospective PPS comparison; never a prospective receipt or live ranking."""
import argparse, json, math, os
from pathlib import Path
import numpy as np
import pandas as pd
from research_energy_pro.pps import PARAMS,PROTOCOL,segments,features,flags
from research_energy_pro.feature_bridge import compute,index_inputs
from research_energy_pro.selector import select,canonical
from research_energy_pro.pps_runner import load
from research_energy_pro.pps_robustness import robust, self_test as robustness_test
from research_energy_pro.pps_projection import project, self_test as projection_test

LANES=('atr','energy','pro','core_eligible_scope')
KEYS=('p20','p120','atr_pct','vr','dist_atr','peer_rs')
CUTOFF='20261203'

def feature_panel(raw,days):
    # Same causal rolling equations as frozen PPS; rank within date and market.
    d=segments(raw,days);g=d.groupby('seg',sort=False)
    def roll(s,n,op):
        return getattr(s.groupby(d.seg,sort=False).rolling(n),op)().reset_index(level=0,drop=True).reindex(d.index)
    prev=g.c.shift()
    tr=pd.concat([d.h-d.l,(d.h-prev).abs(),(d.l-prev).abs()],axis=1).max(axis=1)
    atr=roll(tr,14,'mean')
    ema=g.c.ewm(span=20,adjust=False).mean().reset_index(level=0,drop=True).reindex(d.index)
    d['atr_pct']=atr/d.c;d['vr']=d.v/roll(g.v.shift(),20,'mean')
    d['dist_atr']=(d.c-ema)/atr;d['ret20']=d.c/g.c.shift(20)-1
    for n in (20,120):
        lo=roll(d.l,n,'min');hi=roll(d.h,n,'max')
        d[f'p{n}']=(d.c-lo)/(hi-lo).where(hi>lo)
    group=d.groupby(['day','market'],sort=False).ret20
    d['peer_rs']=group.rank(pct=True)
    d.loc[group.transform('count')<PARAMS['peer_count_min'],'peer_rs']=np.nan
    # Outcomes separate from all feature and selection calculations; no substitution.
    buy=g.o.shift(-1);sell=g.c.shift(-5)
    exact=g.seq.shift(-5).eq(d.seq+5)
    low=pd.concat([g.l.shift(-i) for i in range(1,6)],axis=1).min(axis=1)
    d['net_pct']=((sell*(1-.0015)/(buy*(1+.0015))-1)*100).where(exact)
    d['stress_pct']=((sell*(1-.003)/(buy*(1+.003))-1)*100).where(exact)
    d['mae_pct']=((low/buy-1)*100).where(exact)
    return d[['day','code','market',*KEYS,'net_pct','stress_pct','mae_pct']]

def compare_prefix(raw,days,panel,day):
    subset=[d for d in days if d<=day]
    a=features(raw[raw.BAS_DD<=day],subset,day).set_index('code').sort_index()
    b=panel[panel.day.eq(day)].set_index('code').sort_index()
    pd.testing.assert_index_equal(a.index,b.index)
    pd.testing.assert_frame_equal(a[list(KEYS)],b[list(KEYS)],check_dtype=False,rtol=1e-10,atol=1e-12)

def selection_rows(raw,idx,days):
    if sorted(raw.BAS_DD.unique())!=days or sorted(idx.day.unique())!=days:raise ValueError('calendar')
    if raw.duplicated(['BAS_DD','ISU_CD']).any() or idx.duplicated(['day','market']).any():raise ValueError('duplicate')
    inputs,_=index_inputs(idx,days)
    return pd.concat([compute(raw[raw.market.eq(m)],inputs[inputs.market.eq(m)],days)
                      for m in ('KOSPI','KOSDAQ')],ignore_index=True)

def lane_rows(base,panel,days):
    # Include only matured decision days. Retain unknown outcomes and unavailable PPS.
    allowed=set(days[:-5]);rows=[]
    lookup=panel.set_index(['day','code'])
    for day,frame in base.groupby('day',sort=True):
        if day not in allowed:continue
        records=frame.to_dict('records')
        for r in records:
            if not math.isfinite(r['range_ratio']):r['range_ratio']=None
        selected=select(day,records)
        sets={k:set(selected[k]) for k in LANES[:3]}
        for r in records:
            lanes=[k for k in LANES[:3] if r['code'] in sets[k]]
            if r['core']:lanes.append('core_eligible_scope')
            if not lanes:continue
            key=(day,r['code'])
            f=lookup.loc[key].to_dict() if key in lookup.index else None
            q=flags(f)
            known=f is not None and all(math.isfinite(float(f[k])) for k in ('net_pct','stress_pct','mae_pct'))
            # Position buckets use only available PPS data, no imputed outcomes.
            bucket=min(9,int(f['p120']*10)) if q['status']=='READY' else None
            for lane in lanes:
                rows.append(dict(day=day,market=f['market'] if f is not None else 'UNKNOWN',lane=lane,pps=q['core_pps' if lane=='core_eligible_scope' else 'selected_pps'],
                                 bucket=bucket,net_pct=f['net_pct'] if known else np.nan,
                                 stress_pct=f['stress_pct'] if known else np.nan,
                                 mae_pct=f['mae_pct'] if known else np.nan))
    return pd.DataFrame(rows,columns=['day','market','lane','pps','bucket','net_pct','stress_pct','mae_pct'])

def metrics(a):
    b=a[a.net_pct.notna()];n=len(a);k=len(b)
    def avg(s):return float(s.mean()) if len(s) else None
    return dict(n=n,known=k,unknown=n-k,signal_days=int(a.day.nunique()),
                mean_net_pct=avg(b.net_pct),median_net_pct=float(b.net_pct.median()) if k else None,
                win_pct=100*float(b.net_pct.gt(0).mean()) if k else None,
                mae3_pct=100*float(b.mae_pct.le(-3).mean()) if k else None,
                stress_pct=avg(b.stress_pct),
                stress_unknown_minus100_pct=float((b.stress_pct.sum()-100*(n-k))/n) if n else None,
                equal_day_mean_pct=avg(b.groupby('day').net_pct.mean()))
def report(rows):
    result={}
    for lane in LANES:
        a=rows[rows.lane.eq(lane)]
        result[lane]=dict(all=metrics(a),pps=metrics(a[a.pps.eq(True)]),
            not_pps=metrics(a[a.pps.eq(False)]),unavailable=metrics(a[a.pps.isna()]),
            position120_deciles={str(i):metrics(a[a.bucket.eq(i)]) for i in range(10)})
    return result

def run(dsn):
    raw,idx,days,h=load(dsn,CUTOFF)
    base=selection_rows(raw,idx,days)
    panel=feature_panel(raw,days)
    for day in (days[len(days)//2],days[-1]):compare_prefix(raw,days,panel,day)
    rows=lane_rows(base,panel,days)
    out=dict(kind='RETROSPECTIVE_EXPLORATORY_ONLY',protocol=PROTOCOL,parameters=PARAMS,
             source_sha256=h,raw_rows=len(raw),sessions=len(days),first_day=days[0],
             last_day=days[-1],last_mature_decision=days[-6],prefix_parity_checks=2,
             independent_future_observations=False,orders_enabled=False,
             calendar_verified=False,inventory_verified=False,ai_lane_status='NOT_AVAILABLE',
             core_scope='selector eligible universe, not full 5-Core universe',
             summary=report(rows),by_year={y:report(rows[rows.day.str[:4].eq(y)])
                                           for y in sorted(set(d[:4] for d in days[:-5]))})
    out['robustness']=robust(rows,idx,days,metrics)
    projection=project(base,panel,days,h)
    Path('pps-display-projection.json').write_text(canonical(projection),encoding='utf-8')
    print(json.dumps(dict(status='PPS_DISPLAY_PROJECTION_READY',days=len(projection['payload']['days']),sha256=projection['sha256'],orders_enabled=False)),flush=True)
    Path('pps-historical-report.json').write_text(canonical(out),encoding='utf-8')
    compact={k:{s:v[s] for s in ('all','pps','not_pps','unavailable')} for k,v in out['summary'].items()}
    # Reuse the existing replay data; no additional provider or archive reads.
    from research_energy_pro.paired_runtime_review import assess as paired_assess
    paired=paired_assess(rows,days,h)
    Path('aae-paired-runtime-report.json').write_text(canonical(paired),encoding='utf-8')
    print(json.dumps(dict(status='AAE_PAIRED_RUNTIME_REVIEW',**paired),allow_nan=False),flush=True)
    # Independent diagnostic, never feeds the existing projection or selector.
    from research_energy_pro.regime_gate_diagnostic import assess as regime_assess
    regime=regime_assess(raw,idx,days,base,panel,h)
    Path('regime-gate-diagnostic.json').write_text(canonical(regime),encoding='utf-8')
    print(json.dumps(dict(status='REGIME_GATE_DIAGNOSTIC',**regime),allow_nan=False),flush=True)
    print(json.dumps(dict(status='PPS_HISTORICAL_REPLAY_DONE',raw_rows=len(raw),sessions=len(days),
                          comparison=compact,independent_future_observations=False,orders_enabled=False),
                     allow_nan=False),flush=True)

def self_test():
    days=pd.bdate_range('2025-01-01',periods=155).strftime('%Y%m%d').tolist()
    records=[]
    for m,offset in [('KOSPI',0),('KOSDAQ',100)]:
        for j in range(100):
            code=f'{offset+j+1:06d}'
            for i,day in enumerate(days):
                px=100+j+i
                records.append(dict(market=m,BAS_DD=day,ISU_CD=code,TDD_OPNPRC=px,
                    TDD_HGPRC=px+2,TDD_LWPRC=px-2,TDD_CLSPRC=px,ACC_TRDVOL=100,
                    ACC_TRDVAL=px*100,CMPPREVDD_PRC=1,LIST_SHRS=1000,MKTCAP=px*1000))
    raw=pd.DataFrame(records);panel=feature_panel(raw,days)
    compare_prefix(raw,days,panel,days[140]);compare_prefix(raw,days,panel,days[-1])
    a=panel[(panel.code=='000001')&(panel.day==days[140])].iloc[0]
    assert abs(a.net_pct-((245*.9985)/(241*1.0015)-1)*100)<1e-10
    assert panel[panel.day.isin(days[-5:])].net_pct.isna().all()
    # A discontinuity must leave an unknown outcome, not a zero or a substitute.
    raw.loc[(raw.ISU_CD=='000001')&(raw.BAS_DD==days[143]),'CMPPREVDD_PRC']=9
    panel=feature_panel(raw,days)
    assert panel[(panel.code=='000001')&(panel.day==days[140])].net_pct.isna().all()
    assert report(pd.DataFrame(columns=['day','lane','pps','bucket','net_pct','stress_pct','mae_pct']))['atr']['all']['known']==0
    robustness_test()
    projection_test()
    # Exercise aggregate regime report on matched lanes, including missing groups.
    ix=pd.DataFrame([dict(day=d,market=m,close=100+i) for m in ('KOSPI','KOSDAQ') for i,d in enumerate(days)])
    test_rows=pd.DataFrame([dict(day=days[140],market='KOSPI',lane='atr',pps=p,bucket=5,net_pct=v,stress_pct=v-.3,mae_pct=-2.) for p,v in ((True,3.),(False,1.))])
    q=robust(test_rows,ix,days,metrics)['lanes']['atr']
    assert q['matched_market_days']==1 and q['matched_market_day_mean_delta']==2.
    assert q['by_market']['KOSDAQ']['pps']['n']==0
    print('PPS_HISTORICAL_SYNTHETIC_OK')
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--test',action='store_true');args=ap.parse_args()
    if args.test:self_test()
    else:run(os.environ['NOVA_VOLUME_RESEARCH_DSN'])
