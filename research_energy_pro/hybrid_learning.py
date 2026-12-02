"""Post-review ML veto experiment, research only. No replacement or live promotion."""
import math
import numpy as np
from research_energy_pro.adaptive import score
from research_energy_pro.comparison import paired_lower
from research_energy_pro.filter_policy_report import slot_lower

BASES=("energy","pro","pro_first_up")
MODELS=("lightgbm","xgboost","random_forest")

def compare(pool,labels,days,selected,ctx,markets,*,features,fit,ready,start,step,horizon):
    if days!=sorted(set(days)) or pool.duplicated(["day","code"]).any() or not set(pool.day)<=set(days):
        raise ValueError("calendar/duplicate candidate")
    daily={};folds=[]
    for i in range(start,len(days)-horizon,step):
        ds=days[i:min(i+step,len(days)-horizon)]
        train_days=days[:max(0,i-horizon)]
        train=pool[pool.day.isin(train_days)&pool.known&pool.finite]
        if any(days.index(d)+horizon>=i for d in train.day.unique()):raise ValueError("embargo")
        q=pool[pool.day.isin(ds)&pool.finite].copy()
        votes={(d,c):0 for d,c in zip(q.day,q.code)}
        thresholds={};trained=ready(train)
        if trained:
            for name in MODELS:
                fn,_,_=fit(train,name)
                # Fixed veto: median training score, clipped at zero.
                # No threshold selection using evaluation results.
                vals=np.asarray(fn(train[list(features)]),dtype=float)
                if vals.shape!=(len(train),) or not np.isfinite(vals).all():raise ValueError("invalid train score")
                threshold=float(max(0,np.median(vals)))
                thresholds[name]=threshold
                if not q.empty:
                    vals=np.asarray(fn(q[list(features)]),dtype=float)
                    if vals.shape!=(len(q),) or not np.isfinite(vals).all():raise ValueError("invalid test score")
                    for d,c,v in zip(q.day,q.code,vals):votes[d,c]+=int(v>=threshold)
        fold=dict(start=ds[0],end=ds[-1],train_rows=len(train),test_candidate_rows=len(q),
                  test_candidate_days=int(q.day.nunique()),thresholds=thresholds,trained=bool(trained),
                  input_feature_unique_counts={k:int(train[k].nunique()) for k in features})
        for d in ds:
            e=selected[d]["energy"];p=selected[d]["pro"]
            if not set(p)<=set(e):raise ValueError("non-nested frozen picks")
            b={"energy":e,"pro":p,"pro_first_up":[c for c in p[:1] if ctx.get(d,{}).get(markets.get((d,c)),("UNKNOWN","UNKNOWN"))[0]=="UP"]}
            daily[d]={}
            for name,codes in b.items():
                daily[d][name]=[labels[d,c] for c in codes]
                # No replacement. If no learned models or missing features,
                # no learned signal; do not treat unknown as qualified.
                chosen=[c for c in codes if trained and votes.get((d,c),0)>=2]
                daily[d][name+"_veto"]=[labels[d,c] for c in chosen]
        folds.append(fold)
    ds=sorted(daily)
    stats={k:score([(d,daily[d][k]) for d in ds]) for b in BASES for k in (b,b+"_veto")}
    comparisons={}
    for b in BASES:
        k=b+"_veto";a,z=stats[k],stats[b]
        pairs=[];diffs=[]
        for d in ds:
            x,y=[score([(d,daily[d][s])]) for s in (k,b)]
            pairs.append((x["clean"],x["mature"],y["clean"],y["mature"]))
            diffs.append(x["slot_mean_unknown_minus100_pct"]-y["slot_mean_unknown_minus100_pct"])
        enough=all(v["mature"]>=30 and v["signal_days"]>=20 and v["unknown_pct"] is not None and v["unknown_pct"]<=5 for v in (a,z))
        def delta(n):return a[n]-z[n] if a[n] is not None and z[n] is not None else None
        low=paired_lower(pairs) if enough else None
        slot=slot_lower(diffs) if enough else None
        comparisons[k]=dict(sample_floor_met=enough,retained_pct=100*a["mature"]/z["mature"] if z["mature"] else None,
            precision_gain_pp=delta("precision_pct"),adverse_delta_pp=delta("adverse_pct"),
            slot_gain_pp=delta("slot_mean_unknown_minus100_pct"),precision_lower95_pp=low,slot_lower95_pp=slot,
            exploratory_gate=bool(enough and low is not None and low>0 and slot is not None and slot>0 and a["adverse_pct"]<=z["adverse_pct"]))
    return dict(status="POST_REVIEW_HYBRID_VETO_RESEARCH",strategies=stats,comparisons=comparisons,folds=folds,
                evaluated_sessions=len(ds),independent_holdout=False,orders_enabled=False,formal_receipt=False,
                strategy_adoption="HOLD",note="Post-v1 hypothesis. Two of three models must exceed fixed training-only median/zero score. No replacement; matched days, conservative unknown stress. No portfolio return or confirmatory evidence.")

def self_test():
    from datetime import date,timedelta
    import pandas as pd
    ds=[(date(2025,1,1)+timedelta(days=i)).strftime("%Y%m%d") for i in range(22)]
    p=[];labels={};sel={};ctx={};markets={}
    for d in ds:
        sel[d]={"energy":["000001","000002"],"pro":["000001","000002"]}
        ctx[d]={"KOSPI":("UP","NORMAL")}
        for j in (1,2):
            c=f"{j:06}";p.append(dict(day=d,code=c,known=True,finite=True,x=1. if j==1 else -1.))
            labels[d,c]=dict(state="KNOWN",clean=j==1,adverse=j==2,net_pct=4. if j==1 else -6.,mae_pct=-1. if j==1 else -7.,mfe_pct=5.)
            markets[d,c]="KOSPI"
    q=pd.DataFrame(p);seen=[]
    def fit(train,name):
        seen.append(train.day.max())
        return lambda x:x.x.to_numpy(),0,{}
    r=compare(q,labels,ds,sel,ctx,markets,features=["x"],fit=fit,ready=lambda x:True,start=12,step=3,horizon=5)
    assert seen[0]==ds[6]
    assert r["strategies"]["pro"]["mature"]==10 and r["strategies"]["pro_veto"]["mature"]==5
    assert r["strategies"]["pro_veto"]["precision_pct"]==100
    assert r["comparisons"]["pro_veto"]["retained_pct"]==50 and not r["comparisons"]["pro_veto"]["exploratory_gate"]
    assert not r["independent_holdout"] and r["strategy_adoption"]=="HOLD"
    print("HYBRID_VETO_SYNTHETIC_OK")
if __name__=="__main__":self_test()
