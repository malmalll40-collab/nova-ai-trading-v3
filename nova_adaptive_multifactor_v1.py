"""Read-only adaptive-factor research, not a production predictor or strategy.

Fixed 729-session archive cohort; all features are known at signal close
(or earlier for index context). Five-session outcomes mature strictly before
the next walk-forward training block. No provider calls, database writes,
new credentials, live signal registration, or prospective proof.
"""
import argparse
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path
import numpy as np
import pandas as pd

MARKETS=("KOSPI","KOSDAQ")
FEATURES=("ret5","ret20","ret60","ema_gap","rsi","volume_log",
          "atr_ratio","close_location","index_ret20","index_vol20","relative20")
ARMS=("momentum20","pooled_ridge","regime_ridge","regime_symbol_shrink")
HORIZON=5
HOLDOUT=180
BLOCK=20
LOOKBACK=120
BASE_COST=30
STRESS_COST=50
PENALTY=-100.
SAFE=dict(research_only=True,signal_authorized=False,ranking_authorized=False,
          orders_enabled=False,db_write=False,provider_calls=0,auto_apply=False,
          independent_holdout_verified=False,portfolio_simulation=False,
          calibrated_probability_verified=False,adjusted_prices_verified=False,
          point_in_time_universe_verified=False,raw_symbols_exported=False)
POLICY=dict(version="ADAPTIVE_MULTIFACTOR_V1",features=list(FEATURES),
    arms=list(ARMS),horizon=HORIZON,holdout_sessions=HOLDOUT,block=BLOCK,
    lookback=LOOKBACK,base_cost_bps_side=BASE_COST,stress_cost_bps_side=STRESS_COST,
    min_train_rows=500,min_train_days=60,min_regime_rows=200,min_regime_days=20,
    ridge=100.,symbol_shrink=60.,symbol_offset_cap_pct=3.,train_return_clip_pct=30.,
    top_per_market_day=1,unknown_sensitivity_pct=PENALTY,
    source="PINNED_KRX_729_SESSION_400_PER_MARKET_AND_INDEX_SEED",
    turnover_filter="PRIOR20_CLOSE_TIMES_VOLUME_MEDIAN_GE_100M_PROXY",
    context="PRIOR_INDEX_20_SESSION_RETURN_AND_VOLATILITY",
    unavailable_factors=["fx","news_sentiment","filings","fundamentals","rates","investor_flow"],
    comparison="SAME_ELIGIBILITY_AND_DAY_MOMENTUM_BASELINE_NOT_LIVE_NOVA_PARITY",
    **SAFE)


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def digest(q):
    return hashlib.sha256(json.dumps(q,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def build_panel(frames,index,days):
    from nova_atr_reversal_research import segments
    need(days==sorted(set(days)) and len(days)>=HORIZON+61,"CALENDAR")
    need(set(frames)==set(index)==set(MARKETS),"MARKETS")
    parts=[]
    for market in MARKETS:
        need(set(index[market])==set(days),"INDEX_COVERAGE")
        ix=pd.Series(index[market],index=days,dtype=float)
        need(np.isfinite(ix).all() and ix.gt(0).all(),"INDEX_VALUES")
        prior=ix.shift(1)
        ir=prior/prior.shift(20)-1
        iv=prior.pct_change(fill_method=None).rolling(20).std(ddof=0)
        regimes=pd.Series(np.select([ir.isna()|iv.isna(),iv.gt(.04),ir.gt(.03),ir.lt(-.03)],
                        ["U","V","A","D"],default="S"),index=days)
        frame=frames[market]
        need(not frame.empty and frame.day.isin(days).all() and not frame.duplicated(["day","code"]).any(),"STOCK_IDENTITY")
        for g in segments(frame,days):
            if len(g)<61:
                continue
            c,o,h,l,v=(g[k].astype(float) for k in ("close","open","high","low","vol"))
            change=c.diff()
            u=change.clip(lower=0).ewm(alpha=1/14,adjust=False).mean()
            loss=(-change.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean()
            rsi=(100-100/(1+u/loss.replace(0,np.nan))).where(loss.ne(0),np.where(u.gt(0),100,50))
            atr=pd.concat([h-l,(h-c.shift()).abs(),(l-c.shift()).abs()],axis=1).max(axis=1).rolling(14).mean()
            q=g[["day","seq","code"]].copy()
            q["market"]=market
            q["regime"]=q.day.map(regimes)
            q["ret5"]=c/c.shift(5)-1
            q["ret20"]=c/c.shift(20)-1
            q["ret60"]=c/c.shift(60)-1
            q["ema_gap"]=c/c.ewm(span=20,adjust=False).mean()-1
            q["rsi"]=rsi/100
            q["volume_log"]=np.log(v/v.shift().rolling(20).mean())
            q["atr_ratio"]=atr/c
            q["close_location"]=(c-l)/(h-l).replace(0,np.nan)
            q["index_ret20"]=q.day.map(ir)
            q["index_vol20"]=q.day.map(iv)
            q["relative20"]=q.ret20-q.index_ret20
            # Segment continuity forbids filling across gaps/splits/halts.
            # Keep an eligible signal even when its subsequent outcome is missing.
            entry=o.shift(-1)
            exit_=c.shift(-HORIZON)
            q["net"]=100*(exit_*(1-BASE_COST/10000)/(entry*(1+BASE_COST/10000))-1)
            q["stress"]=100*(exit_*(1-STRESS_COST/10000)/(entry*(1+STRESS_COST/10000))-1)
            eligible=(np.isfinite(q[list(FEATURES)]).all(axis=1)&q.regime.ne("U")
                      &q.atr_ratio.between(.003,.10)&(c*v).shift().rolling(20).median().ge(100_000_000))
            parts.append(q.loc[eligible])
    need(bool(parts),"NO_FEATURES")
    result=pd.concat(parts,ignore_index=True)
    need(not result.empty and not result.duplicated(["market","day","code"]).any(),"FEATURE_IDENTITY")
    return result


def training(rows,start):
    # Strictly earlier maturity, not merely earlier signal date.
    return rows.loc[(rows.seq>=start-HORIZON-LOOKBACK)&(rows.seq+HORIZON<start)
                    &np.isfinite(rows.net)&np.isfinite(rows.stress)]


def fit(rows,min_rows,min_days):
    if len(rows)<min_rows or rows.seq.nunique()<min_days:
        return None
    x=rows[list(FEATURES)].to_numpy(float)
    y=rows.net.to_numpy(float)
    need(np.isfinite(x).all() and np.isfinite(y).all(),"TRAIN_VALUES")
    center=x.mean(axis=0)
    scale=x.std(axis=0)
    scale=np.where(scale<1e-8,1.,scale)
    z=np.clip((x-center)/scale,-5,5)
    target=np.clip(y,-30,30)
    positive=(y>0).astype(float)
    intercept=float(target.mean())
    prior=float(positive.mean())
    # A regularized return head and a bounded linear probability estimate.
    # Neither is a calibrated live prediction.
    gram=z.T@z+100*np.eye(z.shape[1])
    beta=np.linalg.solve(gram,z.T@(target-intercept))
    prob=np.linalg.solve(gram,z.T@(positive-prior))
    residual=target-(intercept+z@beta)
    offsets=pd.DataFrame(dict(code=rows.code.to_numpy(),residual=residual)).groupby("code").residual.agg(["sum","count"])
    shrink=(offsets["sum"]/(offsets["count"]+60)).clip(-3,3)
    return dict(center=center,scale=scale,beta=beta,prob=prob,intercept=intercept,
                prior=prior,offset=shrink.to_dict(),train_rows=len(rows),train_days=int(rows.seq.nunique()))


def predict(model,rows,*,symbol=False):
    z=np.clip((rows[list(FEATURES)].to_numpy(float)-model["center"])/model["scale"],-5,5)
    exp=model["intercept"]+z@model["beta"]
    if symbol:
        exp=exp+rows.code.map(model["offset"]).fillna(0).to_numpy(float)
    p=np.clip(model["prior"]+z@model["prob"],.01,.99)
    return exp,p


def metrics(rows):
    n=len(rows)
    k=rows.loc[np.isfinite(rows.net)&np.isfinite(rows.stress)]
    known=len(k)
    p=k.loc[np.isfinite(k.prob)]
    return dict(selected=n,known=known,unknown=n-known,
                coverage_pct=100*known/n if n else None,
                win_pct=100*float(k.net.gt(0).mean()) if known else None,
                mean_net_pct=float(k.net.mean()) if known else None,
                mean_stress_pct=float(k.stress.mean()) if known else None,
                unknown_penalized_stress_pct=(float(k.stress.sum())+PENALTY*(n-known))/n if n else None,
                worst_net_pct=float(k.net.min()) if known else None,
                brier=float(np.mean((p.prob-p.net.gt(0).astype(float))**2)) if len(p) else None)


def evaluate(rows,days):
    need(days==sorted(set(days)) and len(days)>=HOLDOUT+LOOKBACK+HORIZON+61,"HISTORY_TOO_SHORT")
    need(set(rows.market)<=set(MARKETS) and set(rows.regime)<=set("ADSV"),"ROW_SCOPE")
    need(rows.day.isin(days).all() and rows.seq.eq(rows.day.map(dict(zip(days,range(len(days)))))).all(),"ROW_DATES")
    need(not rows.duplicated(["market","day","code"]).any(),"ROW_DUPLICATES")
    need(np.isfinite(rows[list(FEATURES)]).all().all(),"FEATURE_VALUES")
    first=len(days)-HORIZON-HOLDOUT
    stop=len(days)-HORIZON
    picks=[]
    fit_meta=[]
    withheld=0
    for start in range(first,stop,BLOCK):
        end=min(start+BLOCK,stop)
        for market in MARKETS:
            m=rows.loc[rows.market.eq(market)]
            train=training(m,start)
            pooled=fit(train,500,60)
            test=m.loc[m.seq.between(start,end-1)].copy()
            if pooled is None or test.empty:
                withheld+=end-start
                continue
            test["pooled_ridge"],test["pooled_prob"]=predict(pooled,test)
            test["regime_ridge"]=test.pooled_ridge
            test["regime_prob"]=test.pooled_prob
            test["regime_symbol_shrink"],_=predict(pooled,test,symbol=True)
            fit_meta.append(dict(market=market,block_start=days[start],
                                 regime="ALL",rows=pooled["train_rows"],days=pooled["train_days"],
                                 standardized_return_weights=dict(zip(FEATURES,map(float,pooled["beta"])))))
            for regime in ("A","D","S","V"):
                sub=test.regime.eq(regime)
                if not sub.any():
                    continue
                model=fit(train.loc[train.regime.eq(regime)],200,20)
                if model is None:
                    continue
                r=test.loc[sub]
                test.loc[sub,"regime_ridge"],test.loc[sub,"regime_prob"]=predict(model,r)
                test.loc[sub,"regime_symbol_shrink"],_=predict(model,r,symbol=True)
                fit_meta.append(dict(market=market,block_start=days[start],regime=regime,
                                     rows=model["train_rows"],days=model["train_days"],
                                     standardized_return_weights=dict(zip(FEATURES,map(float,model["beta"])))))
            test["momentum20"]=test.ret20
            for arm in ARMS:
                prob={"momentum20":None,"pooled_ridge":"pooled_prob",
                      "regime_ridge":"regime_prob","regime_symbol_shrink":"regime_prob"}[arm]
                chosen=test.sort_values(["day",arm,"code"],ascending=[True,False,True],kind="mergesort").drop_duplicates("day")
                chosen=chosen[["market","day","regime","net","stress"]].copy()
                chosen["prob"]=np.nan if prob is None else test.loc[chosen.index,prob].to_numpy()
                chosen["arm"]=arm
                picks.append(chosen)
    if not picks:
        return dict(SAFE,state="INSUFFICIENT_TRAINING",policy_sha256=digest(POLICY),withheld_market_days=withheld)
    selected=pd.concat(picks,ignore_index=True)
    common=selected.groupby(["market","day"]).arm.nunique()
    need(common.eq(len(ARMS)).all(),"UNMATCHED_SELECTION")
    summaries={}
    for market in ("ALL",*MARKETS):
        for regime in ("ALL","A","D","S","V"):
            q=selected
            if market!="ALL":q=q.loc[q.market.eq(market)]
            if regime!="ALL":q=q.loc[q.regime.eq(regime)]
            summaries[market+"/"+regime]={arm:metrics(q.loc[q.arm.eq(arm)]) for arm in ARMS}
    return dict(SAFE,state="HISTORICAL_EXPLORATORY_ONLY",policy_sha256=digest(POLICY),
                policy=POLICY,source_sessions=len(days),first=days[0],last=days[-1],
                evaluation_first=days[first],evaluation_last=days[stop-1],
                eligible_rows=len(rows),matched_market_days=len(common),
                withheld_market_days=withheld,results=summaries,training_weights=fit_meta,
                native_nova_comparison_verified=False,external_factors_verified=False,
                historical_reuse=True,approval="HOLD")


def run_archive(dsn):
    import psycopg
    from nova_atr_history_restore import restore,begin_read_only_snapshot
    from nova_atr_down_index_source import read_seed,SEED_SHA
    from nova_atr_forward_contract import PANEL_SHA,STOCK_SHA,verify_panel
    need(bool(dsn),"SOURCE_CONFIG_MISSING")
    with tempfile.TemporaryDirectory(prefix="nova-multifactor-") as tmp:
        root=Path(tmp)/"members"
        root.mkdir(mode=0o700)
        frames,days,chosen=restore(dsn,root)
        need(len(days)==729,"ARCHIVE_SCOPE")
        for market in MARKETS:
            verify_panel(market,chosen[market])
        with psycopg.connect(dsn,connect_timeout=8) as db:
            begin_read_only_snapshot(db)
            db.execute("SET LOCAL statement_timeout='20s'")
            ix=read_seed(db,days)
        result=evaluate(build_panel(frames,ix,days),days)
    return dict(result,source_stock_sha256=STOCK_SHA,source_index_sha256=SEED_SHA,
                panel_sha256=PANEL_SHA,panel_members={m:len(chosen[m]) for m in MARKETS})


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    try:
        os.umask(0o077)
        result=run_archive(os.getenv("NOVA_ATR_SOURCE_READ_DSN",""))
        args.output.write_text(json.dumps(result,allow_nan=False,indent=2),encoding="utf-8")
        print(json.dumps({k:result[k] for k in ("state","source_sessions","matched_market_days","withheld_market_days","policy_sha256") if k in result},allow_nan=False))
        if result["state"]!="HISTORICAL_EXPLORATORY_ONLY":raise SystemExit(1)
    except Exception as exc:
        print(json.dumps(dict(SAFE,state="MULTIFACTOR_RESEARCH_BLOCKED",error_type=type(exc).__name__)))
        raise SystemExit(1) from None
