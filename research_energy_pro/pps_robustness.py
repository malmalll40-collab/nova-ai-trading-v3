"""Exploratory robustness checks, not activation criteria or independent evidence."""
import numpy as np
import pandas as pd

LANES=('atr','energy','pro','core_eligible_scope')
REGIMES=('UP','SIDEWAYS','DOWN','UNKNOWN')
BLOCK=20
REPS=2000

def regimes(idx,days):
    out=[]
    for market in ('KOSPI','KOSDAQ'):
        x=idx[idx.market.eq(market)].set_index('day').sort_index().close
        if list(x.index)!=days or not np.isfinite(x).all() or not x.gt(0).all():
            raise ValueError('regime index coverage')
        # Same prior-session lag as baseline market gate; no future price.
        r=x.shift(1)/x.shift(21)-1
        label=np.select([r.isna(),r>=.03,r<=-.03],['UNKNOWN','UP','DOWN'],default='SIDEWAYS')
        out.append(pd.DataFrame(dict(day=days,market=market,regime=label)))
    return pd.concat(out,ignore_index=True)

def difference(a):
    p=a[a.pps.eq(True)].net_pct.dropna()
    n=a[a.pps.eq(False)].net_pct.dropna()
    return float(p.mean()-n.mean()) if len(p) and len(n) else None

def block_interval(a,days):
    # Resample calendar blocks, including empty blocks, keeping cross-sectional
    # dependence and overlapping 5-session outcomes together approximately.
    q=a[a.net_pct.notna() & a.pps.notna()].copy()
    if q.empty:return dict(interval=None,valid_replicates=0,blocks=0,pps_blocks=0)
    q['block']=q.day.map({d:i//BLOCK for i,d in enumerate(days)})
    count=(len(days)+BLOCK-1)//BLOCK
    p=q[q.pps.eq(True)].groupby('block').net_pct.agg(['sum','count']).reindex(range(count),fill_value=0).to_numpy()
    n=q[q.pps.eq(False)].groupby('block').net_pct.agg(['sum','count']).reindex(range(count),fill_value=0).to_numpy()
    pb=int((p[:,1]>0).sum());nb=int((n[:,1]>0).sum())
    if min(pb,nb)<5:return dict(interval=None,valid_replicates=0,blocks=count,pps_blocks=pb,not_pps_blocks=nb)
    rng=np.random.default_rng(20261205)
    draws=rng.integers(0,count,size=(REPS,count))
    pp=p[draws].sum(axis=1);nn=n[draws].sum(axis=1)
    ok=(pp[:,1]>0)&(nn[:,1]>0)
    values=pp[ok,0]/pp[ok,1]-nn[ok,0]/nn[ok,1]
    interval=[float(v) for v in np.quantile(values,[.025,.975])] if len(values)>=.95*REPS else None
    return dict(interval=interval,valid_replicates=len(values),blocks=count,pps_blocks=pb,not_pps_blocks=nb)

def robust(rows,idx,days,metrics):
    x=rows.merge(regimes(idx,days),on=['day','market'],how='left',validate='many_to_one')
    x['regime']=x.regime.fillna('UNKNOWN')
    result={}
    for lane in LANES:
        a=x[x.lane.eq(lane)].copy()
        a['month']=a.day.str[:6]
        p=a[a.pps.eq(True)&a.net_pct.notna()]
        n=a[a.pps.eq(False)&a.net_pct.notna()]
        months=sorted(a.month.unique())
        leave=[dict(month=m,delta=difference(a[a.month.ne(m)])) for m in months]
        valid=[v for v in leave if v['delta'] is not None]
        best=p.groupby('month').net_pct.count()
        # Same market/day matching reduces composition confounding; not causal.
        pairs=p.groupby(['day','market']).net_pct.mean().to_frame('p').join(
            n.groupby(['day','market']).net_pct.mean().to_frame('n'),how='inner')
        result[lane]=dict(delta_pps_vs_not_pps=difference(a),
            by_regime={r:dict(all=metrics(a[a.regime.eq(r)]),
                              pps=metrics(a[a.regime.eq(r)&a.pps.eq(True)]),
                              not_pps=metrics(a[a.regime.eq(r)&a.pps.eq(False)])) for r in REGIMES},
            by_market={m:dict(all=metrics(a[a.market.eq(m)]),pps=metrics(a[a.market.eq(m)&a.pps.eq(True)]),
                              not_pps=metrics(a[a.market.eq(m)&a.pps.eq(False)])) for m in ('KOSPI','KOSDAQ')},
            monthly={m:dict(pps=metrics(a[a.month.eq(m)&a.pps.eq(True)]),
                            not_pps=metrics(a[a.month.eq(m)&a.pps.eq(False)])) for m in months},
            max_month_sample_share=float(best.max()/len(p)) if len(p) else None,
            leave_one_month_out=leave,
            worst_leave_one_month_out=min(valid,key=lambda v:v['delta']) if valid else None,
            matched_market_days=len(pairs),
            matched_market_day_mean_delta=float((pairs.p-pairs.n).mean()) if len(pairs) else None,
            exploratory_block_bootstrap=block_interval(a,days[:-5]))
    return dict(regime_definition='prior index close 20-session return >=3% UP, <=-3% DOWN, otherwise SIDEWAYS',
                block_sessions=BLOCK,bootstrap_replicates=REPS,retrospective_only=True,
                multiple_testing_adjusted=False,lanes=result)

def self_test():
    days=pd.bdate_range('2025-01-01',periods=130).strftime('%Y%m%d').tolist()
    idx=pd.DataFrame([dict(day=d,market=m,close=100*(1.01 if m=='KOSPI' else .99)**i)
                      for m in ('KOSPI','KOSDAQ') for i,d in enumerate(days)])
    r=regimes(idx,days)
    assert r[r.day.eq(days[20])].regime.eq('UNKNOWN').all()
    assert r[(r.day.eq(days[21]))&r.market.eq('KOSPI')].regime.iloc[0]=='UP'
    assert r[(r.day.eq(days[21]))&r.market.eq('KOSDAQ')].regime.iloc[0]=='DOWN'
    idx.loc[idx.day.eq(days[-1]),'close']=100000
    assert r.equals(regimes(idx,days))
    a=pd.DataFrame([dict(day=d,pps=p,net_pct=3.0 if p else 1.0)
                    for d in days[:-5] for p in (True,False)])
    assert difference(a)==2
    assert block_interval(a,days[:-5])['interval']==[2.,2.]
    assert block_interval(a.iloc[:4],days[:-5])['interval'] is None
    print('PPS_REGIME_ROBUSTNESS_SYNTHETIC_OK')
