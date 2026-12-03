"""Hybrid X v2: interpretable quality factors and fixed ablations.

All rules are retrospective research hypotheses proposed after reviewing the
archive. No learned weights, probability claims, live decisions or orders.
"""
import argparse,json,os
import numpy as np
import pandas as pd
from research_energy_pro.historical_replay import load,top_pools,selections,PARITY
from research_energy_pro.manual_neon_outcome import bar_map
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.comparison import metrics

BASE=("five_core_matched","atr","energy","pro")
NEW=("density_rank","breakout_quality_rank","persistence_rank","quality_ensemble","pro_quality_fill","quality_regime")
LANES=BASE+NEW
H=5
FACTOR_NAMES=("density","quality","persistence")

def factors(b,benchmark):
    """Continuous completed daily bars; price-based proxies, not order flow."""
    if not b.index.is_unique or not b.index.is_monotonic_increasing:
        raise ValueError("chronology")
    b=b[["Open","High","Low","Close","Volume"]].astype(float)
    if not np.isfinite(b).all().all() or (b<=0).any().any() or (b.Low>b[["Open","Close"]].min(axis=1)).any() or (b.High<b[["Open","Close"]].max(axis=1)).any():
        raise ValueError("OHLCV")
    c=b.Close;prev=c.shift(1);r=c.pct_change(fill_method=None)
    # Directional efficiency and normalized relative volume on up sessions.
    efficiency=(c-c.shift(10))/c.diff().abs().rolling(10).sum().replace(0,np.nan)
    vol_ratio=b.Volume/b.Volume.shift(1).rolling(20).mean().replace(0,np.nan)
    density=(r.clip(-.15,.15)*vol_ratio.clip(0,3)).rolling(10).sum()/vol_ratio.clip(0,3).rolling(10).sum().replace(0,np.nan)
    # Close location / upper wick pressure and gap-adjusted daily body.
    spread=(b.High-b.Low).replace(0,np.nan)
    location=((c-b.Low)/spread).fillna(.5)
    wick=((b.High-b[["Open","Close"]].max(axis=1))/spread).fillna(0.)
    gap=(b.Open/prev-1).abs()
    quality=(location-wick).rolling(5).mean()-gap.rolling(5).mean()*5
    # Fraction of positive relative-return sessions, with directional efficiency.
    idx=benchmark.reindex(b.index).astype(float)
    relative=r-idx.pct_change(fill_method=None)
    wins=(relative>0).where(relative.notna()).rolling(20).mean()
    persistence=(efficiency.clip(-1,1)+2*wins-1)/2
    # Prior-session benchmark state; never use later daily close.
    p=idx.shift(1)
    ma20=p.rolling(20).mean();ma50=p.rolling(50).mean()
    trend_up=(p>ma20)&(ma20>ma50)&(p/p.shift(20)>1)
    vol=p.pct_change(fill_method=None).rolling(20).std(ddof=0)
    regime=trend_up&vol.le(.02)
    f=pd.DataFrame(dict(density=density,quality=quality,persistence=persistence,regime=regime),index=b.index)
    f["ready"]=(np.arange(len(b))>=50)&np.isfinite(f[list(FACTOR_NAMES)]).all(axis=1)&vol.notna()
    return f

def feature_map(raw,ix,days,top):
    seq={d:i for i,d in enumerate(days)}
    allowed=set(zip(top.day,top.code))
    benchmarks={}
    for market in ("KOSPI","KOSDAQ"):
        b=ix[ix.market.eq(market)].set_index("day").close.astype(float)
        if list(b.index)!=days or not np.isfinite(b).all() or not b.gt(0).all():raise ValueError("benchmark")
        b.index=pd.to_datetime(b.index,format="%Y%m%d")
        benchmarks[market]=b
    result={}
    for (market,code),q in raw[raw.ISU_CD.isin(top.code.unique())].groupby(["market","ISU_CD"],sort=False):
        q=q.sort_values("BAS_DD").copy()
        q["seq"]=q.BAS_DD.map(seq)
        q=q.rename(columns={"TDD_OPNPRC":"Open","TDD_HGPRC":"High","TDD_LWPRC":"Low","TDD_CLSPRC":"Close","ACC_TRDVOL":"Volume"})
        valid=q[["Open","High","Low","Close","Volume"]].gt(0).all(axis=1)&(q.Low<=q[["Open","Close"]].min(axis=1))&(q.High>=q[["Open","Close"]].max(axis=1))&(q.MKTCAP==q.Close*q.LIST_SHRS)&q.LIST_SHRS.gt(0)
        boundary=(q.seq.diff()!=1)|(q.LIST_SHRS!=q.LIST_SHRS.shift())|(q.Close-q.CMPPREVDD_PRC!=q.Close.shift())|~valid|~valid.shift(fill_value=False)
        for _,g in q[valid].groupby(boundary.cumsum()[valid]):
            if len(g)<51:continue
            b=g.set_index(pd.to_datetime(g.BAS_DD,format="%Y%m%d"))[["Open","High","Low","Close","Volume"]]
            f=factors(b,benchmarks[market])
            for d,a,z,p,r in f.loc[f.ready,[*FACTOR_NAMES,"regime"]].itertuples(name=None):
                k=(d.strftime("%Y%m%d"),code)
                if k in allowed:
                    if k in result:raise ValueError("duplicate feature")
                    result[k]=dict(density=float(a),quality=float(z),persistence=float(p),regime=bool(r))
    return result

def pick(top,days,base,fmap):
    by_day={d:q.to_dict("records") for d,q in top.groupby("day")}
    out={};coverage={"atr_eligible":0,"quality_ready":0}
    for d in days:
        # All ATR-eligible core candidates BEFORE the two-slot cap. Baselines
        # unchanged; missing new features never qualify for new picks.
        pool=[r for r in by_day.get(d,[]) if r["core"] and r["atr_pct"]<=.04]
        coverage["atr_eligible"]+=len(pool)
        rows=[dict(r,**fmap[(d,r["code"])]) for r in pool if (d,r["code"]) in fmap]
        coverage["quality_ready"]+=len(rows)
        a=pd.DataFrame(rows)
        s={k:list(base[d][k]) for k in BASE}
        s.update({k:[] for k in NEW})
        if len(a):
            for name in FACTOR_NAMES:
                s[name+"_rank" if name!="quality" else "breakout_quality_rank"]=a.sort_values([name,"turnover_log","code"],ascending=[False,False,True]).code.head(2).tolist()
            # Equal-weight daily cross-sectional ranks, no fitted thresholds.
            a["ensemble"]=a[list(FACTOR_NAMES)].rank(pct=True,method="average").mean(axis=1)
            # A rank alone is not a quality gate: require positive factors.
            q=a[(a.density>0)&(a.quality>0)&(a.persistence>0)].sort_values(["ensemble","turnover_log","code"],ascending=[False,False,True])
            s["quality_ensemble"]=q.code.head(2).tolist()
            s["quality_regime"]=q[q.regime].code.head(2).tolist()
            s["pro_quality_fill"]=list(dict.fromkeys(s["pro"]+q.code.tolist()))[:2]
        else:
            s["pro_quality_fill"]=list(s["pro"])
        allowed={r["code"] for r in by_day.get(d,[])}
        if any(len(v)>2 or len(v)!=len(set(v)) or not set(v)<=allowed for v in s.values()):raise ValueError("pool / cap")
        if not set(s["pro"])<=set(s["pro_quality_fill"]):raise ValueError("PRO changed")
        out[d]=s
    return out,coverage

def summarize(selected,days,bars,fee,period):
    out={}
    for lane in LANES:
        daily=[[outcome(d,c,days,bars,H,fee) for c in selected[d][lane]] for d in period]
        rows=[r for rr in daily for r in rr]
        if any(r["state"]=="PENDING" for r in rows):raise ValueError("pending")
        m=metrics(rows);known=[r for r in rows if r["state"]=="KNOWN"];slots=2*len(period);net=sum(r["net_pct"] for r in known)
        out[lane]=dict(**m,positive_known_pct=100*sum(r["net_pct"]>0 for r in known)/len(known) if known else None,
            signal_days=sum(bool(rr) for rr in daily),evaluation_days=len(period),
            net_per_slot_unknown_zero_pct=net/slots if slots else None,
            net_per_slot_unknown_minus100_pct=(net-100*m["unknown"])/slots if slots else None,
            adverse_per_slot_pct=100*m["adverse_conservative"]/slots if slots else None)
    return out

def run(dsn, *, snapshot=None):
    raw,ix,days=load(dsn) if snapshot is None else snapshot
    top,eligible=top_pools(raw,ix,days);base=selections(top,days)
    parity=dict(raw_rows=len(raw),sessions=len(days),eligible=eligible,top300=len(top))
    for key in ("atr","energy","pro","exploratory_pair","missing_pro_features"):parity[key]=sum(len(v[key]) for v in base.values())
    if parity!=PARITY:raise ValueError("baseline parity")
    fmap=feature_map(raw,ix,days,top)
    selected,coverage=pick(top,days,base,fmap)
    codes={c for s in selected.values() for v in s.values() for c in v}
    stocks={d:q.to_dict("records") for d,q in raw[raw.ISU_CD.isin(codes)].groupby("BAS_DD",sort=False)}
    bars=bar_map({d:stocks.get(d,[]) for d in days},days,codes)
    early=[d for i,d in enumerate(days[:-H]) if i>=144 and days[i+H]<"20260101"]
    late=[d for d in days[144:-H] if d>="20260101"]
    results={f"{fee}bps_per_side":{name:summarize(selected,days,bars,fee,ds) for name,ds in (("early_purged",early),("late_2026_reviewed",late))} for fee in (30,60)}
    return dict(status="HYBRID_X_V2_EXPLORATORY_ONLY",parity=parity,feature_rows=len(fmap),coverage=coverage,results=results,
        horizon=H,slots_per_day=2,independent_holdout=False,prospective_receipt=False,live_adoption=False,orders_enabled=False,
        note="Fixed interpretable factor ablations and equal rank weights. Reviewed periods, not independent holdout; no actual order flow, calibrated probabilities, portfolio returns or live proof. Missing features excluded only from experimental lanes. Prior-session regime overlay uses 2% daily index volatility ceiling; not a tuned parameter.")

def self_test():
    i=pd.bdate_range("2024-01-01",periods=120)
    c=pd.Series(100+np.arange(len(i))*.2+np.sin(np.arange(len(i))),index=i)
    b=pd.DataFrame(dict(Open=c-.1,High=c+1,Low=c-1,Close=c,Volume=1000+np.arange(len(i))*5))
    idx=pd.Series(100+np.arange(len(i))*.1,index=i)
    f=factors(b,idx)
    assert f.ready.iloc[60:].all()
    for n in (60,80,100):
        pd.testing.assert_frame_equal(f.iloc[:n],factors(b.iloc[:n],idx.iloc[:n]))
    changed=idx.copy();changed.iloc[80:]*=2
    pd.testing.assert_frame_equal(f.iloc[:80],factors(b,changed).iloc[:80])
    d="20260102";top=pd.DataFrame([dict(day=d,code=c,core=True,atr_pct=a,turnover_log=t) for c,a,t in [("000001",.03,20),("000002",.02,19),("000003",.03,18),("000004",.08,17)]])
    base={d:dict(five_core_matched=["000001","000002"],atr=["000001","000002"],energy=["000001"],pro=["000001"])}
    fmap={(d,c):dict(density=a,quality=a,persistence=a,regime=r) for c,a,r in [("000002",.2,False),("000003",.9,True),("000004",1.,True)]}
    out,coverage=pick(top,[d],base,fmap);s=out[d]
    assert s["pro"]==["000001"] and s["pro_quality_fill"]==["000001","000003"]
    assert s["quality_ensemble"]==["000003","000002"] and s["quality_regime"]==["000003"]
    assert s["density_rank"]==["000003","000002"] and coverage==dict(atr_eligible=3,quality_ready=2)
    assert pick(top,[d],base,{})[0][d]["pro_quality_fill"]==["000001"]
    print("HYBRID_X_V2_CAUSALITY_FACTOR_ABLATION_RISK_CAP_OK")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:self_test()
    else:
        try:print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
        except Exception as e:
            print("HYBRID_X_V2_BLOCKED:",type(e).__name__)
            raise SystemExit(1) from None
