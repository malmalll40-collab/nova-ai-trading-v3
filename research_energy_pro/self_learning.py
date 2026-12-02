"""NOVA Self-Learning v1: isolated, read-only, expanding-window research.
The complete history has already been reviewed. No independent holdout,
calibrated live probability, promotion, formal receipt or order capability.
"""
import argparse,hashlib,json,os
from pathlib import Path
from datetime import date,timedelta
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from lightgbm import LGBMClassifier
from xgboost import XGBClassifier
from research_energy_pro.adaptive import score
from research_energy_pro.comparison import paired_lower
from research_energy_pro.filter_policy_report import slot_lower
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.contextual_comparison import contexts
from research_energy_pro.manual_neon_outcome import bar_map

VERSION="NOVA-SELF-LEARNING-V1-20261202"
H=5; FEE=60; START=180; STEP=60; MIN_ROWS=300; MIN_CLASS=20
FEATURES=("turnover_log","atr_pct","compression","ret5","range_ratio","cmf_value","ret20",
          "market_kosdaq","trend_up","trend_down","trend_sideways","vol_high","context_known")
MODELS=("lightgbm","xgboost","random_forest")
BASES=("pro","energy","atr","five_core_matched","pro_first_up")
SEED=20261202
CONFIG={
    "lightgbm":dict(n_estimators=80,num_leaves=7,max_depth=3,min_child_samples=30,learning_rate=.05,reg_lambda=5,random_state=SEED,n_jobs=1,verbosity=-1,deterministic=True,force_col_wise=True),
    "xgboost":dict(n_estimators=80,max_depth=3,min_child_weight=10,learning_rate=.05,reg_lambda=5,random_state=SEED,n_jobs=1,tree_method="hist",eval_metric="logloss",verbosity=0),
    "random_forest":dict(n_estimators=100,max_depth=5,min_samples_leaf=30,random_state=SEED,n_jobs=1)}
def model(name):
    return {"lightgbm":LGBMClassifier,"xgboost":XGBClassifier,"random_forest":RandomForestClassifier}[name](**CONFIG[name])

def prepare(raw,top,days,selected,ctx):
    # Candidate pool fixed ex ante: all core+ATR<=4% inside daily top300,
    # plus frozen baseline picks for matched comparison (not necessarily trainable).
    pool=top.loc[top.core & top.atr_pct.le(.04)].copy()
    wanted={(d,c) for d in days for lane in BASES[:-1] for c in selected[d][lane]}
    keys=set(zip(pool.day,pool.code))|wanted
    codes=sorted({c for _,c in keys})
    mk=raw.loc[raw.ISU_CD.isin(codes),["BAS_DD","ISU_CD","market"]]
    markets={(r.BAS_DD,r.ISU_CD):r.market for r in mk.itertuples(index=False) if (r.BAS_DD,r.ISU_CD) in keys}
    labels={}
    by_code={}
    for d,c in keys:by_code.setdefault(c,[]).append(d)
    # Limit bar-map memory with 100-symbol chunks; same exact outcome evaluator.
    for i in range(0,len(codes),100):
        group=set(codes[i:i+100]); subset=raw[raw.ISU_CD.isin(group)]
        stocks={d:q.to_dict("records") for d,q in subset.groupby("BAS_DD",sort=False)}
        bars=bar_map({d:stocks.get(d,[]) for d in days},days,group)
        for c in sorted(group):
            for d in sorted(by_code[c]):labels[d,c]=outcome(d,c,days,bars,H,FEE)
    for r in pool.itertuples():
        m=markets.get((r.day,r.code),"UNKNOWN")
        t,v=ctx.get(r.day,{}).get(m,("UNKNOWN","UNKNOWN"))
        for k,val in dict(market_kosdaq=m=="KOSDAQ",trend_up=t=="UP",trend_down=t=="DOWN",
            trend_sideways=t=="SIDEWAYS",vol_high=v=="HIGH",context_known=m!="UNKNOWN" and t!="UNKNOWN" and v!="UNKNOWN").items():
            pool.loc[r.Index,k]=int(val)
    pool=pool[["day","code",*FEATURES]].sort_values(["day","code"]).reset_index(drop=True)
    pool["finite"]=np.isfinite(pool[list(FEATURES)].to_numpy(dtype=float)).all(axis=1)
    pool["known"]=[labels[d,c]["state"]=="KNOWN" for d,c in zip(pool.day,pool.code)]
    pool["clean"]=[int(labels[d,c].get("clean",False)) for d,c in zip(pool.day,pool.code)]
    pool["adverse"]=[int(labels[d,c].get("adverse",False)) for d,c in zip(pool.day,pool.code)]
    return pool,labels,markets

def fits(train,name):
    x=train[list(FEATURES)].astype(float)
    a,b=model(name),model(name)
    a.fit(x,train.clean);b.fit(x,train.adverse)
    def scores(q):
        x=q[list(FEATURES)].astype(float)
        return a.predict_proba(x)[:,1]-b.predict_proba(x)[:,1]
    # Fixed TRAIN-only score quantile, not a live probability or test-tuned threshold.
    threshold=float(max(0,np.quantile(scores(train),.9)))
    def importance(m):
        v=np.asarray(m.feature_importances_,dtype=float);s=v.sum()
        return {k:float(x/s) if s else 0. for k,x in zip(FEATURES,v)}
    return scores,threshold,dict(clean=importance(a),adverse=importance(b))

def training_ready(train):
    return len(train)>=MIN_ROWS and all(min(int(train[k].sum()),len(train)-int(train[k].sum()))>=MIN_CLASS for k in ("clean","adverse"))

def walk(pool,labels,days,selected,ctx,markets,*,fit=fits,start=START,step=STEP):
    if days!=sorted(set(days)) or pool.duplicated(["day","code"]).any() or not set(pool.day)<=set(days):
        raise ValueError("calendar/duplicate candidate")
    daily={};folds=[]
    for i in range(start,len(days)-H,step):
        test_days=days[i:min(i+step,len(days)-H)]
        # The fifth close must be strictly earlier than first prediction day.
        train_days=days[:max(0,i-H)]
        train=pool[pool.day.isin(train_days)&pool.known&pool.finite]
        if any(days.index(d)+H>=i for d in train.day.unique()):raise ValueError("embargo")
        fold=dict(test_start=test_days[0],test_end=test_days[-1],train_latest_signal=train_days[-1] if train_days else None,
                  latest_permitted_exit=days[i-1],train_rows=len(train),clean=int(train.clean.sum()),adverse=int(train.adverse.sum()),
                  training_digest=hashlib.sha256(train[["day","code",*FEATURES,"clean","adverse"]].to_csv(index=False,float_format="%.17g").encode()).hexdigest(),
                  models={})
        for d in test_days:
            picks=selected[d];pro=picks["pro"]
            daily[d]={k:[labels[d,c] for c in picks[k]] for k in BASES[:-1]}
            daily[d]["pro_first_up"]=[labels[d,c] for c in pro[:1] if ctx.get(d,{}).get(markets.get((d,c)),("UNKNOWN","UNKNOWN"))[0]=="UP"]
            daily[d].update({k:[] for k in MODELS})
        q=pool[pool.day.isin(test_days)&pool.finite].copy()
        # q includes unresolved labels, but model sees FEATURE columns only.
        for name in MODELS:
            if not training_ready(train):
                fold["models"][name]={"status":"INSUFFICIENT_TRAINING"};continue
            fn,threshold,importance=fit(train,name)
            fold["models"][name]=dict(status="TRAINED",threshold=threshold,importance=importance)
            if q.empty:continue
            values=np.asarray(fn(q[list(FEATURES)]),dtype=float)
            if values.shape!=(len(q),) or not np.isfinite(values).all():raise ValueError("invalid score")
            ranked=q[["day","code"]].assign(value=values)
            ranked=ranked[ranked.value.ge(threshold)].sort_values(["day","value","code"],ascending=[True,False,True]).groupby("day").head(2)
            for d,g in ranked.groupby("day"):
                daily[d][name]=[labels[d,c] for c in g.code]
        folds.append(fold)
    ds=sorted(daily)
    stats={k:score([(d,daily[d][k]) for d in ds]) for k in (*BASES,*MODELS)}
    comparisons={}
    for name in MODELS:
        comparisons[name]={}
        for base in ("pro","energy","pro_first_up"):
            a,b=stats[name],stats[base];pairs=[];diffs=[]
            for d in ds:
                x,y=[score([(d,daily[d][k])]) for k in (name,base)]
                pairs.append((x["clean"],x["mature"],y["clean"],y["mature"]))
                diffs.append(x["slot_mean_unknown_minus100_pct"]-y["slot_mean_unknown_minus100_pct"])
            enough=all(v["mature"]>=30 and v["signal_days"]>=20 and v["unknown_pct"] is not None and v["unknown_pct"]<=5 for v in (a,b))
            def delta(k):return a[k]-b[k] if a[k] is not None and b[k] is not None else None
            comparisons[name][base]=dict(sample_floor_met=enough,precision_gain_pp=delta("precision_pct"),adverse_delta_pp=delta("adverse_pct"),
                slot_gain_pp=delta("slot_mean_unknown_minus100_pct"),precision_lower95_pp=paired_lower(pairs) if enough else None,
                slot_lower95_pp=slot_lower(diffs) if enough else None)
    return dict(version=VERSION,status="SELF_LEARNING_RETROSPECTIVE_ONLY",features=list(FEATURES),model_config=CONFIG,
                horizon=H,fee_bps_per_side=FEE,train_start_sessions=start,fold_step=step,folds=folds,
                evaluated_sessions=len(ds),candidate_rows=len(pool),known_candidate_rows=int(pool.known.sum()),
                finite_candidate_rows=int(pool.finite.sum()),strategies=stats,comparisons=comparisons,
                retrospective_only=True,independent_holdout=False,calibrated_probability=False,
                formal_receipt=False,orders_enabled=False,strategy_adoption="HOLD",
                note="Expanding training, strict fifth-close embargo, fixed models and thresholds, no live selection. Feature importance is model-specific not causal. Same two-slot opportunity denominator, not portfolio return.")

def run(dsn,private_trace=None):
    from research_energy_pro.historical_replay import load,top_pools,selections,PARITY,LANES
    raw,ix,days=load(dsn)
    top,eligible=top_pools(raw,ix,days)
    selected=selections(top,days)
    actual=dict(raw_rows=len(raw),sessions=len(days),eligible=eligible,top300=len(top))
    for k in ("atr","energy","pro","exploratory_pair","missing_pro_features"):
        actual[k]=sum(len(x[k]) for x in selected.values())
    if actual!=PARITY:raise ValueError("historical parity")
    eval_days=days[144:]
    ctx={d:contexts(ix,days,d) for d in eval_days}
    pool,labels,markets=prepare(raw,top[top.day.isin(eval_days)],days,selected,ctx)
    report=walk(pool,labels,eval_days,selected,ctx,markets)
    from research_energy_pro.hybrid_learning import compare as hybrid_compare
    hybrid=hybrid_compare(pool,labels,eval_days,selected,ctx,markets,features=FEATURES,fit=fits,ready=training_ready,start=START,step=STEP,horizon=H)
    from research_energy_pro.nested_learning import run as nested_run, explain
    nested=nested_run(pool,labels,eval_days,selected,ctx,markets,features=FEATURES,fit=fits,ready=training_ready,start=START,step=STEP,horizon=H,explain_fn=lambda t,q:explain(t,q,FEATURES,model),private_trace=private_trace)
    return dict(report,parity=actual,archive_cutoff=days[-1],data_scope="REVIEWED_FIXED_ARCHIVE",hybrid_veto=hybrid,nested_v3=nested)

def self_test():
    ds=[(date(2025,1,1)+timedelta(days=i)).strftime("%Y%m%d") for i in range(26)]
    rows=[];labels={};sel={};ctx={};markets={}
    for i,d in enumerate(ds):
        sel[d]={k:["000001"] for k in BASES[:-1]};ctx[d]={"KOSPI":("UP","NORMAL")}
        for j in range(40):
            c=f"{j+1:06}";good=j%2==0
            rows.append(dict(day=d,code=c,finite=True,known=True,clean=int(good),adverse=int(not good),**{k:float(j%4) for k in FEATURES}))
            labels[d,c]=dict(state="KNOWN",clean=good,adverse=not good,net_pct=4. if good else -6.,mae_pct=-1. if good else -7.,mfe_pct=5.)
            markets[d,c]="KOSPI"
    q=pd.DataFrame(rows);seen=[]
    def fake(train,name):
        seen.append((train.day.max(),name))
        return lambda frame:np.ones(len(frame)),.5,{}
    x=walk(q,labels,ds,sel,ctx,markets,fit=fake,start=15,step=3)
    assert x["folds"][0]["train_latest_signal"]==ds[9] and seen[0][0]==ds[9]
    assert x["evaluated_sessions"]==6 and x["strategies"]["lightgbm"]["mature"]==12
    assert not x["independent_holdout"] and x["strategy_adoption"]=="HOLD"
    # Mutating future labels must not alter first fold training digest or threshold.
    changed=q.copy();changed.loc[changed.day.ge(ds[15]),"clean"]=0
    y=walk(changed,labels,ds,sel,ctx,markets,fit=fake,start=15,step=3)
    assert x["folds"][0]==y["folds"][0]
    for name in MODELS:
        fn,t,importance=fits(q[q.day.isin(ds[:10])],name)
        assert np.isfinite(fn(q.iloc[:5])).all() and np.isfinite(t) and set(importance["clean"])==set(FEATURES)
    print("SELF_LEARNING_SYNTHETIC_OK; real model fits, strict embargo, no adoption")

def main():
    a=argparse.ArgumentParser();a.add_argument("--self-test",action="store_true");a.add_argument("--publish-private-history",action="store_true");a.add_argument("--output",default="self-learning-report.json");args=a.parse_args()
    if args.self_test:self_test();return
    try:
        dsn=os.environ["NOVA_VOLUME_RESEARCH_DSN"]
        trace=[] if args.publish_private_history else None
        r=run(dsn,trace)
        if args.publish_private_history:
            from research_energy_pro.parallel_registry import publish_history
            publish_history(dsn,r,trace)
        body=json.dumps(r,sort_keys=True,allow_nan=False)
        Path(args.output).write_text(body,encoding="utf-8")
        print(json.dumps(dict(r,report_sha256=hashlib.sha256(body.encode()).hexdigest()),allow_nan=False))
    except Exception as e:
        print("SELF_LEARNING_BLOCKED:",type(e).__name__)
        raise SystemExit(1) from None
if __name__=="__main__":main()
