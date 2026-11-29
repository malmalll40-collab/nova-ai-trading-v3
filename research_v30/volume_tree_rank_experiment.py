"""Fixed historical tree-model ranking comparison; no live signals or orders."""
import json, sys
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from xgboost import XGBClassifier
from catboost import CatBoostClassifier
from research_v30.volume_rank_experiment import FEATURES, FOLDS, prepare, metrics, pick

def model(kind):
    if kind == 'lightgbm':
        return LGBMClassifier(n_estimators=100, learning_rate=.03, num_leaves=7, max_depth=3, min_child_samples=50, reg_lambda=5, random_state=42, n_jobs=2, verbosity=-1)
    if kind == 'xgboost':
        return XGBClassifier(n_estimators=100, learning_rate=.03, max_depth=3, min_child_weight=15, reg_lambda=5, random_state=42, n_jobs=2, tree_method='hist', eval_metric='logloss')
    if kind == 'catboost':
        return CatBoostClassifier(iterations=100, learning_rate=.03, depth=3, l2_leaf_reg=10, random_seed=42, thread_count=2, verbose=False, allow_writing_files=False)
    raise ValueError('unknown model')

def run(pool):
    p=prepare(pool)
    if set(p.market.unique()) != {'KOSPI','KOSDAQ'}: raise ValueError('market coverage')
    out={'folds':[]}; selections={}
    for lo,hi in FOLDS:
        train=p[p.seq.le(lo-6)&p.core&p.atr_pct.le(.04)].copy()
        test=p[p.seq.between(lo,hi)&p.core&p.atr_pct.le(.04)].copy()
        base=p[p.seq.between(lo,hi)&p.core].copy()
        assert train.seq.max()+5<test.seq.min()
        X=train[FEATURES].astype(float).replace([np.inf,-np.inf],np.nan)
        T=test[FEATURES].astype(float).replace([np.inf,-np.inf],np.nan)
        rules={'core_liquidity':pick(base,base.turnover_log),'atr_liquidity':pick(test,test.turnover_log)}
        for kind in ['lightgbm','xgboost','catboost']:
            clf=model(kind).fit(X,train.clean.astype(int))
            rules[kind]=pick(test,clf.predict_proba(T)[:,1])
        score=pd.Series(index=test.index,dtype=float)
        fallback=model('lightgbm').fit(X,train.clean.astype(int))
        support={}
        for m in ['KOSPI','KOSDAQ']:
            tr=train.market.eq(m);te=test.market.eq(m)
            y=train.loc[tr,'clean'].astype(int)
            use_expert=len(y)>=300 and y.value_counts().min()>=30 and y.nunique()==2
            clf=model('lightgbm').fit(X.loc[tr],y) if use_expert else fallback
            if te.any():score.loc[te]=clf.predict_proba(T.loc[te])[:,1]
            support[m]={'train_rows':int(tr.sum()),'expert':bool(use_expert)}
        assert score.notna().all()
        rules['lightgbm_market_experts']=pick(test,score)
        out['folds'].append({'lo':lo,'hi':hi,'train_rows':len(train),'train_last_seq':int(train.seq.max()),'support':support,'metrics':{k:metrics(v) for k,v in rules.items()}})
        for k,v in rules.items():selections.setdefault(k,[]).append(v)
    out['all']={k:metrics(pd.concat(v)) for k,v in selections.items()}
    out['recent']={k:metrics(pd.concat(v[2:])) for k,v in selections.items()}
    return out

if __name__=='__main__':
    # Only trusted locally generated cohort. Never load an untrusted pickle.
    p=pd.read_pickle(sys.argv[1]); print(json.dumps(run(p),indent=2,allow_nan=False))
