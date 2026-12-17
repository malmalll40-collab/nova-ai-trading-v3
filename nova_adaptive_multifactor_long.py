"""Offline matched learning-window experiment; no production/DB authority."""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
import nova_adaptive_multifactor_v1 as v1
import nova_adaptive_multifactor_v2 as v2
import nova_atr_reversal_research as atr
import nova_atr_down_index_source as idx
import nova_composite_discovery as cd

WINDOWS={"short120":120,"medium480":480,"expanding":None}
ARMS=("momentum20",*WINDOWS,"cash")
POLICY=dict(version="MATCHED_LONG_ARCHIVE_LEARNING_V1",
    windows=WINDOWS,source="PINNED_2016_2026_FIXED_200_STOCK_PANEL",
    selection="V2_POOLED_GATE_UNCHANGED",historical_reuse=True,
    horizon=v1.HORIZON,holdout=v1.HOLDOUT,block=v1.BLOCK,
    v2_policy_sha256=v1.digest(v2.POLICY),**v1.SAFE)

def training(rows,start,window):
    mask=(rows.seq+v1.HORIZON<start)&np.isfinite(rows.net)&np.isfinite(rows.stress)
    if window is not None: mask &= rows.seq>=start-v1.HORIZON-window
    return rows.loc[mask]

def outcome(pick):
    return None if pick is None else (float(pick.net),float(pick.stress))

def evaluate(rows,days):
    first=len(days)-v1.HORIZON-v1.HOLDOUT
    stop=len(days)-v1.HORIZON
    v1.need(days==sorted(set(days)) and first>=480+v1.HORIZON+61,"HISTORY_TOO_SHORT")
    v1.need(set(rows.market)<=set(v1.MARKETS) and set(rows.regime)<=set("ADSV"),"ROW_SCOPE")
    v1.need(rows.day.isin(days).all() and rows.seq.eq(rows.day.map(dict(zip(days,range(len(days)))))).all(),"ROW_DATES")
    v1.need(not rows.duplicated(["market","day","code"]).any(),"ROW_DUPLICATES")
    v1.need(np.isfinite(rows[list(v1.FEATURES)]).all().all(),"FEATURE_VALUES")
    results={}
    fits=[]
    withheld=0
    for start in range(first,stop,v1.BLOCK):
        end=min(start+v1.BLOCK,stop)
        for market in v1.MARKETS:
            m=rows.loc[rows.market.eq(market)]
            q=m.loc[m.seq.between(start,end-1)].copy()
            models={a:v1.fit(training(m,start,w),500,60) for a,w in WINDOWS.items()}
            if q.empty or any(x is None for x in models.values()):
                withheld+=end-start
                continue
            for a,model in models.items():
                q[a],q[a+"_prob"]=v1.predict(model,q)
                fits.append(dict(market=market,block_start=days[start],arm=a,
                    train_rows=model["train_rows"],train_days=model["train_days"]))
            withheld+=end-start-q.day.nunique()
            for _,day in q.groupby("day",sort=True):
                v1.need(day.regime.nunique()==1,"REGIME_IDENTITY")
                picks={"momentum20":outcome(v2.choose(day,"ret20")),"cash":None}
                for a in WINDOWS: picks[a]=outcome(v2.choose(day,a,a+"_prob"))
                regime=day.regime.iloc[0]
                for scope in ("ALL/ALL",market+"/ALL","ALL/"+regime,market+"/"+regime):
                    dest=results.setdefault(scope,{a:[] for a in ARMS})
                    for a,x in picks.items(): dest[a].append(x)
    v1.need(bool(results),"NO_MATCHED_OPPORTUNITIES")
    return dict(v1.SAFE,state="HISTORICAL_EXPLORATORY_ONLY",approval="HOLD",
        policy=POLICY,policy_sha256=v1.digest(POLICY),source_sessions=len(days),
        evaluation_first=days[first],evaluation_last=days[stop-1],
        withheld_market_days=int(withheld),fit_coverage=fits,
        results={s:{a:v2.summarize(x) for a,x in d.items()} for s,d in results.items()},
        native_nova_comparison_verified=False)

def verify_inputs(root,recent,seed):
    # Explicit file and hash preflight before the expensive loaders.
    for year,pin in zip(range(2016,2024),cd.PINS):
        p=root/f"NOVA_KRX_{year}.zip"
        v1.need(p.is_file(),f"ANNUAL_MISSING_{year}")
        v1.need(cd.sha(p)==pin,f"ANNUAL_HASH_{year}")
    v1.need(recent.is_file(),"RECENT_MISSING")
    v1.need(cd.sha(recent)==cd.RECENT,"RECENT_HASH")
    v1.need(seed.is_file(),"INDEX_SEED_MISSING")
    v1.need(cd.sha(seed)==idx.SEED_SHA,"INDEX_SEED_HASH")

def run_local(root,recent,seed):
    verify_inputs(root,recent,seed)
    days,frames=cd.load(root,recent)
    # Existing loader reconstructs official historical index closes and
    # validates annual member hashes. Its stock cohort is not used here.
    _,old_days,old_idx,_,digests=atr.annual(root)
    v1.need(len(old_days)==1721 and old_days==days[:1721],"ANNUAL_CALENDAR")
    v1.need(all(digests.get(f"NOVA_KRX_{y}.zip")==p for y,p in zip(range(2016,2024),cd.PINS)),"ANNUAL_DIGESTS")
    recent_days=days[1721:]
    new_idx=idx.seed(seed.read_bytes(),recent_days)
    index={m:{**old_idx[m],**new_idx[m]} for m in v1.MARKETS}
    v1.need(len(days)==2450 and all(set(index[m])==set(days) for m in v1.MARKETS),"INDEX_COVERAGE")
    for frame in frames.values():
        # Match the legacy long archive loader numeric normalization.
        for k in ("open","high","low","close","vol","delta","shares","cap"):
            frame[k]=pd.to_numeric(frame[k].astype(str).str.replace(",","",regex=False),errors="coerce")
        v1.need(frame.code.nunique()<=100,"FIXED_PANEL")
    result=evaluate(v1.build_panel(frames,index,days),days)
    return dict(result,annual_sha256=digests,recent_sha256=cd.RECENT,index_seed_sha256=idx.SEED_SHA,
        cohort_initial=200,source_first=days[0],source_last=days[-1])

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--annual-root",required=True,type=Path)
    p.add_argument("--recent",required=True,type=Path)
    p.add_argument("--index-seed",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    try:
        result=run_local(a.annual_root,a.recent,a.index_seed)
        with a.output.open("x",encoding="utf-8") as f:
            json.dump(result,f,allow_nan=False,indent=2)
        print(json.dumps(dict(state=result["state"],results=result["results"]["ALL/ALL"]),allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(v1.SAFE,state="LONG_ARCHIVE_RESEARCH_BLOCKED",error_type=type(exc).__name__)))
        raise SystemExit(1) from None
