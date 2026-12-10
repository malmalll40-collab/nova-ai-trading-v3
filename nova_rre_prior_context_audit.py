"""Descriptive pre-signal context audit; never modifies a signal or admits an entry."""
from collections import defaultdict,Counter
import math
import numpy as np
from nova_regime_gap_recovery_audit import phase
from nova_paper_cloud_ledger import require
from nova_evolution_forward_contract import digest
from nova_rre_exit_audit import net as trade_net

BINS={"signed_volume10":(-.2,.2),"volume_ratio5":(.8,1.2),
      "range_ratio5":(.8,1.2),"prior_return5":(-.03,.03),
      "close_location5":(.4,.6)}
LABELS=("low","middle","high","unavailable")
POLICY=dict(version="RRE_PRIOR_CONTEXT_V1",bins=BINS,labels=LABELS,
    input_cutoff="SESSION_BEFORE_SIGNAL",horizon=5,cost_bps_per_side=[30,50],
    signed_volume_proxy_not_actual_flow=True,compare="DESCRIPTIVE_BINS_NOT_SELECTION",
    orders_enabled=False,signal_authorized=False,independent_holdout=False)

def bucket(x,thresholds):
    if x is None or not math.isfinite(x):return "unavailable"
    return "low" if x<thresholds[0] else "high" if x>=thresholds[1] else "middle"

def prior_context(g,i):
    require(i>=25,"CONTEXT_WARMUP")
    # All inputs end at i-1. Last five sessions vs disjoint preceding twenty.
    x=g[["close","high","low","vol"]].iloc[i-25:i].to_numpy(float)
    c,h,l,v=x.T
    require(len(x)==25 and np.isfinite(x).all() and (c>0).all() and (l>0).all()
        and (h>=c).all() and (l<=c).all() and (v>=0).all(),"CONTEXT_INPUT")
    signed=np.sign(np.diff(c[-11:]))*v[-10:]
    balance=float(signed.sum()/v[-10:].sum()) if v[-10:].sum()>0 else None
    volume=float(v[-5:].mean()/v[:-5].mean()) if v[:-5].mean()>0 else None
    relative_range=(h-l)/c
    range_ratio=float(relative_range[-5:].mean()/relative_range[:-5].mean()) if relative_range[:-5].mean()>0 else None
    spread=h[-5:]-l[-5:];valid=spread>0
    location=float(np.mean((c[-5:][valid]-l[-5:][valid])/spread[valid])) if valid.any() else None
    values=dict(signed_volume10=balance,volume_ratio5=volume,range_ratio5=range_ratio,
        prior_return5=float(c[-1]/c[-6]-1),close_location5=location)
    return {k:bucket(values[k],thresholds) for k,thresholds in BINS.items()}

def describe(rows,total_clean):
    counts=Counter(r[0] for r in rows)
    known=[r for r in rows if r[0]=="resolved"];n=len(known)
    v=np.array([r[1] for r in known],float);stress=np.array([r[3] for r in known],float)
    clean=sum(int(r[1]>=3 and r[2]>-5) for r in known)
    tail=max(1,math.ceil(n*.05)) if n else 0
    return dict(entries=len(rows),resolved=n,pending=counts["pending"],unknown=counts["unknown"],
        split_boundary=counts["split_boundary"],mean_net_pct=float(v.mean()) if n else None,
        median_pct=float(np.median(v)) if n else None,stress50_mean_pct=float(stress.mean()) if n else None,
        trimmed_mean_pct=float(np.sort(v)[:-tail].mean()) if n>tail else None,
        clean_count=clean,clean_pct=100*clean/n if n else None,
        share_of_admitted_clean_pct=100*clean/total_clean if total_clean else None,
        adverse5_pct=100*sum(int(r[2]<=-5) for r in known)/n if n else None,
        unknown_minus100_sensitivity_pct=(float(v.sum())-100*counts["unknown"])/(n+counts["unknown"]) if n+counts["unknown"] else None,
        sparse_sample=n<30)

class PriorContextAudit:
    def __init__(self):self.rows=defaultdict(list)
    def observe(self,market,code,day,rule,status,net,mae,g,i,m):
        require(status in ("resolved","pending","unknown","split_boundary"),"CONTEXT_STATUS")
        bins=prior_context(g,i)
        stress=None
        if status=="resolved":
            require(math.isfinite(net) and math.isfinite(mae),"CONTEXT_OUTCOME")
            e=float(g.open.iloc[i+1]);x=float(g.close.iloc[i+5])
            require(abs(trade_net(e,x,30)-net)<1e-9,"CONTEXT_BASELINE")
            stress=trade_net(e,x,50)
        row=(status,net,mae,stress)
        for period in (phase(day),day[:4]):
            self.rows[(market,period,rule)].append((bins,row))
    def report(self,results):
        out=[]
        for r in results:
            k=tuple(r[x] for x in ("market","period","rule"));pairs=self.rows.get(k,[])
            base=[x[1] for x in pairs];counts=Counter(x[0] for x in base)
            require(len(base)==r["entries"] and all(counts[s]==r[s] for s in ("resolved","pending","unknown","split_boundary")),"CONTEXT_RECONCILE")
            total_clean=sum(int(x[1]>=3 and x[2]>-5) for x in base if x[0]=="resolved")
            for feature in BINS:
                groups=[dict(bucket=b,**describe([row for bins,row in pairs if bins[feature]==b],total_clean)) for b in LABELS]
                require(sum(x["entries"] for x in groups)==r["entries"] and sum(x["clean_count"] for x in groups)==total_clean,"CONTEXT_PARTITION")
                out.append(dict(market=k[0],period=k[1],rule=k[2],feature=feature,groups=groups))
        return dict(state="PRIOR_CONTEXT_DESCRIPTIVE_ONLY",policy=POLICY,policy_sha256=digest(POLICY),
            orders_enabled=False,signal_authorized=False,independent_holdout=False,results=out)
