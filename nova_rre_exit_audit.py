"""Frozen entry, paired five-session exit sensitivity. No live trading integration."""
from collections import defaultdict,Counter
import math
import numpy as np
from nova_regime_gap_recovery_audit import phase
from nova_paper_cloud_ledger import require
from nova_evolution_forward_contract import digest

POLICIES={"close5":None,"atr_1_1_5":(1.,1.5),"atr_1_5_2_5":(1.5,2.5),"atr_2_3":(2.,3.)}
POLICY=dict(version="RRE_EXIT_SENSITIVITY_V1",brackets=POLICIES,horizon=5,
    cost_bps_per_side=[30,50],same_bar="STOP_FIRST",gap_down="OPEN",
    gap_up="TARGET_NO_PRICE_IMPROVEMENT",entry="NEXT_OPEN",
    cooldown="UNCHANGED_FIXED_FIVE_SESSIONS",scope="MATCHED_RESOLVED_ONLY",
    signal_authorized=False,orders_enabled=False,independent_holdout=False)

def signal_atr(g,i):
    require(i>=14,"EXIT_ATR_WARMUP")
    h=g.high.iloc[i-13:i+1].to_numpy(float)
    l=g.low.iloc[i-13:i+1].to_numpy(float)
    p=g.close.iloc[i-14:i].to_numpy(float)
    a=float(np.maximum.reduce([h-l,abs(h-p),abs(l-p)]).mean())
    require(math.isfinite(a) and a>0,"EXIT_ATR")
    return a

def simulate(bars,a,bracket):
    require(len(bars)==5 and math.isfinite(a) and a>0,"EXIT_INPUT")
    entry=float(bars[0][0]);require(entry>0 and math.isfinite(entry),"ENTRY")
    stop,target=(None,None) if bracket is None else (entry-bracket[0]*a,entry+bracket[1]*a)
    for j,(op,hi,lo,cl) in enumerate(bars):
        op,hi,lo,cl=map(float,(op,hi,lo,cl))
        require(all(math.isfinite(x) and x>0 for x in (op,hi,lo,cl)) and lo<=min(op,cl)<=max(op,cl)<=hi,"EXIT_BAR")
        if bracket is None:continue
        if j and op<=stop:return entry,op,"gap_stop",j+1
        if j and op>=target:return entry,target,"gap_target",j+1
        if lo<=stop:return entry,stop,"both_stop" if hi>=target else "stop",j+1
        if hi>=target:return entry,target,"target",j+1
    return entry,float(bars[-1][3]),"close5",5

def net(entry,exit_,cost):
    b=cost/10000
    return 100*(exit_*(1-b)/(entry*(1+b))-1)

def summarize(rows,unknown,baseline):
    n=len(rows);v=np.array([x[0] for x in rows],float)
    stress=np.array([x[1] for x in rows],float)
    require(n==len(baseline),"EXIT_PAIRED")
    delta=v-np.asarray(baseline,float)
    tail=max(1,math.ceil(n*.05)) if n else 0
    return dict(resolved=n,mean_net_pct=float(v.mean()) if n else None,
        median_pct=float(np.median(v)) if n else None,
        stress50_mean_pct=float(stress.mean()) if n else None,
        paired_delta_pp=float(delta.mean()) if n else None,
        better_than_close5_pct=100*int((delta>1e-10).sum())/n if n else None,
        win_pct=100*int((v>0).sum())/n if n else None,
        rise3_pct=100*int((v>=3).sum())/n if n else None,
        loss5_pct=100*int((v<=-5).sum())/n if n else None,
        trimmed_mean_pct=float(np.sort(v)[:-tail].mean()) if n>tail else None,
        unknown_minus100_sensitivity_pct=(float(v.sum())-100*unknown)/(n+unknown) if n+unknown else None,
        mean_holding_sessions=float(np.mean([x[3] for x in rows])) if n else None,
        exits=dict(Counter(x[2] for x in rows)))

class ExitAudit:
    def __init__(self):
        self.counts=defaultdict(Counter);self.rows=defaultdict(list)
    def observe(self,market,code,day,rule,status,net0,mae,g,i,m):
        keys=[(market,period,rule) for period in (phase(day),day[:4])]
        for k in keys:self.counts[k][status]+=1
        if status!="resolved":return
        a=signal_atr(g,i);bars=g[["open","high","low","close"]].iloc[i+1:i+6].to_numpy(float)
        for name,bracket in POLICIES.items():
            e,x,reason,holding=simulate(bars,a,bracket)
            v=net(e,x,30)
            if name=="close5":require(abs(v-float(net0))<1e-9,"EXIT_BASELINE")
            row=(v,net(e,x,50),reason,holding)
            for k in keys:self.rows[(*k,name)].append(row)
    def report(self,results):
        out=[]
        for r in results:
            k=tuple(r[x] for x in ("market","period","rule"));counts=self.counts[k]
            for s in ("resolved","pending","unknown","split_boundary"):
                require(counts[s]==r[s],"EXIT_COUNT_RECONCILE")
            require(sum(counts.values())==r["entries"],"EXIT_ENTRY_RECONCILE")
            base=[x[0] for x in self.rows[(*k,"close5")]]
            require(len(base)==r["resolved"],"EXIT_RESOLVED")
            for name in POLICIES:
                q=summarize(self.rows[(*k,name)],counts["unknown"],base)
                out.append(dict(market=k[0],period=k[1],rule=k[2],exit_policy=name,
                    pending=counts["pending"],unknown=counts["unknown"],split_boundary=counts["split_boundary"],**q))
        return dict(state="PAIRED_EXIT_RESEARCH_ONLY",policy=POLICY,policy_sha256=digest(POLICY),
            orders_enabled=False,signal_authorized=False,independent_holdout=False,results=out)
