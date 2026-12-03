"""Matched historical comparison: common universe, ranking, slots, execution and costs.
No prospective claim, no production adoption or DB writes.
"""
import argparse,json,math,os
import pandas as pd
from research_energy_pro.historical_replay import load,top_pools,selections,PARITY
from research_energy_pro.manual_neon_outcome import bar_map
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.comparison import metrics
from research_tradingview.indicators import features,LANES as TV_LANES

LANES=("five_core_matched","atr","energy","pro")+TV_LANES
H=5

def tv_flags(raw,indices,days,top):
    seq={d:i for i,d in enumerate(days)}
    allowed=set(zip(top.day,top.code))
    flags={};ready=set()
    for (market,code),q in raw[raw.ISU_CD.isin(top.code.unique())].groupby(["market","ISU_CD"],sort=False):
        q=q.sort_values("BAS_DD").copy()
        q["seq"]=q.BAS_DD.map(seq)
        q=q.rename(columns={"TDD_OPNPRC":"Open","TDD_HGPRC":"High","TDD_LWPRC":"Low","TDD_CLSPRC":"Close","ACC_TRDVOL":"Volume"})
        valid=q[["Open","High","Low","Close","Volume"]].gt(0).all(axis=1)&(q.Low<=q[["Open","Close"]].min(axis=1))&(q.High>=q[["Open","Close"]].max(axis=1))&(q.MKTCAP==q.Close*q.LIST_SHRS)&q.LIST_SHRS.gt(0)
        boundary=(q.seq.diff()!=1)|(q.LIST_SHRS!=q.LIST_SHRS.shift())|(q.Close-q.CMPPREVDD_PRC!=q.Close.shift())|~valid|~valid.shift(fill_value=False)
        benchmark=indices[indices.market.eq(market)].set_index("day").close
        benchmark.index=pd.to_datetime(benchmark.index,format="%Y%m%d")
        for _,g in q[valid].groupby(boundary.cumsum()[valid]):
            if len(g)<51:continue
            b=g.set_index(pd.to_datetime(g.BAS_DD,format="%Y%m%d"))[["Open","High","Low","Close","Volume"]]
            f=features(b,benchmark)
            for d,row in f.loc[f.ready,list(TV_LANES)].iterrows():
                key=(d.strftime("%Y%m%d"),code)
                if key not in allowed:continue
                ready.add(key)
                if row.any():flags[key]=set(row.index[row])
    return flags,ready

def choose(top,days,flags,ready):
    # The common pool is the already fixed NOVA top-300 population,
    # restricted to observations with complete inputs for both families.
    common=top[[ (d,c) in ready for d,c in zip(top.day,top.code)]].copy()
    nova=selections(common,days)
    pools={d:q.sort_values(["turnover_log","code"],ascending=[False,True]).code.tolist() for d,q in common.groupby("day")}
    out={}
    for d in days:
        pool=pools.get(d,[])
        out[d]={k:nova[d][k] for k in LANES[:4]}
        for lane in TV_LANES:
            out[d][lane]=[c for c in pool if lane in flags.get((d,c),set())][:2]
        if any(len(v)>2 or not set(v)<=set(pool) for v in out[d].values()):raise ValueError("common pool / cap")
    return out,len(common)

def summary(selected,days,bars,fee,period_days):
    result={}
    for lane in LANES:
        daily=[[outcome(d,c,days,bars,H,fee) for c in selected[d][lane]] for d in period_days]
        rows=[r for rr in daily for r in rr]
        if any(r["state"]=="PENDING" for r in rows):raise ValueError("pending")
        m=metrics(rows);known=[r for r in rows if r["state"]=="KNOWN"]
        result[lane]=dict(**m,positive_known_pct=100*sum(r["net_pct"]>0 for r in known)/len(known) if known else None,
            signal_days=sum(bool(rr) for rr in daily),evaluation_days=len(period_days),
            net_per_available_slot_unknown_zero_pct=sum(r["net_pct"] for r in known)/(2*len(period_days)) if period_days else None)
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
    selected,n=choose(top,days,flags,ready)
    codes={c for s in selected.values() for v in s.values() for c in v}
    stocks={d:q.to_dict("records") for d,q in raw[raw.ISU_CD.isin(codes)].groupby("BAS_DD",sort=False)}
    bars=bar_map({d:stocks.get(d,[]) for d in days},days,codes)
    # Exclude early signals whose exit would cross 2026 boundary; exclude last five sessions.
    early=[d for i,d in enumerate(days[:-H]) if i>=144 and days[i+H]<"20260101"]
    late=[d for d in days[144:-H] if d>="20260101"]
    result={f"{fee}bps_per_side":{name:summary(selected,days,bars,fee,ds) for name,ds in (("early_purged",early),("late_2026",late))} for fee in (30,60)}
    return dict(status="MATCHED_HISTORICAL_ONLY",parity=parity,common_pool_rows=n,excluded_input_rows=len(top)-n,
        original_nova_picks={k:sum(len(v[k]) for v in original.values()) for k in LANES[:4]},
        matched_nova_picks={k:sum(len(v[k]) for v in selected.values()) for k in LANES[:4]},results=result,
        horizon=H,slots_per_day=2,live_adoption=False,prospective_receipt=False,orders_enabled=False,
        note="Matched research 5-Core proxy and frozen ENERGY/PRO, not live NOVA. Common eligible top300, turnover rank, next-open/fifth-close, same continuity and exact fee. Correlated outcomes, no independent calendar, corporate-action, portfolio, liquidity or forward proof. TV rules independently implemented; no comparison with all TradingView strategies.")

def self_test():
    d="20260102"
    def row(c,t):return dict(day=d,code=c,core=True,turnover_log=t,atr_pct=.03,compression=.8,ret5=.01,range_ratio=.5,cmf_value=.2,ret20=.2)
    top=pd.DataFrame([row("000001",20.),row("000002",19.),row("000003",18.),row("000004",17.)])
    ready={(d,c) for c in ("000002","000003","000004")}
    flags={k:set(TV_LANES) for k in ready}
    s,n=choose(top,[d],flags,ready)
    assert n==3 and s[d]["five_core_matched"]==s[d]["pro"]==s[d]["breakout"]==["000002","000003"]
    assert all("000001" not in x for x in s[d].values())
    print("MATCHED_POOL_AND_RANK_TEST_OK")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:self_test()
    else:
        try:print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
        except Exception as e:
            print("MATCHED_COMPARISON_BLOCKED:",type(e).__name__)
            raise SystemExit(1) from None
