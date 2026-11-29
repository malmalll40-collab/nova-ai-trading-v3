"""Historical expanding-window ranking experiment, research only."""
import json
import numpy as np
import pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression, Ridge

FEATURES=['atr_pct','stretch_atr','ret5','ret10','ret20','relative20','relative_change5','relative_change10','rvol_now','rvol_mean3','volume_persistence','close_location','compression','rsi','upper_wick','turnover_log','cmf','rejection']
FOLDS=[(365,454),(455,545),(546,635),(636,725)]

def prepare(p):
    p=p.copy().reset_index(drop=True)
    if p.duplicated(['day','code']).any() or p.day.max()!='20261127' or not p.groupby('day').size().eq(300).all():raise ValueError('invalid cohort')
    p['net']=100*((1+p.r5/100)*.994/1.006-1)
    p['known']=np.isfinite(p.net)&np.isfinite(p.mae5)
    p['clean']=p.known&p.net.ge(3)&p.mae5.gt(-5)
    p['bad']=~p.known|(p.net.le(-5)|p.mae5.le(-5))
    return p

def metrics(t):
    n=len(t); k=int(t.known.sum()); u=n-k
    return dict(signals=n,days=int(t.day.nunique()),known=k,clean=int(t.clean.sum()),known_adverse=int((t.bad&t.known).sum()),unknown=u,precision_pct=round(100*t.clean.mean(),4) if n else None,risk_pct=round(100*t.bad.mean(),4) if n else None,mean_known_net_pct=round(t.loc[t.known,'net'].mean(),4) if k else None,stress_pct=round((t.loc[t.known,'net'].sum()-100*u)/n,4) if n else None)

def fit_model(kind,x,y):
    est=LogisticRegression(C=0.1,max_iter=1000) if kind=='logit' else Ridge(alpha=100)
    return make_pipeline(SimpleImputer(strategy='median'),StandardScaler(),est).fit(x,y)

def pick(t,score):
    z=t.assign(score=score).sort_values(['day','score','code'],ascending=[True,False,True]);return z.groupby('day').head(2).copy()

def run(p):
    p=prepare(p);out={};selections={}
    for lo,hi in FOLDS:
        train=p[p.seq.le(lo-6)&p.core&p.atr_pct.le(.04)].copy();test=p[p.seq.between(lo,hi)&p.core&p.atr_pct.le(.04)].copy();base=p[p.seq.between(lo,hi)&p.core].copy()
        assert train.seq.max()+5<test.seq.min() and len(train)>200
        X=train[FEATURES].astype(float).replace([np.inf,-np.inf],np.nan);T=test[FEATURES].astype(float).replace([np.inf,-np.inf],np.nan)
        a=fit_model('logit',X,train.clean.astype(int));b=fit_model('logit',X,train.bad.astype(int));c=fit_model('ridge',X.loc[train.known],train.loc[train.known,'net'].clip(-20,20));pc=a.predict_proba(T)[:,1];pb=b.predict_proba(T)[:,1];ret=c.predict(T)
        rules={'core_liquidity':pick(base,base.turnover_log),'atr_liquidity':pick(test,test.turnover_log),'atr_clean_prob':pick(test,pc),'atr_clean_minus_risk':pick(test,pc-pb),'atr_expected_net':pick(test,ret)}
        out[str(lo)]={'train_rows':len(train),'train_last_seq':int(train.seq.max()),'test_dates':[str(p.loc[p.seq.eq(lo),'day'].iloc[0]),str(p.loc[p.seq.eq(hi),'day'].iloc[0])],'eligible_test':len(test),'metrics':{k:metrics(v) for k,v in rules.items()}}
        for k,v in rules.items():selections.setdefault(k,[]).append(v)
    out['all']={k:metrics(pd.concat(v)) for k,v in selections.items()};out['recent']={k:metrics(pd.concat(v[2:])) for k,v in selections.items()}
    return out
if __name__=='__main__':
    import sys
    # Trusted locally generated cohort only; pickle is unsafe for untrusted files.
    p=pd.read_pickle(sys.argv[1]);print(json.dumps(run(p),indent=2))
