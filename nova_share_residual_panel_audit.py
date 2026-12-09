"""Offline follow-up to #318 and #70; fixed hypotheses, no live use."""
import numpy as np
import pandas as pd
H=5
RULES=('liquidity','relative20','residual20','residual_reversal5','hybrid_pullback')

def turnover_features(g):
    """Caller verifies price-continuous segments, including share changes."""
    v=g.vol.astype(float);s=g.shares.astype(float)
    if not (np.isfinite(v).all() and np.isfinite(s).all() and v.gt(0).all() and s.gt(0).all()):raise ValueError('VOLUME_SCOPE')
    t=v/s
    raw=v/v.shift().rolling(20).mean();norm=t/t.shift().rolling(20).mean()
    changed=s.rolling(21).max().ne(s.rolling(21).min())&s.rolling(21).count().eq(21)
    c=g.close.astype(float)
    return pd.DataFrame(dict(day=g.day,code=g.code,raw=raw,normalized=norm,share_change=changed,breakout=c>g.high.shift().rolling(20).max(),stress=100*(c.shift(-H)*.997/(g.open.shift(-1)*1.003)-1)))

def turnover_audit(q):
    rows=[]
    for name,z in [('all',q[q.share_change]),('breakout',q[q.share_change&q.breakout])]:
        z=z[np.isfinite(z[['raw','normalized']]).all(axis=1)]
        a=z.raw.gt(1.4);b=z.normalized.gt(1.4)
        for rule,mask in [('raw',a),('normalized',b),('both',a&b),('raw_only',a&~b),('normalized_only',b&~a)]:
            t=z[mask];v=t.stress.dropna();rows.append(dict(cohort=name,rule=rule,eligible=len(z),events=len(t),resolved=len(v),unknown=len(t)-len(v),positive=int(v.gt(0).sum()),stress_sum=float(v.sum())))
    return rows

def residual_features(g,idx):
    # Both price windows end t-1; beta fitted through t-2.
    c=np.log(g.close.astype(float)).shift();m=np.log(g.day.map(idx).astype(float)).shift()
    r=c.diff();s=m.diff();var=s.rolling(60).var().shift();beta=r.rolling(60).cov(s).shift()/var.where(var>1e-12)
    sd=np.sqrt((r.rolling(60).var().shift()-beta**2*var).clip(lower=0)).where(lambda x:x>1e-6)
    e5=(c-c.shift(5)-beta*(m-m.shift(5)))/sd/np.sqrt(5)
    e20=(c-c.shift(20)-beta*(m-m.shift(20)))/sd/np.sqrt(20)
    prev15=(c.shift(5)-c.shift(20)-beta*(m.shift(5)-m.shift(20)))/sd/np.sqrt(15)
    from nova_early_rise_panel_audit import features
    f=features(g,idx)
    f=f.assign(relative20_lag=((c-c.shift(20))-(m-m.shift(20))).reindex(f.index),residual20=e20.reindex(f.index),residual5=e5.reindex(f.index),residual15_skip5=prev15.reindex(f.index))
    return f[np.isfinite(f[['relative20_lag','residual20','residual5','residual15_skip5']]).all(axis=1)].copy()

def select(q,rule):
    if rule not in RULES or q.duplicated(['day','code']).any():raise ValueError('COHORT')
    z=q.copy()
    if rule=='liquidity':z['score']=z.turnover_log
    elif rule=='relative20':z['score']=z.relative20_lag
    elif rule=='residual20':z['score']=z.residual20
    elif rule=='residual_reversal5':z=z[z.residual5.lt(0)].copy();z['score']=-z.residual5
    else:
        z=z[z.residual15_skip5.gt(0)&z.residual5.lt(0)].copy()
        z['score']=(z.groupby('day').residual15_skip5.rank(pct=True)+(-z.residual5).groupby(z.day).rank(pct=True))/2
    return z.sort_values(['day','score','code'],ascending=[True,False,True]).groupby('day').head(2)

def residual_audit(q):
    rows=[]
    for period,z in [('all',q)]+[(str(y),g) for y,g in q.groupby(q.day.str[:4])]:
        for rule in RULES:
            t=select(z,rule);v=t.stress.dropna();rows.append(dict(period=period,rule=rule,eligible=len(z),events=len(t),resolved=len(v),unknown=len(t)-len(v),positive=int(v.gt(0).sum()),rise3=int(v.ge(3).sum()),adverse=int(t.loc[v.index,'adverse'].le(-.05).sum()),stress_sum=float(v.sum())))
    return rows
