"""V3: causal historical gating of V2 strategies. Research only."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import numpy as np
import pandas as pd
import nova_adaptive_multifactor_v1 as v1
import nova_adaptive_multifactor_v2 as v2

CANDIDATES=("pooled_gate","regime_symbol_gate")
ARMS=("pooled_gate","regime_symbol_gate","causal_gate","cash")
CALIBRATION=120
POLICY=dict(version="ADAPTIVE_MULTIFACTOR_V3_CAUSAL_GATE",
    calibration_sessions=CALIBRATION,min_prior_opportunities=25,
    min_prior_trades=12,min_positive_blocks=3,block_sessions=20,
    require_zero_unknown=True,require_positive_stress_per_opportunity=True,
    source_policy_sha256=v1.digest(v2.POLICY),historical_reuse=True,
    **v1.SAFE)

def gate_diagnostics(history,start):
    """Aggregate-only diagnostics of unchanged V3 rules, using matured labels."""
    report={}
    for arm in CANDIDATES:
        prior=[(seq,x) for seq,x in history.get(arm,[])
            if start-v1.HORIZON-CALIBRATION<=seq and seq+v1.HORIZON<start]
        stats=v2.summarize([x for _,x in prior])
        score=stats["penalized_stress_per_opportunity_pct"]
        blocks={}
        for seq,x in prior:
            blocks.setdefault(seq//20,[]).append(x)
        positive=sum(v2.summarize(x)["penalized_stress_per_opportunity_pct"]>0
                     for x in blocks.values())
        checks=dict(INSUFFICIENT_OPPORTUNITIES=stats["opportunities"]<25,
                    INSUFFICIENT_KNOWN_TRADES=stats["known"]<12,
                    UNKNOWN_OUTCOME=stats["unknown"]>0,
                    NONPOSITIVE_STRESS=score is None or score<=0,
                    INSUFFICIENT_POSITIVE_BLOCKS=positive<3)
        failures=[key for key,failed in checks.items() if failed]
        report[arm]=dict(opportunities=stats["opportunities"],known=stats["known"],
            unknown=stats["unknown"],stress_per_opportunity_pct=score,
            positive_blocks=positive,failures=failures,
            first_failure=failures[0] if failures else "PASS")
    return report

def decision(history,start):
    report=gate_diagnostics(history,start)
    scores={arm:x["stress_per_opportunity_pct"] for arm,x in report.items() if not x["failures"]}
    return min(scores,key=lambda a:(-scores[a],a)) if scores else "cash"

def accumulate_diagnostics(dest,report,opportunities):
    """One check per active market/regime/block; weight separately by dates."""
    for arm,x in report.items():
        q=dest.setdefault(arm,dict(active_blocks=0,opportunities=0,first_failure_blocks={},
                                  first_failure_opportunities={},all_failure_blocks={}))
        q["active_blocks"]+=1
        q["opportunities"]+=opportunities
        reason=x["first_failure"]
        for name,weight in (("first_failure_blocks",1),("first_failure_opportunities",opportunities)):
            d=q[name]
            d[reason]=d.get(reason,0)+weight
        for reason in x["failures"]:
            d=q["all_failure_blocks"]
            d[reason]=d.get(reason,0)+1


def outcome(pick):
    return None if pick is None else (float(pick.net),float(pick.stress))

def evaluate(rows,days):
    first=len(days)-v1.HORIZON-v1.HOLDOUT
    stop=len(days)-v1.HORIZON
    v1.need(days==sorted(set(days)) and first-CALIBRATION>=v1.LOOKBACK+v1.HORIZON+61,"HISTORY_TOO_SHORT")
    v1.need(set(rows.market)<=set(v1.MARKETS) and set(rows.regime)<=set("ADSV"),"ROW_SCOPE")
    v1.need(rows.day.isin(days).all() and rows.seq.eq(rows.day.map(dict(zip(days,range(len(days)))))).all(),"ROW_DATES")
    v1.need(not rows.duplicated(["market","day","code"]).any(),"ROW_DUPLICATES")
    v1.need(np.isfinite(rows[list(v1.FEATURES)]).all().all(),"FEATURE_VALUES")
    history={}
    results={}
    selections={}
    diagnostics={}
    missing=0
    for start in range(first-CALIBRATION,stop,v1.BLOCK):
        end=min(start+v1.BLOCK,stop)
        for market in v1.MARKETS:
            m=rows.loc[rows.market.eq(market)]
            train=v1.training(m,start)
            model=v1.fit(train,500,60)
            test=m.loc[m.seq.between(start,end-1)].copy()
            if model is None or test.empty:
                if start>=first: missing+=end-start
                continue
            test["pooled"],test["prob"]=v1.predict(model,test)
            test["symbol"],_=v1.predict(model,test,symbol=True)
            test["symbol_prob"]=test.prob
            policies={}
            for regime in "ADSV":
                key=(market,regime)
                policies[regime]=decision(history.get(key,{}),start)
                sub=test.regime.eq(regime)
                if not sub.any(): continue
                if start>=first:
                    report=gate_diagnostics(history.get(key,{}),start)
                    n=int(test.loc[sub,"day"].nunique())
                    for scope in ("ALL/ALL",market+"/ALL","ALL/"+regime,market+"/"+regime):
                        accumulate_diagnostics(diagnostics.setdefault(scope,{}),report,n)
                rm=v1.fit(train.loc[train.regime.eq(regime)],200,20)
                if rm is not None:
                    test.loc[sub,"symbol"],test.loc[sub,"symbol_prob"]=v1.predict(rm,test.loc[sub],symbol=True)
            if start>=first: missing+=end-start-test.day.nunique()
            for _,q in test.groupby("day",sort=True):
                v1.need(q.regime.nunique()==1 and q.seq.nunique()==1,"REGIME_IDENTITY")
                regime=q.regime.iloc[0]
                seq=int(q.seq.iloc[0])
                picks=dict(pooled_gate=outcome(v2.choose(q,"pooled","prob")),
                           regime_symbol_gate=outcome(v2.choose(q,"symbol","symbol_prob")))
                h=history.setdefault((market,regime),{a:[] for a in CANDIDATES})
                for a,x in picks.items(): h[a].append((seq,x))
                if start<first: continue
                policy=policies[regime]
                picks["cash"]=None
                picks["causal_gate"]=picks[policy]
                for scope in ("ALL/ALL",market+"/ALL","ALL/"+regime,market+"/"+regime):
                    dest=results.setdefault(scope,{a:[] for a in ARMS})
                    counts=selections.setdefault(scope,{a:0 for a in (*CANDIDATES,"cash")})
                    counts[policy]+=1
                    for a,x in picks.items(): dest[a].append(x)
    v1.need(bool(results),"NO_MATCHED_OPPORTUNITIES")
    return dict(v1.SAFE,state="HISTORICAL_EXPLORATORY_ONLY",approval="HOLD",
        policy=POLICY,policy_sha256=v1.digest(POLICY),source_sessions=len(days),
        evaluation_first=days[first],evaluation_last=days[stop-1],
        withheld_market_days=int(missing),native_nova_comparison_verified=False,
        policy_selection_counts=selections,gate_diagnostics=diagnostics,
        results={s:{a:v2.summarize(x) for a,x in d.items()} for s,d in results.items()})

def run_archive(dsn):
    import psycopg
    from nova_atr_history_restore import restore,begin_read_only_snapshot
    from nova_atr_down_index_source import read_seed,SEED_SHA
    from nova_atr_forward_contract import PANEL_SHA,STOCK_SHA,verify_panel
    v1.need(bool(dsn),"SOURCE_CONFIG_MISSING")
    with tempfile.TemporaryDirectory(prefix="nova-multifactor-v3-") as tmp:
        root=Path(tmp)/"members"
        root.mkdir(mode=0o700)
        frames,days,chosen=restore(dsn,root)
        v1.need(len(days)==729,"ARCHIVE_SCOPE")
        for market in v1.MARKETS: verify_panel(market,chosen[market])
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
        print(json.dumps(dict(state=result["state"],results=result["results"]["ALL/ALL"],
            policy_selection_counts=result["policy_selection_counts"]["ALL/ALL"],
            gate_diagnostics=result["gate_diagnostics"]["ALL/ALL"]),allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(v1.SAFE,state="MULTIFACTOR_V3_BLOCKED",error_type=type(exc).__name__)))
        raise SystemExit(1) from None
