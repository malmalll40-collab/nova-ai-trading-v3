"""Read-only historical screen; exploratory raw-price evidence, never live promotion."""
import json,os
from collections import defaultdict
import pandas as pd
from research_energy_pro.historical_replay import load
from research_tradingview.indicators import features,forward_returns,LANES,self_test

def replay(raw,indices,days):
    seq={d:i for i,d in enumerate(days)}
    results=defaultdict(list);coverage={"segments":0,"ready_bars":0,"missing_outcome":0}
    for (market,code),q in raw.groupby(["market","ISU_CD"],sort=False):
        q=q.sort_values("BAS_DD").copy()
        q["seq"]=q.BAS_DD.map(seq)
        q=q.rename(columns={"TDD_OPNPRC":"Open","TDD_HGPRC":"High","TDD_LWPRC":"Low","TDD_CLSPRC":"Close","ACC_TRDVOL":"Volume"})
        valid=q[["Open","High","Low","Close","Volume"]].gt(0).all(axis=1)&(q.Low<=q[["Open","Close"]].min(axis=1))&(q.High>=q[["Open","Close"]].max(axis=1))
        # Reject gaps, share changes and inconsistent previous closes, rather than bridge raw corporate actions.
        boundary=(q.seq.diff()!=1)|(q.LIST_SHRS!=q.LIST_SHRS.shift())|(q.Close-q.CMPPREVDD_PRC!=q.Close.shift())|~valid|~valid.shift(fill_value=False)
        benchmark=indices[indices.market.eq(market)].set_index("day").close
        benchmark.index=pd.to_datetime(benchmark.index,format="%Y%m%d")
        for _,g in q[valid].groupby(boundary.cumsum()[valid]):
            if len(g)<56:continue
            b=g.set_index(pd.to_datetime(g.BAS_DD,format="%Y%m%d"))[["Open","High","Low","Close","Volume"]]
            f=features(b,benchmark);r=forward_returns(b)
            coverage["segments"]+=1;coverage["ready_bars"]+=int(f.ready.sum())
            coverage["missing_outcome"]+=int((f.breakout&r.isna()).sum())
            for lane in LANES:
                # Explicit fixed split, never tune on the later period.
                for d,value in r[f[lane]&r.notna()].items():
                    period="early" if d.year<2026 else "late_2026"
                    results[(period,lane)].append(float(value))
    report={}
    for period in ("early","late_2026"):
        report[period]={}
        for lane in LANES:
            v=pd.Series(results[(period,lane)],dtype=float)
            report[period][lane]={"samples":len(v),"positive_net_pct":round(float((v>0).mean()*100),3) if len(v) else None,"mean_net_pct":round(float(v.mean()),4) if len(v) else None,"loss_3pct_pct":round(float((v<=-3).mean()*100),3) if len(v) else None}
    return {"status":"EXPLORATORY_HISTORICAL_ONLY","live_adoption":False,"orders_enabled":False,
            "coverage":coverage,"results":report,"notes":"Raw-price continuity checks are not independent corporate-action or calendar verification. Overlapping signals, no portfolio simulation, no liquidity/slippage proof. Monthly VWAP is daily typical-price approximation, not transaction VWAP. Fixed exploratory holdout, not prospective evidence."}

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:self_test()
    else:
        raw,ix,days=load(os.environ["NOVA_VOLUME_RESEARCH_DSN"])
        print(json.dumps(replay(raw,ix,days),ensure_ascii=False))
