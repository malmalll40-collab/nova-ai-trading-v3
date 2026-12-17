"""Isolated V2 historical diagnostics; never a live trading policy."""
import argparse
import json
import os
import tempfile
from pathlib import Path
import numpy as np
import pandas as pd
import nova_adaptive_multifactor_v1 as v1

ARMS=("momentum20","pooled_forced","pooled_gate","regime_symbol_gate","cash")
# Fixed exploratory choices after viewing V1; not independent holdout.
POLICY=dict(version="ADAPTIVE_MULTIFACTOR_V2_ABSTENTION",
            min_stress_prediction_pct=0.5,min_probability_proxy=0.55,
            max_atr_ratio=0.05,arms=list(ARMS),
            missing_outcome_stress_pct=-100.,cash_return_pct=0.,
            source_policy_sha256=v1.digest(v1.POLICY),historical_reuse=True,
            **v1.SAFE)

def stress_prediction(net):
    # Exact affine conversion between V1 round-trip cost assumptions.
    factor=((1-v1.STRESS_COST/10000)/(1+v1.STRESS_COST/10000))/((1-v1.BASE_COST/10000)/(1+v1.BASE_COST/10000))
    return (100+net)*factor-100

def choose(q,score,prob=None):
    if prob is not None:
        q=q.loc[(stress_prediction(q[score])>=POLICY["min_stress_prediction_pct"])&
                (q[prob]>=POLICY["min_probability_proxy"])&
                (q.atr_ratio<=POLICY["max_atr_ratio"])]
    if q.empty:
        return None
    return q.sort_values([score,"code"],ascending=[False,True],kind="mergesort").iloc[0]

def summarize(records):
    n=len(records)
    traded=[x for x in records if x is not None]
    known=[x for x in traded if np.isfinite(x[0]) and np.isfinite(x[1])]
    unknown=len(traded)-len(known)
    stress=sum(x[1] for x in known)
    return dict(opportunities=n,trades=len(traded),cash_days=n-len(traded),
        known=len(known),unknown=unknown,
        trade_rate_pct=100*len(traded)/n if n else None,
        win_pct=100*sum(x[0]>0 for x in known)/len(known) if known else None,
        mean_net_per_known_trade_pct=float(np.mean([x[0] for x in known])) if known else None,
        mean_stress_per_known_trade_pct=float(np.mean([x[1] for x in known])) if known else None,
        penalized_stress_per_opportunity_pct=float((stress-100*unknown)/n) if n else None)

def evaluate(rows,days):
    v1.need(days==sorted(set(days)) and len(days)>=v1.HOLDOUT+v1.LOOKBACK+v1.HORIZON+61,"HISTORY_TOO_SHORT")
    v1.need(set(rows.market)<=set(v1.MARKETS) and set(rows.regime)<=set("ADSV"),"ROW_SCOPE")
    v1.need(rows.day.isin(days).all() and rows.seq.eq(rows.day.map(dict(zip(days,range(len(days)))))).all(),"ROW_DATES")
    v1.need(not rows.duplicated(["market","day","code"]).any(),"ROW_DUPLICATES")
    v1.need(np.isfinite(rows[list(v1.FEATURES)]).all().all(),"FEATURE_VALUES")
    first=len(days)-v1.HORIZON-v1.HOLDOUT
    stop=len(days)-v1.HORIZON
    results={}
    missing=0
    for start in range(first,stop,v1.BLOCK):
        end=min(start+v1.BLOCK,stop)
        for market in v1.MARKETS:
            m=rows.loc[rows.market.eq(market)]
            train=v1.training(m,start)
            model=v1.fit(train,500,60)
            test=m.loc[m.seq.between(start,end-1)].copy()
            if model is None:
                missing+=end-start
                continue
            if test.empty:
                missing+=end-start
                continue
            test["pooled"],test["prob"]=v1.predict(model,test)
            test["symbol"],_=v1.predict(model,test,symbol=True)
            test["symbol_prob"]=test.prob
            for regime in "ADSV":
                sub=test.regime.eq(regime)
                if not sub.any():
                    continue
                rm=v1.fit(train.loc[train.regime.eq(regime)],200,20)
                if rm is not None:
                    test.loc[sub,"symbol"],test.loc[sub,"symbol_prob"]=v1.predict(rm,test.loc[sub],symbol=True)
            missing+=end-start-test.day.nunique()
            for _,q in test.groupby("day",sort=True):
                v1.need(q.regime.nunique()==1,"REGIME_IDENTITY")
                picks=(choose(q,"ret20"),choose(q,"pooled"),choose(q,"pooled","prob"),choose(q,"symbol","symbol_prob"),None)
                for scope in ("ALL/ALL",market+"/ALL","ALL/"+q.regime.iloc[0],market+"/"+q.regime.iloc[0]):
                    dest=results.setdefault(scope,{a:[] for a in ARMS})
                    for arm,pick in zip(ARMS,picks):
                        dest[arm].append(None if pick is None else (float(pick.net),float(pick.stress)))
    v1.need(bool(results),"NO_MATCHED_OPPORTUNITIES")
    return dict(v1.SAFE,state="HISTORICAL_EXPLORATORY_ONLY",approval="HOLD",
        policy=POLICY,policy_sha256=v1.digest(POLICY),source_sessions=len(days),
        withheld_market_days=int(missing),evaluation_first=days[first],evaluation_last=days[stop-1],
        native_nova_comparison_verified=False,results={scope:{a:summarize(x) for a,x in vals.items()} for scope,vals in results.items()})

def run_archive(dsn):
    import psycopg
    from nova_atr_history_restore import restore,begin_read_only_snapshot
    from nova_atr_down_index_source import read_seed,SEED_SHA
    from nova_atr_forward_contract import PANEL_SHA,STOCK_SHA,verify_panel
    v1.need(bool(dsn),"SOURCE_CONFIG_MISSING")
    with tempfile.TemporaryDirectory(prefix="nova-multifactor-v2-") as tmp:
        root=Path(tmp)/"members"
        root.mkdir(mode=0o700)
        frames,days,chosen=restore(dsn,root)
        v1.need(len(days)==729,"ARCHIVE_SCOPE")
        for market in v1.MARKETS:
            verify_panel(market,chosen[market])
        with psycopg.connect(dsn,connect_timeout=8) as db:
            begin_read_only_snapshot(db)
            db.execute("SET LOCAL statement_timeout='20s'")
            ix=read_seed(db,days)
        result=evaluate(v1.build_panel(frames,ix,days),days)
    return dict(result,source_stock_sha256=STOCK_SHA,source_index_sha256=SEED_SHA,panel_sha256=PANEL_SHA)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    try:
        os.umask(0o077)
        result=run_archive(os.getenv("NOVA_ATR_SOURCE_READ_DSN",""))
        a.output.write_text(json.dumps(result,allow_nan=False,indent=2),encoding="utf-8")
        print(json.dumps(dict(state=result["state"],results=result["results"]["ALL/ALL"]),allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(v1.SAFE,state="MULTIFACTOR_V2_BLOCKED",error_type=type(exc).__name__)))
        raise SystemExit(1) from None
