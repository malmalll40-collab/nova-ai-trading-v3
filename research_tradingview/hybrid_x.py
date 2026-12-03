"""HYBRID-X v1: retrospective candidate combinations, never an operating signal.

The 2026 comparison was reviewed before these rules were proposed. Neither
period is an untouched holdout. No tuning, DB writes or live adoption.
"""
import argparse,json,os
import pandas as pd
from research_energy_pro.historical_replay import load,top_pools,selections,PARITY
from research_energy_pro.manual_neon_outcome import bar_map
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.comparison import metrics
from research_tradingview.matched_comparison import tv_flags,choose,LANES as BASE_LANES,H

HYBRIDS=("pro_atr_fill","pro_squeeze_fill","pro_risk_squeeze_fill","pro_energy_risk_squeeze_fill","energy_squeeze_confirm")
LANES=BASE_LANES+HYBRIDS

def fill(*groups):
    out=[]
    for group in groups:
        for code in group:
            if code not in out:out.append(code)
            if len(out)==2:return out
    return out

def combine(base,top,days,flags,ready):
    common=top[[(d,c) in ready for d,c in zip(top.day,top.code)]]
    pools={d:q.sort_values(["turnover_log","code"],ascending=[False,True]).to_dict("records") for d,q in common.groupby("day")}
    result={}
    for d in days:
        s=base[d]
        pool=pools.get(d,[])
        allowed={r["code"] for r in pool}
        # Same liquidity ranking and ATR ceiling as the existing ATR lane.
        # No outcome labels; never search beyond the common top-300 universe.
        risk=[r["code"] for r in pool if r["atr_pct"]<=.04 and "squeeze_release" in flags.get((d,r["code"]),set())]
        result[d]=dict(s,
            pro_atr_fill=fill(s["pro"],s["atr"]),
            pro_squeeze_fill=fill(s["pro"],s["squeeze_release"]),
            pro_risk_squeeze_fill=fill(s["pro"],risk),
            pro_energy_risk_squeeze_fill=fill(s["pro"],s["energy"],risk),
            energy_squeeze_confirm=[c for c in s["energy"] if "squeeze_release" in flags.get((d,c),set())])
        if any(len(v)>2 or len(v)!=len(set(v)) or not set(v)<=allowed for v in result[d].values()):
            raise ValueError("pool / cap / duplicate")
    return result

def summarize(selected,days,bars,fee,period_days):
    result={}
    for lane in LANES:
        daily=[[outcome(d,c,days,bars,H,fee) for c in selected[d][lane]] for d in period_days]
        rows=[r for rr in daily for r in rr]
        if any(r["state"]=="PENDING" for r in rows):raise ValueError("pending")
        m=metrics(rows);known=[r for r in rows if r["state"]=="KNOWN"]
        slots=2*len(period_days);total=sum(r["net_pct"] for r in known)
        result[lane]=dict(**m,positive_known_pct=100*sum(r["net_pct"]>0 for r in known)/len(known) if known else None,
            signal_days=sum(bool(rr) for rr in daily),evaluation_days=len(period_days),
            net_per_slot_unknown_zero_pct=total/slots if slots else None,
            net_per_slot_unknown_minus100_pct=(total-100*m["unknown"])/slots if slots else None,
            adverse_per_slot_pct=100*m["adverse_conservative"]/slots if slots else None)
    return result

def run(dsn, *, snapshot=None):
    raw,ix,days=load(dsn) if snapshot is None else snapshot
    top,eligible=top_pools(raw,ix,days)
    original=selections(top,days)
    parity=dict(raw_rows=len(raw),sessions=len(days),eligible=eligible,top300=len(top))
    for key in ("atr","energy","pro","exploratory_pair","missing_pro_features"):
        parity[key]=sum(len(v[key]) for v in original.values())
    if parity!=PARITY:raise ValueError("frozen baseline parity")
    flags,ready=tv_flags(raw,ix,days,top)
    base,n=choose(top,days,flags,ready)
    if n!=176100 or any(base[d][k]!=original[d][k] for d in days for k in ("five_core_matched","atr","energy","pro")):
        raise ValueError("matched cohort parity")
    selected=combine(base,top,days,flags,ready)
    codes={c for s in selected.values() for v in s.values() for c in v}
    stocks={d:q.to_dict("records") for d,q in raw[raw.ISU_CD.isin(codes)].groupby("BAS_DD",sort=False)}
    bars=bar_map({d:stocks.get(d,[]) for d in days},days,codes)
    early=[d for i,d in enumerate(days[:-H]) if i>=144 and days[i+H]<"20260101"]
    late=[d for d in days[144:-H] if d>="20260101"]
    results={f"{fee}bps_per_side":{name:summarize(selected,days,bars,fee,ds) for name,ds in (("early_purged",early),("late_2026_reviewed",late))} for fee in (30,60)}
    return dict(status="HYBRID_X_V1_EXPLORATORY_ONLY",parity=parity,common_pool_rows=n,results=results,slots_per_day=2,horizon=H,
        prospective_receipt=False,independent_holdout=False,live_adoption=False,orders_enabled=False,
        note="Rules proposed after reviewing both historical periods. Not portfolio returns. Same raw-price continuity, fee and outcome definition as matched comparison; correlated opportunities, incomplete source/calendar/corporate-action proof. No operational adoption or automatic parameter search.")

def self_test():
    d="20260102"
    top=pd.DataFrame([dict(day=d,code=c,turnover_log=t,atr_pct=a) for c,t,a in [("000001",20.,.02),("000002",19.,.08),("000003",18.,.03),("000004",17.,.04)]])
    base={d:{k:[] for k in BASE_LANES}}
    base[d].update(pro=["000001"],atr=["000001","000004"],energy=["000001"],squeeze_release=["000002","000003"])
    ready={(d,c) for c in top.code}
    flags={(d,c):{"squeeze_release"} for c in ("000002","000003","000004")}
    out=combine(base,top,[d],flags,ready)[d]
    assert out["pro_atr_fill"]==["000001","000004"]
    assert out["pro_squeeze_fill"]==["000001","000002"]
    assert out["pro_risk_squeeze_fill"]==out["pro_energy_risk_squeeze_fill"]==["000001","000003"]
    assert out["energy_squeeze_confirm"]==[]
    assert fill(["a","a"],["a","b","c"])==["a","b"]
    assert fill([],[])==[]
    print("HYBRID_X_V1_POOL_PRIORITY_RISK_CAP_TEST_OK")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:self_test()
    else:
        try:print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
        except Exception as e:
            print("HYBRID_X_BLOCKED:",type(e).__name__)
            raise SystemExit(1) from None
