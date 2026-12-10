"""Frozen V5: lagged panel participation filter, not production breadth.

Same fixed panel, historical reuse, no independent holdout. All breadth inputs
strictly through previous session, valid consecutive stock pairs only.
"""
import os,json,math
from collections import defaultdict
import numpy as np
import pandas as pd
import nova_regime_reversal_v2 as v2
import nova_regime_reversal_v3 as v3
import nova_regime_reversal_v4 as v4
from nova_atr_reversal_research import segments
from nova_paper_cloud_ledger import require
from nova_evolution_forward_contract import digest
from nova_rre_exit_audit import net as trade_net

PARENTS=("down_failed_break","down_relative_turn","side_retest","side_support_reclaim")
FILTERS={r+"_breadth":r for r in PARENTS}
RULES=("down_reclaim_control","side_release_control",*PARENTS,*FILTERS)
TARGETS={r:("D" if r.startswith("down_") else "S") for r in RULES}
POLICY=dict(v2.POLICY,version="RRE_V5_LAGGED_PANEL_BREADTH",rules=list(RULES),target_regimes=TARGETS,
    parents=FILTERS,panel_size=400,minimum_valid_pairs=300,breadth_lag=1,flat_in_denominator=True,
    down_previous_up_share_min=.45,down_improvement_vs_preceding5_min=.10,
    side_previous_up_share_min=.55,side_preceding5_mean_min=.50,
    missing_context="BLOCK_FILTER_ONLY",stress_cost_bps_per_side=50,
    historical_reuse=True,independent_holdout=False,ranking_authorized=False,
    panel_proxy_not_full_exchange=True)

def breadth_from_counts(days,up,valid):
    require(len(days)==len(up)==len(valid) and days==sorted(set(days)),"BREADTH_SCOPE")
    n=np.asarray(valid);u=np.asarray(up)
    require(np.isfinite(n).all() and np.isfinite(u).all() and (n>=0).all() and
        (n<=400).all() and (u>=0).all() and (u<=n).all() and (n==np.floor(n)).all() and (u==np.floor(u)).all(),"BREADTH_COUNTS")
    share=pd.Series(np.divide(u,n,out=np.full(len(n),np.nan),where=n>=300),index=days)
    prior=share.shift(1)
    older=share.shift(2).rolling(5,min_periods=5).mean()
    available=prior.notna()&older.notna()
    return pd.DataFrame(dict(valid_pairs=n,up_share=share,prior_share=prior,prior5_mean=older,
        available=available,down_gate=available&(prior>=.45)&(prior-older>=.10-1e-12),
        side_gate=available&(prior>=.55)&(older>=.50)),index=days)

def panel_breadth(frame,days):
    require(frame.code.nunique()<=400,"BREADTH_PANEL")
    n=np.zeros(len(days),dtype=int);u=np.zeros(len(days),dtype=int)
    for g in segments(frame,days):
        if len(g)<2:continue
        pos=g.seq.to_numpy(int)[1:]
        close=g.close.to_numpy(float)
        np.add.at(n,pos,1)
        np.add.at(u,pos,(close[1:]>close[:-1]).astype(int))
    return breadth_from_counts(days,u,n)

def masks(g,idx,context):
    old,state,safe=v3.masks(g,idx)
    newer,_,_=v4.masks(g,idx)
    out=old[["down_reclaim_control","side_release_control","down_failed_break","side_retest","side_support_reclaim"]].copy()
    out["down_relative_turn"]=newer["down_relative_turn"]
    for rule,parent in FILTERS.items():
        column="down_gate" if TARGETS[rule]=="D" else "side_gate"
        allowed=g.day.map(context[column]).fillna(False).astype(bool)
        out[rule]=out[parent]&allowed
    return out[list(RULES)],state,safe

class Audit:
    def __init__(self):self.rows=defaultdict(list)
    def observe(self,market,code,day,rule,status,net,mae,g,i,m):
        stress=None
        if status=="resolved":
            e=float(g.open.iloc[i+1]);x=float(g.close.iloc[i+5])
            require(abs(trade_net(e,x,30)-net)<1e-9 and math.isfinite(mae),"BASELINE")
            stress=trade_net(e,x,50)
        for period in (v2.v1.phase(day),day[:4]):
            self.rows[(market,period,rule)].append((day,status,net,stress,mae))
    def report(self,results):
        out=[];lookup={(r["market"],r["period"],r["rule"]):r for r in results}
        for k,r in lookup.items():
            parent=FILTERS.get(k[2],k[2])
            control=lookup[(k[0],k[1],parent)]
            q=v4.describe(self.rows[k],self.rows[(k[0],k[1],parent)])
            require(all(q[s]==r[s] for s in ("entries","resolved","pending","unknown","split_boundary")),"V5_RECONCILE")
            require(r["signals"]<=control["signals"] and r["captured_clean"]<=control["captured_clean"],"V5_SUBSET")
            out.append(dict(market=k[0],period=k[1],rule=k[2],parent=parent,
                signal_retention_pct=100*r["signals"]/control["signals"] if control["signals"] else None,
                captured_clean_retention_pct=100*r["captured_clean"]/control["captured_clean"] if control["captured_clean"] else None,**q))
        gates=[]
        for market in v2.v1.MARKETS:
            for rule,parent in FILTERS.items():
                annual=[r for r in out if r["market"]==market and r["rule"]==rule and r["period"] in ("2024","2025","2026")]
                passed=len(annual)==3 and all(r["resolved"]>=30 and r["signal_days"]>=15 and
                    all(r[k] is not None and r[k]>0 for k in ("stress50_mean_pct","stress50_top5_removed_mean_pct","equal_day_stress_mean_pct","median_pct")) for r in annual)
                gates.append(dict(market=market,rule=rule,all_years_descriptive_gate=passed))
        return dict(state="V5_BREADTH_DESCRIPTIVE_ONLY",policy_sha256=digest(POLICY),results=out,annual_gates=gates,
                    independent_holdout=False,signal_authorized=False,orders_enabled=False)

def evaluate(frames,idx,days,*,chosen=None):
    require(set(frames)==set(idx)==set(v2.v1.MARKETS),"MARKETS")
    contexts={m:panel_breadth(frames[m],days) for m in frames}
    mapping={id(idx[m]):contexts[m] for m in idx}
    require(len(mapping)==2,"INDEX_IDENTITY")
    a=Audit()
    q=v2.compare(frames,idx,days,chosen=chosen,mask_fn=lambda g,i:masks(g,i,mapping[id(i)]),
        rules=RULES,targets=TARGETS,policy=POLICY,observer=a.observe)
    q["breadth_audit"]=a.report(q["results"])
    q["breadth_coverage"]={m:dict(days=len(c),available_days=int(c.available.sum()),
        down_gate_days=int(c.down_gate.sum()),side_gate_days=int(c.side_gate.sum()),
        minimum_valid_pairs=int(c.valid_pairs.min()),median_valid_pairs=float(c.valid_pairs.median())) for m,c in contexts.items()}
    return q

if __name__=="__main__":
    try:
        dsn=os.getenv("NOVA_ATR_SOURCE_READ_DSN","")
        require(bool(dsn),"SOURCE_CONFIGURATION")
        print(json.dumps(v2.v1.run(dsn,extra_evaluator=evaluate),allow_nan=False),flush=True)
    except Exception as exc:
        print(json.dumps(dict(state="RESEARCH_BLOCKED",error_type=type(exc).__name__,orders_enabled=False,signal_authorized=False)),flush=True)
        raise SystemExit(1) from None
