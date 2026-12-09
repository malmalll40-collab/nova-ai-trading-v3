"""Offline fixed-rule regime rescue and missed-winner audit; never live signals.
Historical reuse, not an independent holdout or production parity.
"""
import argparse
import json
import zipfile
from collections import defaultdict
import numpy as np
import pandas as pd
from nova_rebound_entry_research import (
    STOCK_SHA, INDEX_SHA, MARKETS, COLS, NAMES, file_sha, panel, segments, require,
)
from nova_regime_breakout_research import regimes

HORIZON = 5
WARMUP = 145
METHODS = ("baseline_proxy", "down_reclaim", "side_release", "combined_proxy")

def candidates(g, state):
    c = g.close
    prev = c.shift()
    atr = pd.concat([g.high-g.low, (g.high-prev).abs(), (g.low-prev).abs()], axis=1).max(axis=1).rolling(14).mean()
    e20 = c.ewm(span=20, adjust=False).mean()
    vratio = g.vol / g.vol.shift().rolling(20).mean()
    prior_high = g.high.shift().rolling(20).max()
    baseline = (c > prior_high) & (vratio >= 1.2)
    risk = (atr/c).between(.003,.05) & (c <= e20 + 2*atr)
    # Fixed exploratory hypotheses; no same-day index information.
    down = (state == "D") & risk & (prev <= e20.shift()) & (c > e20) & (c > prev) & (vratio >= 1.2)
    width = 4*c.rolling(20).std(ddof=0)/c.rolling(20).mean()
    quiet = width.shift() <= width.shift().rolling(60).quantile(.25)
    side = (state == "S") & risk & quiet & (c > g.high.shift().rolling(10).max()) & (vratio >= 1.2)
    out = pd.DataFrame(dict(baseline_proxy=baseline,down_reclaim=down,side_release=side))
    out["combined_proxy"] = baseline | down | side
    return out.fillna(False)

def blank():
    return dict(eligible=0, known_opportunities=0, unknown_opportunities=0,
                clean_opportunities=0, signals=0, known_signals=0,
                unknown_signals=0, captured_clean=0, missed_clean=0,
                entries=0, resolved=0, unresolved=0, wins=0, clean_entries=0,
                adverse=0, stress_sum=0.0, net_sum=0.0)

def outcome(g, i):
    # Only a complete five-session continuous segment can be resolved.
    if i+HORIZON >= len(g):
        return None
    entry = float(g.open.iloc[i+1])
    exit_ = float(g.close.iloc[i+HORIZON])
    mae = (float(g.low.iloc[i+1:i+HORIZON+1].min())/entry-1)*100
    net = (exit_*(1-.0015)/(entry*(1+.0015))-1)*100
    stress = (exit_*(1-.003)/(entry*(1+.003))-1)*100
    return net, stress, mae

def replay(g, states, stats, last):
    if len(g) < WARMUP:
        return
    state = g.day.map(states)
    require(state.notna().all(), "REGIME_SCOPE")
    masks = candidates(g, state)
    code = g.code.iloc[0]
    for i in range(WARMUP-1, len(g)):
        regime = state.iloc[i]
        if regime not in ("D","S","A","V"):
            continue
        day = str(g.day.iloc[i])
        seq = int(g.seq.iloc[i])
        result = outcome(g,i)
        clean = result is not None and result[0] >= 3 and result[2] > -5
        for method in METHODS:
            selected = bool(masks[method].iloc[i])
            # Dedup across regimes and segment boundaries, not separately per label.
            key = (code,method)
            admitted = selected and seq > last.get(key,-1)
            if admitted:
                last[key] = seq+HORIZON
            for group in ("all",regime,day[:4],regime+"_"+day[:4]):
                q = stats[(method,group)]
                q["eligible"] += 1
                q["known_opportunities"] += int(result is not None)
                q["unknown_opportunities"] += int(result is None)
                q["clean_opportunities"] += int(clean)
                q["signals"] += int(selected)
                q["known_signals"] += int(selected and result is not None)
                q["unknown_signals"] += int(selected and result is None)
                q["captured_clean"] += int(selected and clean)
                q["missed_clean"] += int(not selected and clean)
                if not admitted:
                    continue
                q["entries"] += 1
                if result is None:
                    q["unresolved"] += 1
                    continue
                net,stress,mae = result
                q["resolved"] += 1
                q["wins"] += int(net>0)
                q["clean_entries"] += int(clean)
                q["adverse"] += int(mae<=-5)
                q["net_sum"] += net
                q["stress_sum"] += stress

def summary(q):
    require(q["eligible"] == q["known_opportunities"]+q["unknown_opportunities"]
            and q["signals"] == q["known_signals"]+q["unknown_signals"]
            and q["clean_opportunities"] == q["captured_clean"]+q["missed_clean"]
            and q["entries"] == q["resolved"]+q["unresolved"], "DENOMINATORS")
    def pct(n,d):
        return 100*n/d if d else None
    # Unknowns never counted as zero return or a successful trade.
    return dict(q, clean_signal_precision_known_pct=pct(q["captured_clean"],q["known_signals"]),
                clean_signal_precision_lower_pct=pct(q["captured_clean"],q["signals"]),
                clean_recall_known_pct=pct(q["captured_clean"],q["clean_opportunities"]),
                resolved_mean_stress_pct=q["stress_sum"]/q["resolved"] if q["resolved"]>=10 else None,
                unknown_minus100_sensitivity_pct=(q["stress_sum"]-100*q["unresolved"])/q["entries"] if q["entries"]>=10 else None,
                adverse_resolved_pct=pct(q["adverse"],q["resolved"]),
                sparse_resolved_sample=q["resolved"]<10)

def audit(stock_zip,index_csv,panel_offset=100):
    require(file_sha(stock_zip)==STOCK_SHA and file_sha(index_csv)==INDEX_SHA,"SOURCE_HASH")
    index=pd.read_csv(index_csv,dtype={"day":str})
    days=sorted(index.day.unique())
    require(len(days)==729 and days[0]=="20231127" and days[-1]=="20261125","CALENDAR")
    states=regimes(index,days)
    report={}
    with zipfile.ZipFile(stock_zip) as z:
        for market in MARKETS:
            files=sorted(n for n in z.namelist() if n.startswith(market+"_") and n.endswith(".csv"))
            require(len(files)==4,"ARCHIVE_SCOPE")
            dtype={"BAS_DD":str,"ISU_CD":str}
            first=pd.read_csv(z.open(files[0]),usecols=COLS,dtype=dtype)
            codes=panel(first.loc[first.BAS_DD.eq(days[0]),"ISU_CD"],100,panel_offset)
            require(len(codes)==100,"PANEL")
            frames=[]; seen=set()
            for name in files:
                for chunk in pd.read_csv(z.open(name),usecols=COLS,dtype=dtype,chunksize=100000):
                    seen.update(chunk.BAS_DD.unique())
                    frames.append(chunk[chunk.ISU_CD.isin(codes)].rename(columns=dict(zip(COLS,NAMES))))
            require(sorted(seen)==days,"STOCK_CALENDAR")
            stats=defaultdict(blank);last={}
            for g in segments(pd.concat(frames,ignore_index=True),days):
                replay(g,states[market],stats,last)
            report[market]={"panel_symbols":len(codes),"results":{m+"_"+r:summary(q) for (m,r),q in stats.items()}}
    return dict(state="REGIME_RESCUE_EXPLORATORY_ONLY",markets=report,panel_offset=panel_offset,
                historical_reuse=True,independent_holdout=False,production_parity=False,
                baseline_is_proxy=True,signal_authorized=False,orders_enabled=False,provider_calls=0,db_write=False)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stock-zip",required=True)
    p.add_argument("--index-csv",required=True)
    p.add_argument("--panel-offset",type=int,choices=(0,100),default=100)
    a=p.parse_args()
    print(json.dumps(audit(a.stock_zip,a.index_csv,a.panel_offset),allow_nan=False))
