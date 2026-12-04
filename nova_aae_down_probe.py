"""Fixed exploratory DOWN-regime hypotheses; no live signal or order changes."""
import numpy as np
import pandas as pd
from research_energy_pro.pps_robustness import block_interval
VERSION='NOVA-AAE-DOWN-HYPOTHESES-V1'
RULES={
    'RESILIENT_TREND':'ret20 >= 0, ret5 > 0, compression < 1',
    'EARLY_REBOUND':'ret20 <= -0.08, ret5 >= 0, CMF > 0',
    'SELL_PRESSURE_EASING':'ret5 <= -0.05, compression < 0.8, CMF > 0',
}
def masks(q):
    return {
        'RESILIENT_TREND':(q.ret20>=0)&(q.ret5>0)&(q.compression<1),
        'EARLY_REBOUND':(q.ret20<=-.08)&(q.ret5>=0)&(q.cmf_value>0),
        'SELL_PRESSURE_EASING':(q.ret5<=-.05)&(q.compression<.8)&(q.cmf_value>0),
    }
def stats(a):
    b=a[a.net_pct.notna()];k=len(b)
    return dict(n=len(a),known=k,unknown=len(a)-k,
                mean=float(b.net_pct.mean()) if k else None,
                win=float(b.net_pct.gt(0).mean()*100) if k else None,
                mae3=float(b.mae_pct.le(-3).mean()*100) if k else None,
                stress=float(b.stress_pct.mean()) if k else None)
def compare(q,mask,days):
    p,n=stats(q[mask]),stats(q[~mask])
    a=q.assign(pps=mask)
    x=a[a.pps&a.net_pct.notna()].groupby(['day','market']).net_pct.mean().to_frame('p')
    y=a[~a.pps&a.net_pct.notna()].groupby(['day','market']).net_pct.mean().to_frame('n')
    m=x.join(y,how='inner');delta=float((m.p-m.n).mean()) if len(m) else None
    ci=block_interval(a,days)['interval'];why=[]
    if min(p['known'],n['known'])<50:why.append('sample')
    if any(t['n']==0 or t['known']/t['n']<.95 for t in (p,n)):why.append('coverage')
    if p['mean'] is None or p['mean']<=0:why.append('net')
    if p['stress'] is None or p['stress']<=0:why.append('stress')
    if p['mean'] is None or n['mean'] is None or p['mean']<=n['mean']:why.append('incremental')
    if p['mae3'] is None or n['mae3'] is None or p['mae3']>n['mae3']:why.append('risk')
    if len(m)<30 or delta is None or delta<=0:why.append('matched')
    if ci is None or ci[0]<=0:why.append('interval')
    return dict(candidate=p,other=n,matched_days=len(m),matched_delta=delta,ci=ci,provisional_review_pass=not why,failures=why)
def probe(frame,days):
    """Features/outcomes supplied by a verified historical replay. This module cannot attest the source."""
    if not days or days!=sorted(set(days)) or len(days)<12:raise ValueError('calendar')
    if frame.duplicated(['day','code']).any() or not frame.day.isin(days[:-5]).all():raise ValueError('duplicate or unmatured decision')
    if not frame.market.isin(['KOSPI','KOSDAQ']).all() or not frame.regime.isin(['UP','SIDEWAYS','DOWN','UNKNOWN']).all():raise ValueError('scope')
    if not pd.api.types.is_bool_dtype(frame.core) or frame.core.isna().any():raise ValueError('core')
    f=['turnover_log','ret20','ret5','compression','cmf_value']
    if not np.isfinite(frame[f].to_numpy(dtype=float)).all():raise ValueError('feature')
    outcols=['net_pct','stress_pct','mae_pct'];known=frame[outcols].notna().sum(axis=1)
    if not known.isin([0,3]).all() or not np.isfinite(frame.loc[known.eq(3),outcols].to_numpy(dtype=float)).all():raise ValueError('outcome coverage')
    early=[d for d in days if d<'20200101'];late=[d for d in days if d>='20200101']
    if min(len(early),len(late))<=5:raise ValueError('split coverage')
    # Selection uses only causal turnover and identity; outcome fields never affect the pool.
    pool=frame.sort_values(['day','turnover_log','code'],ascending=[True,False,True]).groupby('day',sort=False).head(300)
    q=pool[~pool.core&pool.regime.eq('DOWN')].copy()
    out=dict(version=VERSION,rules=RULES,early_last_decision=early[-6],later_first_decision=late[0],later_last_decision=late[-6],purged_early_dates=early[-5:],scope='top 300 combined eligible liquidity pool, non-core DOWN only; overlapping outcomes, not a portfolio',hold_sessions=5,cost_bps_per_side=15,stress_bps_per_side=30,source_verified_by_module=False,multiple_testing_adjusted=False,independent_future_verified=False,live_promotion_authorized=False,orders_enabled=False,results={})
    for label,ds in [('early',early),('later',late)]:
        a=q[q.day.isin(ds[:-5])]
        for name,mask in masks(a).items():out['results'].setdefault(name,{})[label]=compare(a,mask,ds[:-5])
    for v in out['results'].values():
        v['eligible_for_further_research']=all(v[k]['provisional_review_pass'] for k in ('early','later'))
        v['live_promotion_authorized']=False
    return out
def self_test():
    days=pd.bdate_range('2019-10-01','2020-03-31').strftime('%Y%m%d').tolist()
    rows=[]
    for d in days[:-5]:
        for c,ret in [('000001',-.1),('000002',.1),('000003',-.01)]:
            rows.append(dict(day=d,code=c,market='KOSPI',core=False,regime='DOWN',turnover_log=10.,ret20=ret,ret5=.01,compression=.9,cmf_value=.2,net_pct=1.,stress_pct=.7,mae_pct=-2.))
    f=pd.DataFrame(rows);r=probe(f,days)
    assert not r['live_promotion_authorized'] and not r['orders_enabled'] and len(r['purged_early_dates'])==5
    assert r['results']['EARLY_REBOUND']['early']['candidate']['n']>0
    assert all(not x['live_promotion_authorized'] for x in r['results'].values())
    assert all(not x['eligible_for_further_research'] for x in r['results'].values())
    f.loc[0,'net_pct']=np.nan
    try:probe(f,days)
    except ValueError:pass
    else:raise AssertionError('partial outcome accepted')
    print('AAE_DOWN_HYPOTHESES_OK')
if __name__=='__main__':self_test()
