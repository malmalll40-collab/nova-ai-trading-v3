"""Fixed descriptive rank/regime diagnostics on reviewed history only.
No candidate selection, threshold fitting, or changes to frozen selector.
"""
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.comparison import metrics

LANES=("five_core_matched","atr","energy","pro")
H=5
FEE=60

def report(selected,days,bars,contexts,markets):
    if days!=sorted(set(days)) or not days:raise ValueError("calendar")
    out={}
    split=int(len(days)*.7)
    for phase,ds in (("all_mature",days[:-H]),("earlier_purged",days[:max(0,split-H)]),("later_reviewed",days[split:-H])):
        groups={}
        for d in ds:
            for lane in LANES:
                picks=selected[d][lane]
                if len(picks)>2 or len(picks)!=len(set(picks)):raise ValueError("rank")
                for rank,c in enumerate(picks,1):
                    m=markets.get((d,c),"UNKNOWN")
                    if m not in ("KOSPI","KOSDAQ","UNKNOWN"):raise ValueError("market")
                    trend,vol=contexts.get(d,{}).get(m,("UNKNOWN","UNKNOWN"))
                    if trend not in ("UP","DOWN","SIDEWAYS","UNKNOWN") or vol not in ("HIGH","NORMAL","UNKNOWN"):raise ValueError("regime")
                    r=outcome(d,c,days,bars,H,FEE)
                    for key in ((lane,"rank",str(rank)),(lane,"trend",trend),(lane,"market_trend",m+":"+trend),(lane,"volatility",vol)):
                        groups.setdefault(key,[]).append((d,r))
        rows=[]
        for (lane,axis,bucket),pairs in sorted(groups.items()):
            rs=[r for _,r in pairs];m=metrics(rs);known=[r for r in rs if r["state"]=="KNOWN"]
            nd=len({d for d,_ in pairs})
            rows.append(dict(strategy=lane,dimension=axis,bucket=bucket,signal_days=nd,
                sample_status="DESCRIPTIVE_ONLY" if m["mature"]>=30 and nd>=20 else "INSUFFICIENT",
                clean_failed_known=sum(not r["clean"] for r in known),
                negative_net_known=sum(r["net_pct"]<0 for r in known),**m))
        out[phase]=dict(sessions=len(ds),segments=rows)
    return dict(status="FIXED_RANK_REGIME_DIAGNOSTICS",phases=out,horizon=H,fee_bps_per_side=FEE,
                retrospective_only=True,independent_holdout=False,strategy_adoption="HOLD",orders_enabled=False,
                note="Rank is lane selection order, not a new scoring model. Groups overlap across dimensions; no tuning or formal evidence.")

def self_test():
    from datetime import date,timedelta
    ds=[(date(2026,1,1)+timedelta(days=i)).strftime("%Y%m%d") for i in range(12)]
    s={d:{k:["000001","000002"] for k in LANES} for d in ds}
    b={(d,c):dict(open=100,high=110,low=99,close=105,delta=0,shares=1000,volume=100) for d in ds for c in ("000001","000002")}
    ctx={d:{"KOSPI":("SIDEWAYS","NORMAL"),"KOSDAQ":("UP","HIGH")} for d in ds}
    m={(d,c):("KOSPI" if c=="000001" else "KOSDAQ") for d in ds for c in ("000001","000002")}
    x=report(s,ds,b,ctx,m)
    z=[r for r in x["phases"]["all_mature"]["segments"] if r["strategy"]=="pro"]
    assert next(r for r in z if r["dimension"]=="rank" and r["bucket"]=="1")["mature"]==7
    assert next(r for r in z if r["dimension"]=="trend" and r["bucket"]=="SIDEWAYS")["mature"]==7
    assert all(r["sample_status"]=="INSUFFICIENT" for r in z)
    assert x["strategy_adoption"]=="HOLD" and not x["orders_enabled"]
    print("RANK_REGIME_SYNTHETIC_OK")
if __name__=="__main__":self_test()
