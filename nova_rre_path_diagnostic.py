"""Descriptive upside-path audit on frozen admitted entries. No exit simulation.

Daily OHLC cannot establish ordering when both barriers occur in one bar
unless the opening price already crosses one. Report ambiguity, never fills.
"""
import json,os,math
from collections import defaultdict,Counter
import numpy as np
import nova_regime_reversal_v2 as v2
import nova_regime_reversal_v6 as v6
from nova_rre_exit_audit import net
from nova_paper_cloud_ledger import require
from nova_evolution_forward_contract import digest

HORIZONS=(1,3,5)
POLICY=dict(version="RRE_PATH_DIAGNOSTIC_V1",parent_policy_sha256=digest(v6.POLICY),
    horizons=list(HORIZONS),target_net_pct=3.,target_cost_bps_per_side=50,
    adverse_gross_pct=-5.,entry="NEXT_OPEN_REFERENCE_ONLY",same_bar="AMBIGUOUS_UNLESS_OPEN_CROSSES",
    cohort="FROZEN_RESOLVED_FIVE_SESSION_ENTRIES",unknown="SEPARATE",
    historical_reuse=True,independent_holdout=False,orders_enabled=False,signal_authorized=False,
    execution_simulated=False,ranking_authorized=False)

STATES=("up_first","down_first","ambiguous","neither")
def inspect(bars):
    require(len(bars)==5,"PATH_LENGTH")
    clean=[]
    for op,hi,lo,cl in bars:
        op,hi,lo,cl=map(float,(op,hi,lo,cl))
        require(all(math.isfinite(x) and x>0 for x in (op,hi,lo,cl)) and lo<=min(op,cl)<=max(op,cl)<=hi,"PATH_BAR")
        clean.append((op,hi,lo,cl))
    e=clean[0][0];target=e*1.03*1.005/.995;floor=e*.95
    first="neither";first_day=None;out={}
    for j,(op,hi,lo,cl) in enumerate(clean,1):
        if first=="neither":
            if op>=target:first="up_first"
            elif op<=floor:first="down_first"
            elif hi>=target and lo<=floor:first="ambiguous"
            elif hi>=target:first="up_first"
            elif lo<=floor:first="down_first"
            if first!="neither":first_day=j
        if j in HORIZONS:
            mx=max(b[1] for b in clean[:j]);mn=min(b[2] for b in clean[:j])
            out[j]=dict(first=first,first_day=first_day,up_touched=mx>=target,down_touched=mn<=floor,
                mfe_stress_net_pct=net(e,mx,50),mae_gross_pct=100*(mn/e-1),
                close_stress_net_pct=net(e,cl,50))
    return out

def summarize(rows,unresolved):
    n=len(rows);out=[]
    for h in HORIZONS:
        a=[r[h] for r in rows];c=Counter(r["first"] for r in a)
        require(sum(c.values())==n and set(c)<=set(STATES),"PATH_PARTITION")
        up=sum(int(r["up_touched"]) for r in a)
        down=sum(int(r["down_touched"]) for r in a)
        faded=sum(int(r["up_touched"] and r["close_stress_net_pct"]<3) for r in a)
        def pct(x,d=n):return 100*x/d if d else None
        def mean(k):return float(np.mean([r[k] for r in a])) if n else None
        out.append(dict(horizon=h,resolved=n,up_touch_count=up,down_touch_count=down,
            up_touch_pct=pct(up),down_touch_pct=pct(down),first_counts={k:c[k] for k in STATES},
            up_first_pct=pct(c["up_first"]),ambiguous_pct=pct(c["ambiguous"]),
            up_first_lower_bound_all_entries_pct=pct(c["up_first"],n+unresolved),
            up_first_upper_bound_resolved_pct=pct(c["up_first"]+c["ambiguous"]),
            up_touch_then_below_target_close_count=faded,
            fade_share_of_up_touched_pct=pct(faded,up),
            mean_mfe_stress_pct=mean("mfe_stress_net_pct"),mean_mae_gross_pct=mean("mae_gross_pct"),
            mean_close_stress_pct=mean("close_stress_net_pct")))
    return out

class Audit:
    def __init__(self):self.counts=defaultdict(Counter);self.rows=defaultdict(list)
    def observe(self,market,code,day,rule,status,net0,mae,g,i,m):
        require(status in ("resolved","pending","unknown","split_boundary"),"PATH_STATUS")
        keys=[(market,p,rule) for p in (v2.v1.phase(day),day[:4])]
        for k in keys:self.counts[k][status]+=1
        if status!="resolved":return
        bars=g[["open","high","low","close"]].iloc[i+1:i+6].to_numpy(float)
        q=inspect(bars)
        require(abs(net(float(bars[0,0]),float(bars[-1,3]),30)-float(net0))<1e-9 and
            abs(q[5]["mae_gross_pct"]-float(mae))<1e-9,"PATH_BASELINE")
        for k in keys:self.rows[k].append(q)
    def report(self,results):
        out=[]
        for r in results:
            k=tuple(r[x] for x in ("market","period","rule"));c=self.counts[k]
            require(all(c[s]==r[s] for s in ("resolved","pending","unknown","split_boundary")) and
                sum(c.values())==r["entries"] and len(self.rows[k])==r["resolved"],"PATH_RECONCILE")
            out.append(dict(market=k[0],period=k[1],rule=k[2],entries=r["entries"],
                pending=c["pending"],unknown=c["unknown"],split_boundary=c["split_boundary"],
                horizons=summarize(self.rows[k],c["pending"]+c["unknown"]+c["split_boundary"])))
        return dict(state="PATH_DESCRIPTIVE_ONLY",policy=POLICY,policy_sha256=digest(POLICY),
            results=out,independent_holdout=False,orders_enabled=False,signal_authorized=False,
            ranking_authorized=False,execution_simulated=False)

def evaluate(frames,idx,days,*,chosen=None):
    a=Audit()
    q=v2.compare(frames,idx,days,chosen=chosen,mask_fn=v6.masks,rules=v6.RULES,targets=v6.TARGETS,policy=v6.POLICY,observer=a.observe)
    q["path_diagnostic"]=a.report(q["results"])
    return q

if __name__=="__main__":
    try:
        dsn=os.getenv("NOVA_ATR_SOURCE_READ_DSN","")
        require(bool(dsn),"SOURCE_CONFIGURATION")
        print(json.dumps(v2.v1.run(dsn,extra_evaluator=evaluate),allow_nan=False),flush=True)
    except Exception as exc:
        print(json.dumps(dict(state="RESEARCH_BLOCKED",error_type=type(exc).__name__,orders_enabled=False,signal_authorized=False)),flush=True)
        raise SystemExit(1) from None
