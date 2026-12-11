"""Same-panel PPS condition proxies vs RRE, not reproduction of deployed PPS.

No turnover in the verified fixed-panel adapter. The original selector,
full-market peer rank, ATR/ENERGY/PRO lane selection are NOT reproduced.
"""
import json,os,math
from collections import defaultdict
import numpy as np
import pandas as pd
import nova_regime_reversal_v2 as v2
import nova_regime_reversal_v6 as v6
import nova_regime_reversal_v4 as v4
from nova_atr_reversal_research import segments,COLS,NAMES
from nova_atr_forward_contract import verify_panel
from nova_rre_exit_audit import net
from nova_paper_cloud_ledger import require
from nova_evolution_forward_contract import digest
from research_energy_pro.pps import PARAMS,PROTOCOL
from research_energy_pro.pps_historical import feature_panel,KEYS

RULES=("pps_position_proxy","pps_core_position_proxy","rre_union","regime_union","regime_intersection")
REGIMES=("A","D","S","ALL")
POLICY=dict(version="PPS_RRE_COMMON_PANEL_V1",pps_protocol=PROTOCOL,pps_params=PARAMS,
    parent_policy_sha256=digest(v6.POLICY),rules=list(RULES),regimes=list(REGIMES),
    peer_scope="FIXED_400_PER_MARKET_NOT_FULL_EXCHANGE",pps_selector_reproduced=False,
    core_proxy_not_actual_5core=True,universe="COMMON_SAFE_AND_PPS_FEATURE_READY",
    union_routing={"A":"pps_position_proxy","D":"rre_union","S":"pps_position_proxy OR rre_union"},
    intersection_routing={"A":"pps_position_proxy","D":"rre_union","S":"pps_position_proxy AND rre_union"},
    rre_parents=list(v6.PARENTS),cooldown="PER_SYMBOL_PER_POLICY_5_SESSIONS_ACROSS_REGIMES",
    horizon=5,cost_bps_per_side=30,stress_bps_per_side=50,historical_reuse=True,
    independent_holdout=False,ranking_authorized=False,signal_authorized=False,orders_enabled=False)

def pps_panel(frames,days):
    raw=pd.concat([f[NAMES].rename(columns=dict(zip(NAMES,COLS))).assign(market=m)
                   for m,f in frames.items()],ignore_index=True)
    # Reuse reviewed causal PPS feature equations. Strip future outcome columns
    # before lookup; they never enter any mask or eligibility calculation.
    q=feature_panel(raw,days)[["market","day","code",*KEYS]]
    require(not q.duplicated(["market","day","code"]).any(),"PPS_DUPLICATE")
    return q.set_index(["market","day","code"]).sort_index()

def pps_conditions(q):
    p=PARAMS
    ready=pd.Series(np.isfinite(q[list(KEYS)].to_numpy(float)).all(axis=1),index=q.index)
    ready &= q.atr_pct.gt(0)&q.vr.gt(0)&q.p20.between(0,1)&q.p120.between(0,1)&q.peer_rs.between(0,1)
    mid=ready&(q.p120>p["position120_lower"])&(q.p120<=p["position120_upper"])&(q.p20>p["position20_lower"])&(q.peer_rs>=p["peer_rank_min"])
    score=sum(x.astype(int) for x in (q.vr>=p["volume_ratio_min"],q.atr_pct<=p["atr_ratio_max"],q.peer_rs>=p["peer_rank_min"],q.dist_atr.between(0,p["ema_distance_max"])))
    core=ready&(q.p120>=p["core_position120_min"])&(score>=p["core_score_min"])
    return ready,mid,core

def route(state,mid,core,rre,ready):
    # Same universe and all regimes for every rule, including explicit no
    # RRE signals in A. No hidden substitution when data unavailable.
    a=state.eq("A");d=state.eq("D");s=state.eq("S")
    out=pd.DataFrame(dict(pps_position_proxy=mid,pps_core_position_proxy=core,rre_union=rre&(d|s),
        regime_union=(a&mid)|(d&rre)|(s&(mid|rre)),
        regime_intersection=(a&mid)|(d&rre)|(s&mid&rre)),index=state.index)
    return out.mul(ready&(a|d|s),axis=0).astype(bool)

def masks(g,idx,market,lookup):
    old,state,safe=v6.masks(g,idx)
    key=pd.MultiIndex.from_arrays([[market]*len(g),g.day,g.code],names=["market","day","code"])
    q=lookup.reindex(key).reset_index(drop=True)
    q.index=g.index
    ready,mid,core=pps_conditions(q)
    common=ready&safe&state.isin(("A","D","S"))
    rre=old[list(v6.PARENTS)].any(axis=1)
    return route(state,mid,core,rre,common),state,common,safe&state.isin(("A","D","S"))

def replay(g,idx,market,days,lookup,stats,rows,last,coverage):
    if len(g)<66:return
    m,state,common,safe=masks(g,idx,market,lookup)
    dates=g.day.to_numpy();seq=g.seq.to_numpy();code=str(g.code.iloc[0])
    o,c,lo=(g[k].to_numpy(float) for k in ("open","close","low"))
    for i in np.flatnonzero(safe.to_numpy()):
        day=str(dates[i]);s=int(seq[i]);reg=str(state.iloc[i]);phase=v2.v1.phase(day)
        periods=(phase,day[:4])
        for p in periods:
            for r in (reg,"ALL"):
                z=coverage[(market,p,r)];z[0]+=1;z[1]+=int(common.iloc[i])
        if not common.iloc[i]:continue
        if s+5>=len(days):status="pending"
        elif v2.v1.phase(days[s+5])!=phase:status="split_boundary"
        elif i+5>=len(g):status="unknown"
        else:status="resolved"
        value=stress=mae=None
        if status=="resolved":
            value=float(net(o[i+1],c[i+5],30));stress=float(net(o[i+1],c[i+5],50))
            mae=float(100*(lo[i+1:i+6].min()/o[i+1]-1))
            require(all(math.isfinite(x) for x in (value,stress,mae)),"OUTCOME")
        clean=status=="resolved" and value>=3 and mae>-5
        hits=m.iloc[i].to_numpy(bool)
        for rule,hit in zip(RULES,hits):
            hit=bool(hit);k=(market,code,rule);admit=hit and s>last.get(k,-1)
            if admit:last[k]=s+5
            for p in periods:
                for r in (reg,"ALL"):
                    k2=(market,p,r,rule);z=stats[k2]
                    z["eligible"]+=1;z["clean_opportunities"]+=int(clean);z["signals"]+=int(hit)
                    z["known_signals"]+=int(hit and status=="resolved");z["captured_clean"]+=int(hit and clean)
                    if admit:
                        z["entries"]+=1;z[status]+=1
                        rows[k2].append((day,status,value,stress,mae))
                        if status=="resolved":
                            z["wins"]+=int(value>0);z["rise3"]+=int(value>=3);z["adverse5"]+=int(mae<=-5);z["net_sum"]+=value

def evaluate(frames,idx,days,*,chosen=None):
    require(days==sorted(set(days)) and 66<=len(days)<=900,"CALENDAR")
    require(set(frames)==set(idx)==set(v2.v1.MARKETS),"MARKETS")
    if chosen is not None:
        for m in frames:
            verify_panel(m,chosen[m]);require(frames[m].code.isin(chosen[m]).all(),"PANEL")
    lookup=pps_panel(frames,days)
    stats=defaultdict(v2.v1.blank);rows=defaultdict(list);last={};coverage=defaultdict(lambda:[0,0])
    for market in v2.v1.MARKETS:
        require(set(idx[market])==set(days) and all(math.isfinite(x) and x>0 for x in idx[market].values()),"INDEX")
        for g in segments(frames[market],days):replay(g,idx[market],market,days,lookup,stats,rows,last,coverage)
    out=[]
    for market in v2.v1.MARKETS:
        for period in (*v2.v1.PHASES,*sorted({d[:4] for d in days})):
            for regime in REGIMES:
                total,common=coverage[(market,period,regime)]
                for rule in RULES:
                    k=(market,period,regime,rule);z=v2.v1.summary(stats[k])
                    require(z["eligible"]==common,"COMMON_SCOPE")
                    q=v4.describe(rows[k],rows[(market,period,regime,"pps_position_proxy")])
                    require(all(q[s]==z[s] for s in ("entries","resolved","pending","unknown","split_boundary")),"RECONCILE")
                    out.append(dict(market=market,period=period,regime=regime,rule=rule,
                        safe_universe=total,common_ready=common,coverage_pct=100*common/total if total else None,
                        clean_recall_known_pct=z["clean_recall_known_pct"],win_pct=z["win_pct"],
                        signals=z["signals"],captured_clean=z["captured_clean"],**q))
    return dict(state="PPS_RRE_MATCHED_PROXY_ONLY",policy=POLICY,policy_sha256=digest(POLICY),results=out,
        pps_selector_reproduced=False,independent_holdout=False,ranking_authorized=False,signal_authorized=False,
        orders_enabled=False,db_write=False,provider_calls=0)

if __name__=="__main__":
    try:
        dsn=os.getenv("NOVA_ATR_SOURCE_READ_DSN","")
        require(bool(dsn),"SOURCE_CONFIGURATION")
        print(json.dumps(v2.v1.run(dsn,extra_evaluator=evaluate),allow_nan=False),flush=True)
    except Exception as exc:
        print(json.dumps(dict(state="RESEARCH_BLOCKED",error_type=type(exc).__name__,orders_enabled=False,signal_authorized=False)),flush=True)
        raise SystemExit(1) from None
