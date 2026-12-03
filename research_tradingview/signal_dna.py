"""Signal DNA v1: diagnostic, retrospective matched-cohort analysis.

The archive has already been reviewed repeatedly. No independent holdout,
no probability calibration, no live adoption. No outcome-driven thresholds.
"""
import argparse,json,os,math
from collections import defaultdict
import numpy as np
import pandas as pd
from research_energy_pro.historical_replay import load,top_pools,selections,PARITY
from research_energy_pro.selector import THRESHOLDS
from research_energy_pro.manual_neon_outcome import bar_map
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.comparison import metrics

H=5
FEE=60
FIELDS=("atr_pct","compression","ret5","ret20","range_ratio","cmf_value","ret10","volume5_vs20","volume10_vs20","close_location5","relative5","relative10","relative20")
CONDS=("compression","positive5","range","cmf","momentum20")

def path_features(b,index):
    if not b.index.is_unique or not b.index.is_monotonic_increasing:raise ValueError("chronology")
    b=b[["Open","High","Low","Close","Volume"]].astype(float)
    if not np.isfinite(b).all().all() or (b<=0).any().any() or (b.Low>b[["Open","Close"]].min(axis=1)).any() or (b.High<b[["Open","Close"]].max(axis=1)).any():raise ValueError("OHLCV")
    c=b.Close;v=b.Volume;idx=index.reindex(b.index)
    # Compare recent volume to the preceding 20 sessions, not future data.
    spread=(b.High-b.Low).replace(0,np.nan)
    loc=((c-b.Low)/spread).fillna(.5)
    f=pd.DataFrame({"ret10":c/c.shift(10)-1,
       "volume5_vs20":v.rolling(5).mean()/v.shift(5).rolling(20).mean(),
       "volume10_vs20":v.rolling(10).mean()/v.shift(10).rolling(20).mean(),
       "close_location5":loc.rolling(5).mean()},index=b.index)
    for n in (5,10,20):f["relative"+str(n)]=c/c.shift(n)-idx/idx.shift(n)
    return f.replace([np.inf,-np.inf],np.nan)

def collect_paths(raw,ix,days,wanted):
    seq={d:i for i,d in enumerate(days)}
    codes={c for d,c in wanted};out={}
    benches={}
    for m in ("KOSPI","KOSDAQ"):
        a=ix[ix.market.eq(m)].sort_values("day").set_index("day").close.astype(float)
        if list(a.index)!=days or not np.isfinite(a).all() or not a.gt(0).all():raise ValueError("index")
        a.index=pd.to_datetime(a.index,format="%Y%m%d");benches[m]=a
    for (m,c),q in raw[raw.ISU_CD.isin(codes)].groupby(["market","ISU_CD"],sort=False):
        q=q.sort_values("BAS_DD").copy();q["seq"]=q.BAS_DD.map(seq)
        q=q.rename(columns={"TDD_OPNPRC":"Open","TDD_HGPRC":"High","TDD_LWPRC":"Low","TDD_CLSPRC":"Close","ACC_TRDVOL":"Volume"})
        valid=q[["Open","High","Low","Close","Volume"]].gt(0).all(axis=1)&(q.Low<=q[["Open","Close"]].min(axis=1))&(q.High>=q[["Open","Close"]].max(axis=1))&(q.MKTCAP==q.Close*q.LIST_SHRS)&q.LIST_SHRS.gt(0)
        boundary=(q.seq.diff()!=1)|(q.LIST_SHRS!=q.LIST_SHRS.shift())|(q.Close-q.CMPPREVDD_PRC!=q.Close.shift())|~valid|~valid.shift(fill_value=False)
        for _,g in q[valid].groupby(boundary.cumsum()[valid]):
            if len(g)<31:continue
            b=g.set_index(pd.to_datetime(g.BAS_DD,format="%Y%m%d"))[["Open","High","Low","Close","Volume"]]
            f=path_features(b,benches[m]).dropna()
            for d,row in f.iterrows():
                key=(d.strftime("%Y%m%d"),c)
                if key in wanted:
                    if key in out:raise ValueError("duplicate path")
                    out[key]=dict(market=m,**{k:float(v) for k,v in row.items()})
    return out

def bits(r):
    a,b,c=THRESHOLDS
    return dict(compression=r["compression"]<1,positive5=r["ret5"]>0,
        range=bool(pd.notna(r["range_ratio"]) and r["range_ratio"]<a),
        cmf=r["cmf_value"]>b,momentum20=r["ret20"]>c)

def frozen_rule(r,drop=None):
    f=bits(r)
    if pd.isna(r["range_ratio"]):return False
    # Remove one required gate or relax the two-of-three to one-of-two.
    # For PRO vote ablations also report strict two-of-two separately.
    return all(f[k] for k in ("compression","positive5") if k!=drop) and sum(f[k] for k in ("range","cmf","momentum20") if k!=drop)>=(1 if drop in ("range","cmf","momentum20") else 2)

def strict_vote_rule(r,drop):
    f=bits(r)
    return pd.notna(r["range_ratio"]) and f["compression"] and f["positive5"] and all(f[k] for k in ("range","cmf","momentum20") if k!=drop)

def partition(rows):
    known=[r for r in rows if r["outcome"]["state"]=="KNOWN"]
    # Clean: net >=3% and MAE >-5%. Adverse: net or MAE <=-5%.
    # The groups are disjoint; neither group is treated as a classifier.
    return {"clean":[r for r in known if r["outcome"]["clean"]],
            "adverse":[r for r in known if r["outcome"]["adverse"]],
            "other":[r for r in known if not (r["outcome"]["clean"] or r["outcome"]["adverse"])],
            "unknown":[r for r in rows if r["outcome"]["state"]=="UNKNOWN"]}

def medians(rows):
    out={}
    for key in FIELDS:
        a=[float(r[key]) for r in rows if key in r and pd.notna(r[key]) and math.isfinite(float(r[key]))]
        out[key]={"n":len(a),"median":float(np.median(a)) if a else None,
                  "q25":float(np.quantile(a,.25)) if a else None,"q75":float(np.quantile(a,.75)) if a else None}
    return out

def stat(rows):
    o=[r["outcome"] for r in rows];m=metrics(o);k=[r for r in o if r["state"]=="KNOWN"]
    return dict(**m,positive_known_pct=100*sum(r["net_pct"]>0 for r in k)/len(k) if k else None,
        signal_days=len({r["day"] for r in rows}))

def condition_report(rows):
    result={}
    for key in CONDS:
        yes=[r for r in rows if bits(r)[key]];no=[r for r in rows if not bits(r)[key]]
        result[key]=dict(pass_=stat(yes),fail=stat(no))
    return result

def evaluate(rows,days,base):
    groups=partition(rows)
    # Diagnostic all pre-cap ATR candidates; separately preserve frozen top2
    # membership for the like-for-like original strategy and ablations.
    atr=[r for r in rows if r["code"] in base[r["day"]]["atr"]]
    pro=[r for r in atr if r["code"] in base[r["day"]]["pro"]]
    if {(r["day"],r["code"]) for r in atr if frozen_rule(r)}!={(r["day"],r["code"]) for r in pro}:raise ValueError("frozen PRO parity")
    ablations={"pro":stat(pro)}
    for k in CONDS:
        ablations["relax_"+k]=stat([r for r in atr if frozen_rule(r,k)])
        if k in ("range","cmf","momentum20"):
            ablations["strict_without_"+k]=stat([r for r in atr if strict_vote_rule(r,k)])
    return dict(evaluation_days=len(days),precap=stat(rows),frozen_atr=stat(atr),frozen_pro=stat(pro),
        outcome_groups={k:{"count":len(v),"features":medians(v)} for k,v in groups.items()},
        pro_outcome_groups={k:{"count":len(v),"features":medians(v)} for k,v in partition(pro).items()},
        condition_diagnostics=condition_report(rows),ablations=ablations)

def run(dsn, *, snapshot=None):
    raw,ix,days=load(dsn) if snapshot is None else snapshot;top,eligible=top_pools(raw,ix,days);base=selections(top,days)
    parity=dict(raw_rows=len(raw),sessions=len(days),eligible=eligible,top300=len(top))
    for key in ("atr","energy","pro","exploratory_pair","missing_pro_features"):parity[key]=sum(len(v[key]) for v in base.values())
    if parity!=PARITY:raise ValueError("baseline parity")
    pool=top[top.core & top.atr_pct.le(.04)].copy()
    if len(pool)!=4288:raise ValueError("precap parity")
    wanted=set(zip(pool.day,pool.code));paths=collect_paths(raw,ix,days,wanted)
    codes={c for _,c in wanted}
    stocks={d:q.to_dict("records") for d,q in raw[raw.ISU_CD.isin(codes)].groupby("BAS_DD",sort=False)}
    bars=bar_map({d:stocks.get(d,[]) for d in days},days,codes)
    early=[d for i,d in enumerate(days[:-H]) if i>=144 and days[i+H]<"20260101"]
    late=[d for d in days[144:-H] if d>="20260101"]
    result={}
    for name,ds in (("early_purged",early),("late_2026_reviewed",late)):
        rows=[]
        for r in pool[pool.day.isin(ds)].to_dict("records"):
            d,c=r["day"],r["code"];o=outcome(d,c,days,bars,H,FEE)
            if o["state"]=="PENDING":raise ValueError("pending")
            rows.append(dict(r,**paths.get((d,c),{}),outcome=o))
        result[name]=evaluate(rows,ds,base)
    return dict(status="SIGNAL_DNA_V1_DIAGNOSTIC_ONLY",parity=parity,precap_rows=len(pool),path_ready=len(paths),
        results=result,horizon=H,fee_bps_per_side=FEE,live_adoption=False,independent_holdout=False,prospective_receipt=False,orders_enabled=False,
        note="Descriptive conditional associations, not causal effects. 5/10/20-session completed-bar paths, fixed thresholds, two reviewed periods. Precap rows are not executable portfolio picks. Ablations preserve frozen ATR top2. Unknown outcomes not silently removed from conservative metrics. No new signal promoted, no trained model or independent prospective proof.")

def self_test():
    i=pd.bdate_range("2024-01-01",periods=70)
    c=pd.Series(100+np.arange(len(i))*.2,index=i)
    b=pd.DataFrame(dict(Open=c,High=c+1,Low=c-1,Close=c,Volume=1000+np.arange(len(i))*5))
    idx=pd.Series(100+np.arange(len(i))*.1,index=i)
    f=path_features(b,idx)
    for n in (35,50,60):pd.testing.assert_frame_equal(f.iloc[:n],path_features(b.iloc[:n],idx.iloc[:n]))
    r=dict(compression=.8,ret5=.01,range_ratio=.5,cmf_value=.2,ret20=.05)
    assert frozen_rule(r) and strict_vote_rule(r,"momentum20")
    assert not frozen_rule(dict(r,compression=1.1))
    assert frozen_rule(dict(r,compression=1.1),"compression")
    assert not frozen_rule(dict(r,range_ratio=None))
    o=dict(state="KNOWN",net_pct=4.,mae_pct=-1.,mfe_pct=5.,clean=True,adverse=False)
    row=dict(r,day="20260102",code="000001",outcome=o)
    z=evaluate([row],["20260102"],{"20260102":{"atr":["000001"],"pro":["000001"]}})
    assert z["outcome_groups"]["clean"]["count"]==1 and z["frozen_pro"]["known"]==1
    assert partition([dict(row,outcome={"state":"UNKNOWN"})])["unknown"]
    print("SIGNAL_DNA_CAUSAL_PATH_FROZEN_PARITY_AND_OUTCOME_TEST_OK")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:self_test()
    else:
        try:print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
        except Exception as e:
            print("SIGNAL_DNA_BLOCKED:",type(e).__name__)
            raise SystemExit(1) from None
