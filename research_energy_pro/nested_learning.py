"""Post-reviewed v3: nested chronological veto tuning and bounded SHAP diagnostics.
No live adoption. Outer labels are never used to select that fold's policy.
"""
import numpy as np
import optuna
from research_energy_pro.adaptive import score
from research_energy_pro.comparison import paired_lower
from research_energy_pro.filter_policy_report import slot_lower

BASES=("energy","pro","pro_first_up")
MODELS=("lightgbm","xgboost","random_forest")
SPACE={"quantile":[0.0,0.25,0.5],"votes":[1,2,3]}
INNER=90
MIN_INNER=10
RETENTION=.6

def base_codes(d,selected,ctx,markets):
    p=selected[d]["pro"];e=selected[d]["energy"]
    if not set(p)<=set(e):raise ValueError("non-nested frozen picks")
    return {"energy":e,"pro":p,"pro_first_up":[c for c in p[:1] if ctx.get(d,{}).get(markets.get((d,c)),("UNKNOWN","UNKNOWN"))[0]=="UP"]}

def fit_scores(train,q,features,fit):
    result={}
    for name in MODELS:
        fn,_,_=fit(train,name)
        a=np.asarray(fn(train[list(features)]),dtype=float)
        b=np.asarray(fn(q[list(features)]),dtype=float) if len(q) else np.array([])
        if a.shape!=(len(train),) or b.shape!=(len(q),) or not np.isfinite(a).all() or not np.isfinite(b).all():raise ValueError("score shape")
        result[name]=(a,dict(zip(zip(q.day,q.code),b)))
    return result

def passes(scores,day,code,policy):
    if policy is None:return True
    # Missing features never count as a learned approval; no substitutions.
    key=(day,code)
    if any(key not in v[1] for v in scores.values()):return False
    return sum(v[1][key]>=float(np.quantile(v[0],policy["quantile"])) for v in scores.values())>=policy["votes"]

def stats(days,base,labels,scores,policy):
    return score([(d,[labels[d,c] for c in base[d] if passes(scores,d,c,policy)]) for d in days])

def choose(days,base,labels,scores):
    b=stats(days,base,labels,{},None)
    if b["mature"]<MIN_INNER or b["signal_days"]<MIN_INNER:
        return None,{"status":"INSUFFICIENT_INNER_BASE","base":b,"trials":0}
    # Fixed finite search; no outer evaluation in objective.
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    study=optuna.create_study(direction="maximize",sampler=optuna.samplers.GridSampler(SPACE,seed=20261202))
    qualified=[]
    def objective(trial):
        p=dict(quantile=trial.suggest_categorical("quantile",SPACE["quantile"]),votes=trial.suggest_categorical("votes",SPACE["votes"]))
        a=stats(days,base,labels,scores,p)
        ok=(a["mature"]>=MIN_INNER and a["signal_days"]>=MIN_INNER and a["mature"]>=RETENTION*b["mature"]
            and a["unknown_pct"] is not None and a["unknown_pct"]<=5
            and a["precision_pct"]>b["precision_pct"] and a["adverse_pct"]<=b["adverse_pct"]
            and a["slot_mean_unknown_minus100_pct"]>b["slot_mean_unknown_minus100_pct"])
        trial.set_user_attr("eligible",bool(ok))
        if ok:qualified.append((a["slot_mean_unknown_minus100_pct"],a["mature"],-p["quantile"],-p["votes"],p))
        return a["slot_mean_unknown_minus100_pct"] if ok else -1e6
    study.optimize(objective,n_trials=9,n_jobs=1,show_progress_bar=False)
    p=max(qualified,key=lambda x:x[:4])[-1] if qualified else None
    return p,dict(status="INNER_POLICY_SELECTED" if p else "BASELINE_FALLBACK",base=b,trials=len(study.trials),
                  qualified_trials=len(qualified),selected_inner=stats(days,base,labels,scores,p))

def explain(train,q,features,model_factory):
    # Only inner-validation features, no outer labels. Aggregate SHAP magnitude.
    import shap
    sample=q.sort_values(["day","code"]).head(128)
    if sample.empty:return {"status":"NO_INNER_FEATURES"}
    x=train[list(features)].astype(float);z=sample[list(features)].astype(float)
    result={}
    for target in ("clean","adverse"):
        m=model_factory("lightgbm");m.fit(x,train[target])
        values=shap.TreeExplainer(m).shap_values(z,check_additivity=False)
        if isinstance(values,list):v=np.asarray(values[1],dtype=float)
        else:
            v=np.asarray(values,dtype=float)
            if v.ndim==3 and v.shape[-1]==2:v=v[:,:,1]
        if v.shape!=(len(z),len(features)) or not np.isfinite(v).all():raise ValueError("SHAP shape")
        result[target]={k:float(a) for k,a in zip(features,np.abs(v).mean(axis=0))}
    return dict(status="INNER_SHAP_AGGREGATE_ONLY",rows=len(z),mean_absolute_shap=result)

def run(pool,labels,days,selected,ctx,markets,*,features,fit,ready,start,step,horizon,explain_fn=None,private_trace=None):
    if days!=sorted(set(days)) or pool.duplicated(["day","code"]).any() or not set(pool.day)<=set(days):raise ValueError("calendar")
    daily={};folds=[]
    for i in range(start,len(days)-horizon,step):
        outer=days[i:min(i+step,len(days)-horizon)]
        stop=i-horizon
        inner_start=max(0,stop-INNER)
        inner=days[inner_start:stop]
        train_days=days[:max(0,inner_start-horizon)]
        train=pool[pool.day.isin(train_days)&pool.known&pool.finite]
        inner_q=pool[pool.day.isin(inner)&pool.finite].copy()
        outer_q=pool[pool.day.isin(outer)&pool.finite].copy()
        if any(days.index(d)+horizon>=inner_start for d in train.day.unique()) or any(days.index(d)+horizon>=i for d in inner):raise ValueError("embargo")
        policy={k:None for k in BASES};details={}
        inner_scores={};outer_scores={}
        shap_report={"status":"INSUFFICIENT_INNER_TRAINING"}
        if ready(train):
            inner_scores=fit_scores(train,inner_q,features,fit)
            for k in BASES:
                base={d:base_codes(d,selected,ctx,markets)[k] for d in inner}
                policy[k],details[k]=choose(inner,base,labels,inner_scores)
            if explain_fn:shap_report=explain_fn(train,inner_q)
            outer_train=pool[pool.day.isin(days[:stop])&pool.known&pool.finite]
            if ready(outer_train) and any(p is not None for p in policy.values()):
                outer_scores=fit_scores(outer_train,outer_q,features,fit)
            elif any(p is not None for p in policy.values()):
                policy={k:None for k in BASES}
        folds.append(dict(outer_start=outer[0],outer_end=outer[-1],inner_start=inner[0] if inner else None,
            inner_end=inner[-1] if inner else None,inner_train_rows=len(train),policy=policy,inner_selection=details,shap=shap_report))
        for d in outer:
            base=base_codes(d,selected,ctx,markets)
            daily[d]={}
            if private_trace is not None:
                for code in base["pro_first_up"]:
                    if passes(outer_scores,d,code,policy["pro_first_up"]):
                        market=markets[d,code]
                        if market not in ("KOSPI","KOSDAQ"):raise ValueError("market")
                        private_trace.append(dict(day=d,symbol=code+(".KS" if market=="KOSPI" else ".KQ"),
                            mode="BASELINE_FALLBACK" if policy["pro_first_up"] is None else "LEARNED_FILTER"))
            for k in BASES:
                daily[d][k]=[labels[d,c] for c in base[k]]
                daily[d][k+"_nested"]=[labels[d,c] for c in base[k] if passes(outer_scores,d,c,policy[k])]
    ds=sorted(daily)
    results={k:score([(d,daily[d][k]) for d in ds]) for b in BASES for k in (b,b+"_nested")}
    comparisons={}
    for k in BASES:
        a,b=results[k+"_nested"],results[k];pairs=[];diffs=[]
        for d in ds:
            x,y=[score([(d,daily[d][s])]) for s in (k+"_nested",k)]
            pairs.append((x["clean"],x["mature"],y["clean"],y["mature"]))
            diffs.append(x["slot_mean_unknown_minus100_pct"]-y["slot_mean_unknown_minus100_pct"])
        enough=all(v["mature"]>=30 and v["signal_days"]>=20 and v["unknown_pct"] is not None and v["unknown_pct"]<=5 for v in (a,b))
        low=paired_lower(pairs) if enough else None;slot=slot_lower(diffs) if enough else None
        comparisons[k]=dict(retained_pct=100*a["mature"]/b["mature"] if b["mature"] else None,
            precision_gain_pp=a["precision_pct"]-b["precision_pct"] if a["precision_pct"] is not None and b["precision_pct"] is not None else None,
            adverse_delta_pp=a["adverse_pct"]-b["adverse_pct"] if a["adverse_pct"] is not None and b["adverse_pct"] is not None else None,
            slot_gain_pp=a["slot_mean_unknown_minus100_pct"]-b["slot_mean_unknown_minus100_pct"],
            sample_floor_met=enough,precision_lower95_pp=low,slot_lower95_pp=slot,
            exploratory_gate=bool(enough and low is not None and low>0 and slot is not None and slot>0 and a["adverse_pct"]<=b["adverse_pct"]))
    return dict(status="NESTED_POST_REVIEW_RESEARCH",evaluated_sessions=len(ds),strategies=results,comparisons=comparisons,
        folds=folds,search_space=SPACE,inner_min_signals=MIN_INNER,min_retention=RETENTION,
        retrospective_only=True,independent_holdout=False,formal_receipt=False,orders_enabled=False,strategy_adoption="HOLD")

def self_test():
    from datetime import date,timedelta
    import pandas as pd
    ds=[(date(2024,1,1)+timedelta(days=i)).strftime("%Y%m%d") for i in range(160)]
    rows=[];labels={};sel={};ctx={};markets={}
    for d in ds:
        sel[d]={"energy":["000001","000002"],"pro":["000001","000002"]}
        ctx[d]={"KOSPI":("UP","NORMAL")}
        for j in (1,2):
            c=f"{j:06}";rows.append(dict(day=d,code=c,known=True,finite=True,x=float(j),clean=int(j==2),adverse=int(j==1)))
            labels[d,c]=dict(state="KNOWN",clean=j==2,adverse=j==1,net_pct=10. if j==2 else -9.,mae_pct=-1. if j==2 else -9.,mfe_pct=12.)
            markets[d,c]="KOSPI"
    q=pd.DataFrame(rows)
    def fit(t,n):return lambda z:z.x.to_numpy(),0,{}
    kwargs=dict(features=["x"],fit=fit,ready=lambda t:len(t)>0,start=130,step=60,horizon=5)
    r=run(q,labels,ds,sel,ctx,markets,**kwargs)
    assert r["evaluated_sessions"]==25 and r["folds"][0]["inner_end"]==ds[124]
    assert r["folds"][0]["policy"]["pro"] is None # 50% retention fails 60% floor
    assert r["strategies"]["pro_nested"]==r["strategies"]["pro"]
    changed=dict(labels)
    for d in ds[130:]:
        changed[d,"000002"]=dict(labels[d,"000002"],clean=False,net_pct=-20.,adverse=True)
    t=run(q,changed,ds,sel,ctx,markets,**kwargs)
    assert r["folds"]==t["folds"] and not r["independent_holdout"] and r["strategy_adoption"]=="HOLD"
    # Real SHAP smoke test, only synthetic feature rows.
    from research_energy_pro.self_learning import model
    x=explain(q.iloc[:240],q.iloc[240:260],["x"],model)
    assert x["status"]=="INNER_SHAP_AGGREGATE_ONLY" and set(x["mean_absolute_shap"])=={"clean","adverse"}
    print("NESTED_OPTUNA_SHAP_SYNTHETIC_OK")
if __name__=="__main__":self_test()
