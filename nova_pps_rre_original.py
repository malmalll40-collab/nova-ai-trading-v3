"""Read-only comparison using the actual historical PPS selector.

Preserve full source PPS peer ranks and global turnover selection before
restricting to the independently pinned RRE panel. Compare only matured dates
on the same source and cost convention. Not production parity or a holdout.
"""
import json,os,math
from collections import defaultdict,Counter
import numpy as np
import pandas as pd
from research_energy_pro.pps_historical import CUTOFF,selection_rows,feature_panel,compare_prefix
from research_energy_pro.pps_runner import load
from research_energy_pro.pps import flags,PARAMS,PROTOCOL
from research_energy_pro.selector import select
from nova_atr_forward_contract import panel as fixed_panel,verify_panel,PANEL_SHA
from nova_atr_reversal_research import COLS,NAMES,segments
import nova_regime_reversal_v6 as v6
from nova_regime_reversal_v4 import describe
from nova_paper_cloud_ledger import require
from nova_evolution_forward_contract import digest

MARKETS=("KOSPI","KOSDAQ")
LANES=("atr","energy","pro","core_eligible_scope")
REGIMES=("A","D","S","V","U")
RULES=("atr_pps","energy_pps","pro_pps","core_eligible_scope_pps","rre_union","hybrid_or","hybrid_and")
POLICY=dict(version="PPS_RRE_ORIGINAL_SELECTOR_V1",cutoff=CUTOFF,pps_protocol=PROTOCOL,pps_parameters=PARAMS,
    rre_parent_policy_sha256=digest(v6.POLICY),panel_sha256=PANEL_SHA,
    peer_rank="FULL_ARCHIVED_MARKET_BEFORE_PANEL_RESTRICTION",selector="ORIGINAL_GLOBAL_TOP300_TOP2",
    full_market_pps="ORIGINAL_NO_COOLDOWN",comparison="FIXED_PANEL_MEMBERSHIP_SAME_SOURCE_AND_MATURE_DATES",
    eligibility="NATIVE_RULE_SCOPE_NOT_IDENTICAL_STOCK_FILTERS",
    regime="LAGGED_GLOBAL_INDEX20_VOL20_AS_RRE",rules=list(RULES),
    hybrid_or={"A":"ATR_PPS","D":"RRE","S":"ATR_PPS OR RRE","V/U":"NONE"},
    hybrid_and={"A":"ATR_PPS","D":"RRE","S":"ATR_PPS AND RRE","V/U":"NONE"},
    cooldown="PER_SYMBOL_PER_POLICY_5_SESSIONS_ACROSS_REGIMES",cost_bps_per_side=30,
    stress_bps_per_side=50,hold_sessions=5,historical_reuse=True,independent_holdout=False,
    signal_authorized=False,ranking_authorized=False,orders_enabled=False)

def regimes(indices,days):
    out={}
    for market in MARKETS:
        q=indices[indices.market.eq(market)].set_index("day").sort_index().close.astype(float)
        require(list(q.index)==days and np.isfinite(q).all() and q.gt(0).all(),"INDEX")
        prior=q.shift();r=prior/prior.shift(20)-1
        iv=prior.pct_change(fill_method=None).rolling(20).std(ddof=0)
        out[market]=dict(zip(days,np.select([r.isna()|iv.isna(),iv>.04,r<-.03,r>.03],["U","V","D","A"],default="S")))
    return out

def pps_hits(base,features,days):
    allowed=set(days[:-5]);hits=defaultdict(set);missing=Counter()
    require(not features.index.duplicated().any(),"PPS_DUPLICATE")
    for day,frame in base.groupby("day",sort=True):
        if day not in allowed:continue
        records=frame.to_dict("records")
        for r in records:
            if not math.isfinite(r["range_ratio"]):r["range_ratio"]=None
        picked=select(day,records)
        selected={k:set(picked[k]) for k in LANES[:3]}
        for r in records:
            code=r["code"];lanes=[k for k in LANES[:3] if code in selected[k]]
            if r["core"]:lanes.append("core_eligible_scope")
            if not lanes:continue
            key=(day,code)
            f=features.loc[key].to_dict() if key in features.index else None
            q=flags(f)
            if q["status"]!="READY":
                for lane in lanes:missing[lane]+=1
                continue
            for lane in lanes:
                if q["core_pps" if lane=="core_eligible_scope" else "selected_pps"]:
                    hits[(f["market"],day,code)].add(lane+"_pps")
    return hits,{k:int(missing[k]) for k in LANES}

def rre_hits(raw,indices,days,chosen,regime):
    allowed=set(days[:-5]);out=set()
    for m in MARKETS:
        ix=indices[indices.market.eq(m)].set_index("day").close.astype(float).to_dict()
        q=raw.loc[raw.market.eq(m)&raw.ISU_CD.isin(chosen[m]),COLS].rename(columns=dict(zip(COLS,NAMES)))
        for g in segments(q,days):
            if len(g)<66:continue
            masks,state,safe=v6.masks(g,ix)
            z=masks[list(v6.PARENTS)].any(axis=1)
            for i in np.flatnonzero(z.to_numpy()):
                day=str(g.day.iloc[i]);code=str(g.code.iloc[i])
                if day not in allowed:continue
                require(str(state.iloc[i])==regime[m][day] and regime[m][day] in ("D","S") and bool(safe.iloc[i]),"RRE_REGIME")
                out.add((m,day,code))
    return out

def routed(pps,rre,regime):
    atr="atr_pps" in pps
    out=set(pps)
    if rre:out.add("rre_union")
    if (regime=="A" and atr) or (regime=="D" and rre) or (regime=="S" and (atr or rre)):out.add("hybrid_or")
    if (regime=="A" and atr) or (regime=="D" and rre) or (regime=="S" and atr and rre):out.add("hybrid_and")
    return out

def outcome(features,key):
    market,day,code=key
    if (day,code) not in features.index:return (day,"unknown",None,None,None)
    f=features.loc[(day,code)]
    if f.market!=market or not all(math.isfinite(float(f[k])) for k in ("net_pct","stress_pct","mae_pct")):
        return (day,"unknown",None,None,None)
    n=float(f.stress_pct)
    stress=100*((1+n/100)*(.995/1.005)/(.997/1.003)-1)
    return (day,"resolved",n,stress,float(f.mae_pct))

def gather(hits,rre,features,days,chosen,regime):
    full=defaultdict(list);common=defaultdict(list);last={};overlap=Counter()
    seq={d:i for i,d in enumerate(days)};allowed=set(days[:-5])
    for key in sorted(set(hits)|set(rre),key=lambda k:(k[1],k[0],k[2])):
        m,d,c=key;require(d in allowed,"MATURE_DATE")
        reg=str(regime[m][d]);require(reg in REGIMES,"REGIME")
        p=hits.get(key,set());r=key in rre
        row=outcome(features,key)
        for group in (reg,"ALL"):
            for year in (d[:4],"ALL"):
                for lane in p:full[(m,year,group,lane)].append(row)
        if c not in chosen[m]:continue
        require(not r or reg in ("D","S"),"RRE_SCOPE")
        for group in (reg,"ALL"):
            for year in (d[:4],"ALL"):
                overlap[(m,year,group,"pps_atr_hits")]+=int("atr_pps" in p)
                overlap[(m,year,group,"rre_hits")]+=int(r)
                overlap[(m,year,group,"both_hits")]+=int("atr_pps" in p and r)
        for rule in routed(p,r,reg):
            k=(m,c,rule)
            if seq[d]<=last.get(k,-1):continue
            last[k]=seq[d]+5
            for group in (reg,"ALL"):
                for year in (d[:4],"ALL"):common[(m,year,group,rule)].append(row)
    return full,common,overlap

def summary(rows,control):
    q=describe(rows,control);n=q["resolved"]
    q["win_pct"]=100*sum(int(r[2]>0) for r in rows if r[1]=="resolved")/n if n else None
    q["clean_pct"]=100*sum(int(r[2]>=3 and r[4]>-5) for r in rows if r[1]=="resolved")/n if n else None
    require(q["entries"]==q["resolved"]+q["unknown"],"RECONCILE")
    return q

def evaluate(raw,indices,days,h):
    require(days==sorted(set(days)) and days[-1]==CUTOFF and len(days)>=145,"SOURCE_SCOPE")
    require(not raw.duplicated(["BAS_DD","ISU_CD"]).any(),"DUPLICATE")
    chosen={}
    for m in MARKETS:
        chosen[m]=set(fixed_panel(raw.loc[raw.market.eq(m)&raw.BAS_DD.eq(days[0]),"ISU_CD"]))
        verify_panel(m,chosen[m])
    reg=regimes(indices,days)
    base=selection_rows(raw,indices,days);panel=feature_panel(raw,days)
    for d in (days[len(days)//2],days[-1]):compare_prefix(raw,days,panel,d)
    features=panel.set_index(["day","code"])
    hits,missing=pps_hits(base,features,days)
    del base,panel
    rre=rre_hits(raw,indices,days,chosen,reg)
    full,common,overlap=gather(hits,rre,features,days,chosen,reg)
    result=[];over=[]
    for m in MARKETS:
        for y in ("ALL",*sorted(set(d[:4] for d in days[:-5]))):
            for g in ("ALL",*REGIMES):
                over.append(dict(market=m,period=y,regime=g,**{k:overlap[(m,y,g,k)] for k in ("pps_atr_hits","rre_hits","both_hits")}))
                for scope,rows,rules in (("FULL_SOURCE_PPS",full,RULES[:4]),("COMMON_FIXED_PANEL",common,RULES)):
                    control=rows[(m,y,g,"atr_pps")]
                    for rule in rules:
                        result.append(dict(market=m,period=y,regime=g,scope=scope,rule=rule,**summary(rows[(m,y,g,rule)],control)))
    return dict(state="ORIGINAL_PPS_SELECTOR_RESEARCH_ONLY",policy=POLICY,policy_sha256=digest(POLICY),
        source_sha256=h,first_day=days[0],last_day=days[-1],last_mature_signal_day=days[-6],sessions=len(days),
        original_pps_selector_reproduced=True,full_exchange_inventory_verified=False,
        calendar_verified=False,pps_feature_unavailable_by_lane=missing,overlap=over,results=result,
        independent_holdout=False,signal_authorized=False,ranking_authorized=False,orders_enabled=False,db_write=False,provider_calls=0)

if __name__=="__main__":
    try:
        dsn=os.getenv("NOVA_VOLUME_RESEARCH_DSN","")
        require(bool(dsn),"SOURCE_CONFIGURATION")
        raw,idx,days,h=load(dsn,CUTOFF)
        print(json.dumps(evaluate(raw,idx,days,h),allow_nan=False),flush=True)
    except Exception as exc:
        print(json.dumps(dict(state="RESEARCH_BLOCKED",error_type=type(exc).__name__,orders_enabled=False,signal_authorized=False)),flush=True)
        raise SystemExit(1) from None
