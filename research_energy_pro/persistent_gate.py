"""Exploratory fixed prior-evidence gate for persistent additions.
No change to PRO membership, no fitted threshold, no independent validation.
"""
import argparse,json,os
from collections import Counter
from research_energy_pro.persistent_hybrid import choose,evaluate,LANES
from research_energy_pro.historical_replay import load,top_pools,selections,historical_rows,PARITY,CUTOFF
from research_energy_pro.expanded_sequence import paths
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.adaptive import score,H,FEE
from research_energy_pro.signal_explanation import evidence

def gate(days,choices,outcomes):
    if days!=sorted(set(days)):raise ValueError("calendar")
    p=[];a=[];result={};reasons={};support={}
    for i,d in enumerate(days):
        j=i-H-1
        if j>=0:
            old=days[j]
            p.extend((old,outcomes[old,c]) for c in choices[old]["pro"])
            a.extend((old,outcomes[old,c]) for c in choices[old]["persistent_addition"])
        ep,ea=evidence(p),evidence(a)
        reason="INSUFFICIENT"
        if ep["status"]==ea["status"]=="DESCRIPTIVE_HISTORY":
            # Use the fixed conservative unknown-loss convention.
            stress=(sum(r["net_pct"] for _,r in a if r["state"]=="KNOWN")-100*ea["unknown"])/ea["signals"]
            reason="PASS" if stress>0 and ea["adverse_rate_pct"]<=ep["adverse_rate_pct"] else "RISK_OR_RETURN"
        q=dict(choices[d])
        q["persistent_addition"]=list(q["persistent_addition"]) if reason=="PASS" else []
        q["pro_plus_persistent"]=list(q["pro"])+q["persistent_addition"]
        if len(q["pro_plus_persistent"])>2 or len(set(q["pro_plus_persistent"]))!=len(q["pro_plus_persistent"]):raise ValueError("cap")
        result[d]=q;reasons[d]=reason;support[d]=ea["signals"]
    return result,reasons,support

def run(dsn):
    raw,ix,days=load(dsn);top,eligible=top_pools(raw,ix,days);s=selections(top,days)
    parity=dict(raw_rows=len(raw),sessions=len(days),eligible=eligible,top300=len(top))
    for k in ("atr","energy","pro","exploratory_pair","missing_pro_features"):parity[k]=sum(len(v[k]) for v in s.values())
    if parity!=PARITY:raise ValueError("frozen parity")
    wanted={(d,c) for d in days for c in s[d]["atr"]}
    pool=top[top.core & top.atr_pct.le(.04)].copy()
    if len(pool)!=4288:raise ValueError("precap parity")
    subset=pool[[ (d,c) in wanted for d,c in zip(pool.day,pool.code) ]]
    if len(subset)!=493 or set(zip(subset.day,subset.code))!=wanted:raise ValueError("ATR identity")
    labels=paths(raw,ix,days,subset)
    choices={d:choose(d,s[d],labels) for d in days}
    mature=days[144:-H]
    bars=historical_rows(raw,s,days)
    outcomes={(d,c):dict(code=c,horizon=H,fee_bps_per_side=FEE,**outcome(d,c,days,bars,H,FEE)) for d in mature for c in s[d]["atr"]}
    gated,reasons,support=gate(mature,choices,outcomes)
    early={d for i,d in enumerate(days[:-H]) if days[i+H]<"20260101"}
    late={d for d in days[:-H] if d>="20260101"}
    periods={"all":mature,"early_purged":[d for d in mature if d in early],"2026_reviewed":[d for d in mature if d in late]}
    phases={}
    for k,ds in periods.items():
        unconditional=evaluate(ds,choices,outcomes);conditional=evaluate(ds,gated,outcomes)
        if unconditional["lanes"]["pro"]!=conditional["lanes"]["pro"]:raise ValueError("PRO identity")
        phases[k]=dict(unconditional=unconditional,conditional=conditional,
            reason_counts=dict(Counter(reasons[d] for d in ds)),
            allowed_additions=sum(len(gated[d]["persistent_addition"]) for d in ds),
            blocked_additions=sum(len(choices[d]["persistent_addition"])-len(gated[d]["persistent_addition"]) for d in ds),
            max_prior_addition_signals=max((support[d] for d in ds),default=0))
    if [phases["all"]["unconditional"]["lanes"][k]["selected"] for k in LANES]!=[493,90,37,39,129]:raise ValueError("sequence parity")
    return dict(status="PERSISTENT_GATE_RESEARCH_ONLY",cutoff=CUTOFF,parity=parity,phases=phases,horizon=H,fee_bps_per_side=FEE,
        independent_holdout=False,prospective_receipt=False,orders_enabled=False,live_adoption=False,strategy_adoption="HOLD",
        note="After reviewed hybrid outcome. Fixed prior sample floor (30 signals, 20 days, unknown <=5%) for both groups; allow additions only when conservative prior mean >0 and prior adverse rate no higher than PRO. Strict earlier fifth-close embargo. Counterfactual historical outcomes include rejected additions. No threshold sweep or live strategy.")

def self_test():
    from datetime import date,timedelta
    ds=[(date(2026,1,1)+timedelta(days=i)).strftime("%Y%m%d") for i in range(43)]
    c={d:dict(pro=["A"],persistent_addition=["B"]) for d in ds}
    def r(net):return dict(state="KNOWN",clean=net>=3,adverse=net<=-5,net_pct=net,mae_pct=-1.,mfe_pct=5.)
    o={(d,s):r(4.) for d in ds for s in ("A","B")}
    g,why,n=gate(ds,c,o)
    assert why[ds[34]]=="INSUFFICIENT" and n[ds[34]]==29
    assert why[ds[35]]=="PASS" and n[ds[35]]==30
    assert g[ds[35]]["pro_plus_persistent"]==["A","B"]
    changed=dict(o);changed[ds[35],"B"]=r(-50.)
    assert gate(ds,c,changed)[0][ds[35]]==g[ds[35]]
    bad={**o,**{(d,"B"):r(-5.) for d in ds[:30]}}
    assert gate(ds,c,bad)[1][ds[35]]=="RISK_OR_RETURN"
    assert all(g[d]["pro"]==c[d]["pro"] for d in ds)
    print("PERSISTENT_GATE_EMBARGO_SUPPORT_PRO_PRESERVATION_OK")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:self_test()
    else:
        try:print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
        except Exception as e:print("PERSISTENT_GATE_BLOCKED",type(e).__name__);raise SystemExit(1) from None
