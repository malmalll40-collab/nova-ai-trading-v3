"""Research-only paired exits; decisions update after a completed daily bar."""
from collections import defaultdict,Counter
import math
from nova_regime_gap_recovery_audit import phase
from nova_paper_cloud_ledger import require
from nova_evolution_forward_contract import digest
from nova_rre_exit_audit import signal_atr,simulate,net,summarize

RULES=("close5","uncapped_stop2","regime_uncapped","trail_close2","weak_close_next_open")
POLICY=dict(version="RRE_DYNAMIC_EXIT_V1",rules=list(RULES),horizon=5,
    entry="NEXT_OPEN",fixed_atr="SIGNAL_DAY_ATR14",initial_stop_atr=2.,
    down_stop_atr=2.,side_stop_atr=1.5,trail_distance_atr=2.,
    trail_update="HIGHEST_COMPLETED_CLOSE_FOR_NEXT_SESSION_ONLY",
    weak_close="CLOSE_BELOW_PREVIOUS_COMPLETED_LOW_AND_VOLUME_BELOW_PREVIOUS_SESSION",
    weak_execution="NEXT_OPEN_ONLY",cost_bps_per_side=[30,50],
    cooldown="UNCHANGED_FIXED_FIVE_SESSIONS",scope="MATCHED_RESOLVED_ONLY",
    orders_enabled=False,signal_authorized=False,independent_holdout=False)

def simulate_dynamic(bars,a,policy,regime,prior_low,prior_volume):
    require(policy in RULES and regime in ("D","S"),"DYNAMIC_POLICY")
    require(len(bars)==5 and math.isfinite(a) and a>0,"DYNAMIC_INPUT")
    # Validate the entire paired five-session observation, not just a successful exit.
    clean=[]
    for op,hi,lo,cl,vol in bars:
        op,hi,lo,cl,vol=map(float,(op,hi,lo,cl,vol))
        require(all(math.isfinite(x) and x>0 for x in (op,hi,lo,cl)) and
            lo<=min(op,cl)<=max(op,cl)<=hi and math.isfinite(vol) and vol>=0,"DYNAMIC_BAR")
        clean.append((op,hi,lo,cl,vol))
    if policy=="close5":return simulate([x[:4] for x in clean],a,None)
    entry=clean[0][0]
    distance=1.5 if policy=="regime_uncapped" and regime=="S" else 2.
    stop=entry-distance*a
    high_close=entry;weak=False
    prior_low,prior_volume=float(prior_low),float(prior_volume)
    require(math.isfinite(prior_low) and prior_low>0 and math.isfinite(prior_volume) and prior_volume>=0,"DYNAMIC_PRIOR")
    for j,(op,hi,lo,cl,vol) in enumerate(clean):
        # Previously armed weakness never uses today's close or volume to fill at today's open.
        if j and op<=stop:return entry,op,"gap_stop",j+1
        if j and weak:return entry,op,"weak_next_open",j+1
        if lo<=stop:return entry,stop,"stop",j+1
        if policy=="trail_close2":
            high_close=max(high_close,cl)
            stop=max(stop,high_close-2*a)
        if policy=="weak_close_next_open":
            weak=cl<prior_low and vol<prior_volume
        prior_low,prior_volume=lo,vol
    return entry,clean[-1][3],"close5",5

class DynamicExitAudit:
    def __init__(self):
        self.counts=defaultdict(Counter);self.rows=defaultdict(list)
    def observe(self,market,code,day,rule,status,net0,mae,g,i,m):
        keys=[(market,period,rule) for period in (phase(day),day[:4])]
        for k in keys:self.counts[k][status]+=1
        if status!="resolved":return
        regime="D" if rule.startswith("down_") else "S"
        require(rule.startswith(("down_","side_")),"DYNAMIC_RULE")
        a=signal_atr(g,i)
        bars=g[["open","high","low","close","vol"]].iloc[i+1:i+6].to_numpy(float)
        for name in RULES:
            e,x,reason,holding=simulate_dynamic(bars,a,name,regime,g.low.iloc[i],g.vol.iloc[i])
            value=net(e,x,30)
            if name=="close5":require(abs(value-float(net0))<1e-9,"DYNAMIC_BASELINE")
            row=(value,net(e,x,50),reason,holding)
            for k in keys:self.rows[(*k,name)].append(row)
    def report(self,results):
        out=[]
        for r in results:
            k=tuple(r[x] for x in ("market","period","rule"));counts=self.counts[k]
            for s in ("resolved","pending","unknown","split_boundary"):
                require(counts[s]==r[s],"DYNAMIC_COUNT_RECONCILE")
            require(sum(counts.values())==r["entries"],"DYNAMIC_ENTRY_RECONCILE")
            base=[x[0] for x in self.rows[(*k,"close5")]]
            require(len(base)==r["resolved"],"DYNAMIC_RESOLVED")
            for name in RULES:
                q=summarize(self.rows[(*k,name)],counts["unknown"],base)
                out.append(dict(market=k[0],period=k[1],rule=k[2],exit_policy=name,
                    pending=counts["pending"],unknown=counts["unknown"],split_boundary=counts["split_boundary"],**q))
        return dict(state="DYNAMIC_EXIT_RESEARCH_ONLY",policy=POLICY,policy_sha256=digest(POLICY),
            orders_enabled=False,signal_authorized=False,independent_holdout=False,results=out)
