"""Exploratory chronology of frozen PRO votes; no new operational filter.
Use eligible complete feature histories, not absence from the top300 as a false vote.
All phase metrics are descriptive on repeatedly reviewed data.
"""
import argparse,json,math,os
from collections import Counter
import pandas as pd
from research_energy_pro.historical_replay import load,top_pools,selections,historical_rows,PARITY,CUTOFF
from research_energy_pro.feature_bridge import compute,index_inputs
from research_energy_pro.signal_explanation import VOTES,PATTERNS,explain
from research_energy_pro.selector import THRESHOLDS
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.comparison import metrics

H=5
FEE=60
LOOKBACK=5
CATEGORIES=("range_first","cmf_first","momentum20_first","simultaneous_first","already_active","two_votes_only","incomplete")

def votes(r):
    values=(r["range_ratio"],r["cmf_value"],r["ret20"])
    if any(v is None or not math.isfinite(v) for v in values):return None
    return tuple(v<t if i==0 else v>t for i,(v,t) in enumerate(zip(values,THRESHOLDS)))

def classify(history):
    # Each row is a completed session. Determine onset of CURRENT uninterrupted
    # passing streak; if passing at left edge the true onset is left-censored.
    if len(history)!=LOOKBACK+1 or any(r is None for r in history):return "incomplete"
    vs=[votes(r) for r in history]
    if any(v is None for v in vs):return "incomplete"
    if sum(vs[-1])<2:raise ValueError("not PRO vote")
    if sum(vs[-1])==2:return "two_votes_only"
    onset=[]
    for k in range(3):
        j=LOOKBACK
        while j>0 and vs[j-1][k]:j-=1
        onset.append(j)
    # We cannot determine ordering before the observation window.
    if min(onset)==0:return "already_active"
    first=[k for k,j in enumerate(onset) if j==min(onset)]
    return VOTES[first[0]]+"_first" if len(first)==1 else "simultaneous_first"

def histories(raw,ix,days,selected,top):
    seq={d:i for i,d in enumerate(days)}
    wanted={(d,c) for d in days for c in selected[d]["pro"]}
    keys={(days[j],c) for d,c in wanted for j in range(max(0,seq[d]-LOOKBACK),seq[d]+1)}
    codes={c for _,c in wanted}
    idx,_=index_inputs(ix,days)
    found={}
    for market in ("KOSPI","KOSDAQ"):
        raw_m=raw[raw.market.eq(market)&raw.ISU_CD.isin(codes)]
        symbols=sorted(raw_m.ISU_CD.unique())
        for i in range(0,len(symbols),100):
            f=compute(raw_m[raw_m.ISU_CD.isin(symbols[i:i+100])],idx[idx.market.eq(market)],days)
            for r in f.to_dict("records"):
                key=(r["day"],r["code"])
                if key not in keys:continue
                if key in found:raise ValueError("duplicate feature")
                found[key]=dict(r,market=market)
    original={(r["day"],r["code"]):r for r in top.to_dict("records") if (r["day"],r["code"]) in wanted}
    if set(original)!=wanted or not wanted<=set(found):raise ValueError("PRO identity")
    for key in wanted:
        if explain(original[key])!=explain({k:v for k,v in found[key].items() if k!="market"}):
            raise ValueError("PRO feature parity")
    result={}
    for d,c in sorted(wanted):
        i=seq[d];a=[found.get((days[j],c)) for j in range(max(0,i-LOOKBACK),i+1)]
        if any(r is None or r["market"]!=found[(d,c)]["market"] for r in a):a=[]
        result[(d,c)]=classify(a)
    return result

def summarize(entries):
    by={k:[] for k in CATEGORIES}
    for d,c,k,o in entries:
        if k not in by or o["state"]=="PENDING":raise ValueError("classification")
        by[k].append((d,c,o))
    def describe(a):
        m=metrics([o for _,_,o in a])
        n=len({d for d,_,_ in a})
        return dict(m,signal_days=n,unique_symbols=len({c for _,c,_ in a}),
            sample_floor_met=m["mature"]>=30 and n>=20 and m["unknown_pct"]<=5)
    out={k:describe(a) for k,a in by.items()}
    baseline=describe([(d,c,o) for d,c,k,o in entries])
    for k in ("selected","known","unknown","clean","adverse_conservative"):
        if sum(x[k] for x in out.values())!=baseline[k]:raise ValueError("partition parity")
    return dict(baseline=baseline,groups=out,complete=baseline["selected"]-out["incomplete"]["selected"],
        all_three=describe([(d,c,o) for d,c,k,o in entries if k not in ("two_votes_only","incomplete")]),
        decision_changed=False)

def run(dsn):
    raw,ix,days=load(dsn);top,eligible=top_pools(raw,ix,days);s=selections(top,days)
    parity=dict(raw_rows=len(raw),sessions=len(days),eligible=eligible,top300=len(top))
    for k in ("atr","energy","pro","exploratory_pair","missing_pro_features"):parity[k]=sum(len(v[k]) for v in s.values())
    if parity!=PARITY:raise ValueError("frozen parity")
    labels=histories(raw,ix,days,s,top)
    bars=historical_rows(raw,s,days)
    rows=[(d,c,labels[(d,c)],outcome(d,c,days,bars,H,FEE)) for d in days[144:-H] for c in s[d]["pro"]]
    early={d for i,d in enumerate(days[:-H]) if days[i+H]<"20260101"}
    late={d for d in days[:-H] if d>="20260101"}
    return dict(status="PRO_SEQUENCE_DIAGNOSTIC_ONLY",cutoff=CUTOFF,parity=parity,lookback=LOOKBACK,
        horizon=H,fee_bps_per_side=FEE,phases={"all":summarize(rows),"early_purged":summarize([e for e in rows if e[0] in early]),"2026_reviewed":summarize([e for e in rows if e[0] in late])},
        independent_holdout=False,prospective_receipt=False,orders_enabled=False,live_adoption=False,
        note="First observed onset of uninterrupted current votes within preceding five sessions. Any left-censored first onset is grouped as already_active; missing eligible histories are incomplete, never failed votes. All-three subset excludes incomplete and two-vote records. No outcome fitting, no strategy change, no prospective performance claim.")

def self_test():
    a,b,c=THRESHOLDS
    def r(x,y,z):return dict(range_ratio=a-.01 if x else a+.01,cmf_value=b+.01 if y else b-.01,ret20=c+.01 if z else c-.01)
    off=r(0,0,0);all_=r(1,1,1)
    assert classify([off,r(1,0,0),r(1,1,0),all_,all_,all_])=="range_first"
    assert classify([off,r(0,1,0),r(1,1,0),all_,all_,all_])=="cmf_first"
    assert classify([off,r(0,0,1),r(1,0,1),all_,all_,all_])=="momentum20_first"
    assert classify([off,off,r(1,1,0),all_,all_,all_])=="simultaneous_first"
    assert classify([r(1,0,0),r(1,0,0),r(1,1,0),all_,all_,all_])=="already_active"
    assert classify([off]*5+[r(1,1,0)])=="two_votes_only"
    assert classify([None]+[all_]*5)=="incomplete"
    # A broken earlier streak is not the onset of the current streak.
    assert classify([off,r(1,0,0),r(0,1,0),r(1,1,0),all_,all_])=="cmf_first"
    o=dict(state="KNOWN",clean=True,adverse=False,net_pct=4.,mae_pct=-1.,mfe_pct=5.)
    z=summarize([("20260102","000001","range_first",o),("20260103","000002","incomplete",dict(state="UNKNOWN"))])
    assert z["baseline"]["selected"]==2 and z["complete"]==1 and z["all_three"]["selected"]==1
    assert not z["groups"]["range_first"]["sample_floor_met"]
    assert z["baseline"]["known"]==1 and z["baseline"]["unknown"]==1
    assert z["all_three"]["known"]==1 and z["all_three"]["unknown"]==0
    assert summarize([])["baseline"]["selected"]==0
    assert sum(v["selected"] for v in z["groups"].values())==2
    print("PRO_SEQUENCE_ONSET_CENSORING_AND_PARTITION_OK")

if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--self-test",action="store_true");v=a.parse_args()
    if v.self_test:self_test()
    else:
        try:print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
        except Exception as e:print("PRO_SEQUENCE_BLOCKED",type(e).__name__);raise SystemExit(1) from None
