"""Regime policy v2: conservative hierarchical evidence, historical research only.

Fixed post-review hypotheses. Use strictly prior matured outcomes and abstain
when support or stress-adjusted opportunity return is insufficient.
"""
import argparse
import json
import math
import os
from collections import Counter
from research_energy_pro.adaptive import LANES, H, FEE, score, regime_key, replay as old_replay
from research_energy_pro.tiered_policy import policy as old_tiered
from research_energy_pro.comparison import checked_rows
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.contextual_comparison import contexts
from research_energy_pro.historical_replay import load, top_pools, selections, historical_rows, PARITY

MODES=("exact_only","hierarchical","pooled_control")
MIN_SIGNALS=30
MIN_DAYS=20
MAX_ADVERSE_UPPER=0.50

def wilson(k,n,upper=False):
    if not 0<=k<=n or n<=0:raise ValueError("sample")
    z=1.96
    p=k/n
    center=p+z*z/(2*n)
    half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))
    return (center+(half if upper else -half))/(1+z*z/n)

def coarse(key):
    if key is None:return None
    a,av,b,bv=key
    return (a if a==b else "MIXED", "HIGH" if "HIGH" in (av,bv) else "NORMAL")

def supported(s):
    return s["mature"]>=MIN_SIGNALS and s["signal_days"]>=MIN_DAYS and s["unknown_pct"] is not None and s["unknown_pct"]<=5

def choose(day,prior,data,keys,mode):
    if keys[day] is None:return "cash","unknown_context","none"
    usable=[x for x in prior if keys[x] is not None]
    exact=[x for x in usable if keys[x]==keys[day]]
    group=[x for x in usable if coarse(keys[x])==coarse(keys[day])]
    scopes=[("exact",exact)] if mode=="exact_only" else [("exact",exact),("coarse",group),("pooled",usable)] if mode=="hierarchical" else [("pooled",usable)]
    for scope,ds in scopes:
        stats={k:score([(x,data[x][k]) for x in ds]) for k in LANES}
        # Establish a common evidence floor before comparing strategies. Do not
        # escape a supported but unfavorable context by searching broader pools.
        if not supported(stats["atr"]):continue
        candidates=[]
        for lane,s in stats.items():
            if not supported(s):continue
            if s["slot_mean_unknown_minus100_pct"]<=0:continue
            risk=wilson(s["adverse_conservative"],s["mature"],upper=True)
            if risk>MAX_ADVERSE_UPPER:continue
            clean=wilson(s["clean"],s["mature"])
            candidates.append((s["slot_mean_unknown_minus100_pct"],clean,-risk,-LANES.index(lane),lane))
        if not candidates:return "cash","supported_no_qualified_lane",scope
        return max(candidates)[-1],"prior_evidence_gate",scope
    return "cash","insufficient_evidence","none"

def policies(data,days,ctx):
    if not days or days!=sorted(set(days)) or set(data)!=set(days):raise ValueError("calendar")
    keys={d:regime_key(ctx.get(d)) for d in days}
    for i,d in enumerate(days):
        for lane in LANES:
            rows=checked_rows({"strategies":data[d]},lane,H,FEE,i+H<len(days))
            if len(rows)>2:raise ValueError("cap")
    traces={m:{} for m in MODES}
    diagnostics={m:Counter() for m in MODES}
    for i,d in enumerate(days):
        prior=days[:max(0,i-H)]
        for m in MODES:
            lane,reason,scope=choose(d,prior,data,keys,m)
            traces[m][d]=lane
            diagnostics[m][reason+":"+scope]+=1
    return traces,{m:dict(c) for m,c in diagnostics.items()}

def analyze(data,days,ctx):
    traces,diagnostics=policies(data,days,ctx)
    old,_,_=old_tiered(data,days,ctx)
    report=dict(results=[dict(day=d,strategies=data[d]) for d in days],draft_count=len(days),prospective_receipt=False,orders_enabled=False)
    legacy=old_replay(report,days,{d:data[d][LANES[0]] for d in days},ctx)
    traces["legacy_exact"]={x["day"]:x["lane"] for x in legacy["policy_trace"]}
    traces["legacy_tiered"]=old
    split=int(len(days)*.7)
    phases={}
    for name,ds in (("all_mature",days[:-H]),("earlier_purged",days[:max(0,split-H)]),("later_reviewed",days[split:-H])):
        values={k:score([(d,data[d][k]) for d in ds]) for k in LANES}
        for m,t in traces.items():
            values[m]=dict(score([(d,data[d][t[d]] if t[d]!="cash" else []) for d in ds]),policy_days=dict(Counter(t[d] for d in ds)))
        phases[name]=dict(sessions=len(ds),strategies=values)
    return dict(status="REGIME_POLICY_V2_RESEARCH_ONLY",phases=phases,diagnostics=diagnostics,
                horizon=H,fee_bps_per_side=FEE,retrospective_only=True,independent_holdout=False,
                prospective_receipt=False,orders_enabled=False,strategy_adoption="HOLD",
                note="Fixed post-review thresholds; Wilson bounds are descriptive risk gates, not calibrated probabilities or independent confidence claims. Two-slot opportunity return, not portfolio return. No live adoption.")

def run(dsn):
    raw,ix,days=load(dsn)
    top,eligible=top_pools(raw,ix,days)
    s=selections(top,days)
    parity=dict(raw_rows=len(raw),sessions=len(days),eligible=eligible,top300=len(top))
    for k in ("atr","energy","pro","exploratory_pair","missing_pro_features"):parity[k]=sum(len(x[k]) for x in s.values())
    if parity!=PARITY:raise ValueError("baseline parity")
    bars=historical_rows(raw,s,days)
    ds=days[144:]
    data={d:{k:[dict(code=c,horizon=H,fee_bps_per_side=FEE,**outcome(d,c,days,bars,H,FEE)) for c in s[d][k]] for k in LANES} for d in ds}
    return dict(analyze(data,ds,{d:contexts(ix,days,d) for d in ds}),parity=parity)

def self_test():
    from datetime import date,timedelta
    days=[(date(2026,1,1)+timedelta(days=i)).strftime("%Y%m%d") for i in range(45)]
    ctx={d:dict(KOSPI=("UP","NORMAL"),KOSDAQ=("UP","NORMAL")) for d in days}
    data={}
    for i,d in enumerate(days):
        def row(c,net):
            r=dict(code=c,horizon=H,fee_bps_per_side=FEE,state="KNOWN" if i+H<len(days) else "PENDING")
            if r["state"]=="KNOWN":r.update(net_pct=net,mae_pct=-1.,mfe_pct=6.,clean=net>=3,adverse=False)
            return r
        a=[row("000001",4.),row("000002",4.)]
        data[d]=dict(five_core_matched=[row("000003",-1.),row("000004",-1.)],atr=a,energy=a,pro=a)
    trace,_=policies(data,days,ctx)
    assert trace["hierarchical"][days[24]]=="cash"
    assert trace["hierarchical"][days[25]]=="atr"
    changed={d:{k:[dict(r,net_pct=-99.,clean=False,adverse=True) if i>=25 and r["state"]=="KNOWN" else r for r in v] for k,v in data[d].items()} for i,d in enumerate(days)}
    assert policies(changed,days,ctx)[0]["hierarchical"][days[25]]=="atr"
    unknown=dict(ctx);unknown[days[25]]={}
    assert policies(data,days,unknown)[0]["hierarchical"][days[25]]=="cash"
    assert coarse(("UP","HIGH","DOWN","NORMAL"))==("MIXED","HIGH")
    r=analyze(data,days,ctx)
    assert r["strategy_adoption"]=="HOLD" and not r["orders_enabled"]
    assert wilson(0,30,True)<.5
    print("REGIME_POLICY_V2_EMBARGO_SUPPORT_ABSTENTION_OK")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:self_test()
    else:print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
