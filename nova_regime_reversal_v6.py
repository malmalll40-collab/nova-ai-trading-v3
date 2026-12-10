"""V6: descriptive same-day priority tiers, never an entry filter.

Rank only already-admitted parent entries. Parent cooldown is unchanged even
for non-priority rows; this is not a simulated new execution strategy.
"""
import os,json,math
from collections import defaultdict,Counter
import numpy as np
import pandas as pd
import nova_regime_reversal_v2 as v2
import nova_regime_reversal_v3 as v3
import nova_regime_reversal_v4 as v4
from nova_regime_reversal_v5 import PARENTS
from nova_paper_cloud_ledger import require
from nova_evolution_forward_contract import digest
from nova_rre_exit_audit import net as trade_net

RULES=("down_reclaim_control","side_release_control",*PARENTS)
TARGETS={r:("D" if r.startswith("down_") else "S") for r in RULES}
POLICY=dict(v2.POLICY,version="RRE_V6_SAME_DAY_PRIORITY",rules=list(RULES),target_regimes=TARGETS,
    components=["relative5_over_prior_atr","signal_close_location","negative_positive_extension_over_prior_atr"],
    equal_rank_weights=True,priority_fraction=.5,include_boundary_ties=True,
    singleton="SEPARATE_UNRANKED",missing_component="WHOLE_GROUP_UNRANKED",
    input_cutoff="SIGNAL_CLOSE_STOCK_PREVIOUS_CLOSE_INDEX",parent_cooldown_unchanged=True,
    stress_cost_bps_per_side=50,historical_reuse=True,independent_holdout=False,
    ranking_authorized=False,signal_authorized=False)

def masks(g,idx):
    old,state,safe=v3.masks(g,idx)
    newer,_,_=v4.masks(g,idx)
    out=old[[r for r in RULES if r!="down_relative_turn"]].copy()
    out["down_relative_turn"]=newer["down_relative_turn"]
    return out[list(RULES)],state,safe

def components(g,i,idx):
    # Prior ATR strictly excludes the signal bar. RS follows parent lag policy.
    require(i>=20,"WARMUP")
    p=g.iloc[i-20:i+1]
    c,h,l=p[["close","high","low"]].to_numpy(float).T
    if not np.isfinite([c,h,l]).all() or min(c)<=0 or h[-1]<=l[-1]:return None
    tr=np.maximum.reduce([h[1:-1]-l[1:-1],abs(h[1:-1]-c[:-2]),abs(l[1:-1]-c[:-2])])
    atr=float(tr[-14:].mean())
    prev_idx=idx.get(str(p.day.iloc[-2]));old_idx=idx.get(str(p.day.iloc[-7]))
    if not atr>0 or not prev_idx or not old_idx or not all(math.isfinite(x) and x>0 for x in (prev_idx,old_idx)):return None
    rs=(c[-1]/c[-6]-1)-(prev_idx/old_idx-1)
    return (float(rs/(atr/c[-2])),float((c[-1]-l[-1])/(h[-1]-l[-1])),
            float(-max(0.,c[-1]-float(c[:-1].mean()))/atr))

def tiers(rows):
    # Score depends only on pre-entry components and the same-day cohort.
    if len(rows)<2 or any(r["features"] is None for r in rows):
        return [],[],list(rows)
    a=np.asarray([r["features"] for r in rows],float)
    if a.shape!=(len(rows),3) or not np.isfinite(a).all():return [],[],list(rows)
    score=pd.DataFrame(a).rank(method="average",pct=True).mean(axis=1).to_numpy()
    cut=sorted(score,reverse=True)[math.ceil(len(rows)*.5)-1]
    return [r for r,s in zip(rows,score) if s>=cut],[r for r,s in zip(rows,score) if s<cut],[]

def metrics(rows):
    z=[(r["day"],r["status"],r["net"],r["stress"],r["mae"]) for r in rows]
    q=v4.describe(z,[])
    q["clean_count"]=sum(int(r["status"]=="resolved" and r["net"]>=3 and r["mae"]>-5) for r in rows)
    return q

def describe(rows):
    daily=defaultdict(list)
    for r in rows:daily[r["day"]].append(r)
    top=[];rest=[];unranked=[];paired=[]
    for rr in daily.values():
        a,b,c=tiers(rr)
        top.extend(a);rest.extend(b);unranked.extend(c)
        qa=[r["stress"] for r in a if r["status"]=="resolved"]
        qb=[r["stress"] for r in b if r["status"]=="resolved"]
        if qa and qb:paired.append(float(np.mean(qa)-np.mean(qb)))
    require(len(top)+len(rest)+len(unranked)==len(rows),"PARTITION")
    allq=metrics(rows);t=metrics(top);b=metrics(rest);u=metrics(unranked)
    require(t["clean_count"]+b["clean_count"]+u["clean_count"]==allq["clean_count"],"CLEAN_PARTITION")
    ranked_clean=t["clean_count"]+b["clean_count"]
    return dict(all=allq,priority=t,other=b,unranked=u,paired_resolved_days=len(paired),
        equal_day_priority_minus_other_stress_pp=float(np.mean(paired)) if paired else None,
        priority_share_of_ranked_clean_pct=100*t["clean_count"]/ranked_clean if ranked_clean else None,
        priority_share_of_all_admitted_clean_pct=100*t["clean_count"]/allq["clean_count"] if allq["clean_count"] else None,
        priority_share_of_ranked_entries_pct=100*len(top)/(len(top)+len(rest)) if top or rest else None,
        unranked_days=len({r["day"] for r in unranked}),all_signals_retained=True)

class Audit:
    def __init__(self,idx):self.idx=idx;self.rows=defaultdict(list)
    def observe(self,market,code,day,rule,status,net,mae,g,i,m):
        require(status in ("resolved","pending","unknown","split_boundary"),"STATUS")
        stress=None
        if status=="resolved":
            e=float(g.open.iloc[i+1]);x=float(g.close.iloc[i+5])
            require(abs(trade_net(e,x,30)-net)<1e-9 and math.isfinite(mae),"BASELINE")
            stress=trade_net(e,x,50)
        row=dict(day=day,status=status,net=net,mae=mae,stress=stress,features=components(g,i,self.idx[market]))
        for period in (v2.v1.phase(day),day[:4]):self.rows[(market,period,rule)].append(row)
    def report(self,results):
        out=[]
        for r in results:
            k=tuple(r[x] for x in ("market","period","rule"))
            q=describe(self.rows[k])
            require(all(q["all"][s]==r[s] for s in ("entries","resolved","pending","unknown","split_boundary")),"V6_RECONCILE")
            out.append(dict(market=k[0],period=k[1],rule=k[2],**q))
        gates=[]
        for market in v2.v1.MARKETS:
            for rule in PARENTS:
                annual=[r for r in out if r["market"]==market and r["rule"]==rule and r["period"] in ("2024","2025","2026")]
                passed=len(annual)==3 and all(r["priority"]["resolved"]>=30 and r["paired_resolved_days"]>=15 and
                    all(r["priority"][k] is not None and r["priority"][k]>0 for k in ("stress50_mean_pct","stress50_top5_removed_mean_pct","median_pct")) and
                    r["equal_day_priority_minus_other_stress_pp"] is not None and r["equal_day_priority_minus_other_stress_pp"]>0 and
                    r["priority_share_of_ranked_clean_pct"] is not None and r["priority_share_of_ranked_clean_pct"]>=60 for r in annual)
                gates.append(dict(market=market,rule=rule,annual_descriptive_gate=passed))
        return dict(state="V6_PRIORITY_DESCRIPTIVE_ONLY",policy_sha256=digest(POLICY),results=out,annual_gates=gates,
                    independent_holdout=False,ranking_authorized=False,signal_authorized=False,orders_enabled=False,
                    new_execution_strategy=False,raw_symbol_identifiers_exported=False)

def evaluate(frames,idx,days,*,chosen=None):
    a=Audit(idx)
    q=v2.compare(frames,idx,days,chosen=chosen,mask_fn=masks,rules=RULES,targets=TARGETS,policy=POLICY,observer=a.observe)
    q["priority_audit"]=a.report(q["results"])
    return q
if __name__=="__main__":
    try:
        dsn=os.getenv("NOVA_ATR_SOURCE_READ_DSN","")
        require(bool(dsn),"SOURCE_CONFIGURATION")
        print(json.dumps(v2.v1.run(dsn,extra_evaluator=evaluate),allow_nan=False),flush=True)
    except Exception as exc:
        print(json.dumps(dict(state="RESEARCH_BLOCKED",error_type=type(exc).__name__,orders_enabled=False,signal_authorized=False)),flush=True)
        raise SystemExit(1) from None
