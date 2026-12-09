"""Offline extension of PR71 quiet relative-strength rule to fixed market panels.
Not the original v23 universe or production signal. No network or persistence.
"""
import numpy as np
import pandas as pd
H=5
RULES=('liquidity','early_rise')

def features(g,idx):
    c=g.close.astype(float);p=c.shift();h=g.high.astype(float);l=g.low.astype(float)
    prior=g.day.map(idx).shift();ir=prior/prior.shift(20)-1
    r=c.pct_change(fill_method=None);atr=pd.concat([h-l,(h-p).abs(),(l-p).abs()],axis=1).max(axis=1).rolling(14).mean()/c
    f=pd.DataFrame(dict(day=g.day,code=g.code,seq=g.seq,ret5=c/c.shift(5)-1,ret20=c/c.shift(20)-1,relative20=c/c.shift(20)-1-ir,vol20=r.rolling(20).std(),turnover_log=np.log1p(g.value.rolling(20).median()),safe=(atr>0)&(atr<=.10)))
    f['stress']=100*(c.shift(-H)*.997/(g.open.shift(-1)*1.003)-1)
    f['adverse']=pd.concat([l.shift(-j) for j in range(1,H+1)],axis=1).min(axis=1,skipna=False)/g.open.shift(-1)-1
    return f[(np.arange(len(g))>=65)&np.isfinite(f[['ret5','ret20','relative20','vol20','turnover_log']]).all(axis=1)&f.safe].copy()

def select(q,rule):
    if rule not in RULES or q.duplicated(['day','code']).any():raise ValueError('COHORT')
    z=q.copy()
    if rule=='early_rise':
        z=z[z.vol20.gt(0)&z.ret5.between(-.03,.03)&z.ret20.between(-.05,.15)&z.relative20.gt(0)].copy()
        z['score']=z.relative20/z.vol20
    else:z['score']=z.turnover_log
    return z.sort_values(['day','score','code'],ascending=[True,False,True]).groupby('day').head(2)

def evaluate(q):
    rows=[]
    for year,z in [('all',q)]+[(str(y),g) for y,g in q.groupby(q.day.str[:4])]:
        for rule in RULES:
            t=select(z,rule);v=t.stress.dropna();n=len(v);total=len(t)
            rows.append(dict(period=year,rule=rule,eligible_days=z.day.nunique(),signal_days=t.day.nunique(),events=total,resolved=n,unknown=total-n,positive=int(v.gt(0).sum()),rise3=int(v.ge(3).sum()),adverse=int(t.loc[v.index,'adverse'].le(-.05).sum()),stress_sum=float(v.sum()),mean_stress_pct=float(v.mean()) if n else None,unknown_minus100_pct=(float(v.sum())-100*(total-n))/total if total else None))
    return rows
