"""Private historical replay of the frozen selector; not prospective evidence."""
import argparse,json,math,os
from datetime import date
import pandas as pd
from research_energy_pro.cloud_runner import archive,checked_calendar,check_files,conn,identity,verify_snapshot
from research_energy_pro.feature_bridge import compute,index_inputs
from research_energy_pro.selector import select
from research_energy_pro.contextual_comparison import baseline,contexts
from research_energy_pro.manual_neon_outcome import bar_map
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.adaptive import replay,score,LANES,H,FEE
from research_energy_pro.tiered_policy import analyze as tiered_analysis
from research_energy_pro.robustness import report as robustness_report
from research_energy_pro.rank_regime_report import report as rank_regime_report
from research_energy_pro.filter_policy_report import report as filter_policy_report

CUTOFF="20261127"
PARITY=dict(raw_rows=2001160,sessions=731,eligible=1015062,top300=176100,atr=493,energy=178,pro=90,exploratory_pair=53,missing_pro_features=0)

def load(dsn):
    check_files()
    with conn(dsn,"nova_research") as c:
        identity(c,"nova_research")
        seed=bytes(c.execute("SELECT body FROM nova_energy_pro_draft.private_seed WHERE id='index_20261125'").fetchone()[0])
        ix,days=checked_calendar(seed,CUTOFF)
        stocks=[];indices=[]
        for d in days:
            if d<="20261125":continue
            iso=date.fromisoformat(d).isoformat()
            m=c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(iso,)).fetchone()
            if not m:raise ValueError("missing snapshot")
            s=c.execute("SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code",(iso,)).fetchall()
            i=c.execute("SELECT market,payload FROM nova_volume_stage.market_index WHERE day=%s ORDER BY market",(iso,)).fetchall()
            a,b=verify_snapshot(d,m[0],s,i);stocks.extend(a);indices.extend(b)
    raw=pd.concat([archive(dsn),pd.DataFrame(stocks)],ignore_index=True)
    ix=pd.concat([ix,pd.DataFrame(indices).assign(close=lambda x:x.close.astype(float))],ignore_index=True)
    if raw.duplicated(["BAS_DD","ISU_CD"]).any() or sorted(raw.BAS_DD.unique())!=days or ix.duplicated(["day","market"]).any():
        raise ValueError("archive identity")
    if not raw.groupby("BAS_DD").market.nunique().eq(2).all():raise ValueError("market coverage")
    return raw,ix,days

def top_pools(raw,ix,days):
    idx,_=index_inputs(ix,days)
    # Independent symbol histories; bounded chunks avoid holding all indicators in memory.
    parts=[];eligible=0
    for m in ("KOSPI","KOSDAQ"):
        r=raw[raw.market.eq(m)]
        symbols=sorted(r.ISU_CD.unique())
        for i in range(0,len(symbols),100):
            q=compute(r[r.ISU_CD.isin(symbols[i:i+100])],idx[idx.market.eq(m)],days)
            eligible+=len(q)
            parts.append(q.sort_values(["day","turnover_log","code"],ascending=[True,False,True]).groupby("day",sort=False).head(300))
    q=pd.concat(parts,ignore_index=True)
    top=q.sort_values(["day","turnover_log","code"],ascending=[True,False,True]).groupby("day",sort=False).head(300)
    return top,eligible

def selections(top,days):
    result={}
    for d,q in top.groupby("day",sort=True):
        rows=q.to_dict("records")
        for r in rows:
            if not math.isfinite(r["range_ratio"]):r["range_ratio"]=None
        s=select(d,rows)
        result[d]=dict(s,five_core_matched=baseline(dict(feature_rows=rows)))
    return {d:result.get(d,dict(atr=[],energy=[],pro=[],exploratory_pair=[],five_core_matched=[],missing_pro_features=[])) for d in days}

def historical_rows(raw,selected,days):
    codes={c for s in selected.values() for lane in LANES for c in s[lane]}
    subset=raw[raw.ISU_CD.isin(codes)]
    stocks={d:q.to_dict("records") for d,q in subset.groupby("BAS_DD",sort=False)}
    return bar_map({d:stocks.get(d,[]) for d in days},days,codes)

def summarize(selected,days,bars,context):
    # Internal adapter uses replay's record schema; never persisted as a draft.
    rows=[];base={};by_lane={}
    for d in days:
        s=selected[d]
        by_lane[d]={lane:[dict(code=c,horizon=H,fee_bps_per_side=FEE,**outcome(d,c,days,bars,H,FEE)) for c in s[lane]] for lane in LANES}
        base[d]=by_lane[d]["five_core_matched"]
        rows.append(dict(day=d,strategies={lane:by_lane[d][lane] for lane in LANES[1:]}))
    r=replay(dict(results=rows,draft_count=len(rows),prospective_receipt=False,orders_enabled=False),days,base,context)
    trace={x["day"]:x["lane"] for x in r["policy_trace"]}
    split=int(len(days)*.7)
    phases={}
    for name,ds in (("all_mature",days[:-H]),("earlier_70pct_purged",days[:max(0,split-H)]),("later_30pct_reviewed",days[split:-H])):
        m={lane:score([(d,by_lane[d][lane]) for d in ds]) for lane in LANES}
        m["adaptive"]=score([(d,by_lane[d][trace[d]]) for d in ds])
        m["policy_days"]={lane:sum(trace[d]==lane for d in ds) for lane in LANES}
        phases[name]=m
    return dict(phases=phases,tiered_research=tiered_analysis(by_lane,days,context),policy_reasons=r["policy_reasons"],evaluation_sessions=len(days),
                horizon=H,fee_bps_per_side=FEE,split="70/30 chronological descriptive split; earlier outcomes crossing split excluded",
                retrospective_only=True,independent_holdout=False,prospective_receipt=False,
                strategy_adoption="HOLD",orders_enabled=False,portfolio_return=False)

def run(dsn):
    raw,ix,days=load(dsn)
    top,eligible=top_pools(raw,ix,days)
    s=selections(top,days)
    actual=dict(raw_rows=len(raw),sessions=len(days),eligible=eligible,top300=len(top))
    for key in ("atr","energy","pro","exploratory_pair","missing_pro_features"):
        actual[key]=sum(len(x[key]) for x in s.values())
    if actual!=PARITY:
        # Report aggregate mismatches only; no output performance on parity failure.
        return dict(status="PARITY_MISMATCH",actual=actual,expected=PARITY,orders_enabled=False,prospective_receipt=False)
    eval_days=days[144:]
    if any(s[d][lane] for d in days[:144] for lane in LANES):raise ValueError("warmup selection")
    bars=historical_rows(raw,s,days)
    ctx={d:contexts(ix,days,d) for d in eval_days}
    report=summarize(s,eval_days,bars,ctx)
    wanted={(d,c) for d in eval_days for lane in LANES for c in s[d][lane]}
    market_map={(r.BAS_DD,r.ISU_CD):r.market for r in raw[raw.ISU_CD.isin({c for _,c in wanted})][["BAS_DD","ISU_CD","market"]].itertuples(index=False) if (r.BAS_DD,r.ISU_CD) in wanted}
    return dict(status="HISTORICAL_REPLAY_ONLY",parity=actual,robustness=robustness_report(s,eval_days,bars,ctx),rank_regime=rank_regime_report(s,eval_days,bars,ctx,market_map),filter_factorial=filter_policy_report(s,eval_days,bars,ctx,market_map),**report)

def self_test():
    from datetime import timedelta
    days=[(date(2026,1,1)+timedelta(days=i)).strftime("%Y%m%d") for i in range(28)]
    def feature(d,c,turn,atr):
        return dict(day=d,code=c,core=True,turnover_log=turn,atr_pct=atr,compression=.8,ret5=.01,range_ratio=.5,cmf_value=.2,ret20=.2)
    top=pd.DataFrame([feature(d,"000001",12,.05) for d in days]+[feature(d,"000002",11,.03) for d in days])
    s=selections(top,days)
    assert s[days[0]]["five_core_matched"]==["000001","000002"] and s[days[0]]["pro"]==["000002"]
    bars={(d,c):dict(open=100,high=110,low=99,close=105,delta=5 if i==0 else 0,shares=1000,volume=100) for i,d in enumerate(days) for c in ("000001","000002")}
    ctx={d:dict(KOSPI=("UP","NORMAL"),KOSDAQ=("UP","NORMAL")) for d in days}
    a=summarize(s,days,bars,ctx)
    assert a["phases"]["all_mature"]["five_core_matched"]["mature"]==46
    assert a["phases"]["all_mature"]["pro"]["mature"]==23
    assert a["phases"]["earlier_70pct_purged"]["five_core_matched"]["recorded_days"]==14
    assert a["phases"]["later_30pct_reviewed"]["five_core_matched"]["recorded_days"]==4
    assert a["retrospective_only"] and not a["independent_holdout"] and not a["orders_enabled"]
    print("HISTORICAL_REPLAY_SYNTHETIC_OK; no archive results claimed")

def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:self_test();return
    try:
        result=run(os.environ["NOVA_VOLUME_RESEARCH_DSN"])
        print(json.dumps(result,allow_nan=False))
        if result["status"]!="HISTORICAL_REPLAY_ONLY":raise SystemExit(1)
    except Exception as e:
        print("HISTORICAL_REPLAY_BLOCKED:",type(e).__name__);raise SystemExit(1) from None
if __name__=="__main__":main()
