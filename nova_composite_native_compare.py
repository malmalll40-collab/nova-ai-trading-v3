"""Native historical selector vs composite research, read-only and not live parity."""
import json, os
from collections import Counter
import numpy as np
import pandas as pd
import nova_composite_discovery as cd
import nova_pps_rre_original as orig
from research_energy_pro.pps_historical import CUTOFF, selection_rows, feature_panel, compare_prefix
from research_energy_pro.pps_runner import load
from nova_paper_cloud_ledger import require

PPS_KEYS=("p20","p120","atr_pct","vr","dist_atr","peer_rs")
NATIVE=("historical_core_scope","atr_pps","energy_pps","pro_pps","core_eligible_scope_pps","rre_union")
COMPOSITE=("strength_compression","midrange_reclaim","highrange_volume","floor_reversal","quiet_accumulation","relative_turn")
REGIMES=("A","D","S","V","U")

def ready_features(f):
    v=f[list(PPS_KEYS)]
    return (np.isfinite(v).all(axis=1)&f.atr_pct.gt(0)&f.vr.gt(0)&
            f.p20.between(0,1)&f.p120.between(0,1)&f.peer_rs.between(0,1))

def common_rows(f, base_keys, ready_keys, days, regime):
    f=f.copy()
    require(not f.duplicated(["day","code"]).any(),"DUPLICATE_PANEL")
    f["regime"]=f.day.map(regime)
    require(f.regime.isin(REGIMES).all(),"REGIME")
    keys=list(zip(f.day,f.code))
    f["native_ready"]=[k in base_keys and k in ready_keys for k in keys]
    # Shared historical eligibility, not a new live selection policy.
    safe=f.safe&f.regime.isin(("A","D","S"))
    scope=f[safe&f.native_ready].copy()
    end=scope.seq.add(5).map(dict(enumerate(days)))
    scope["excluded"]=end.isna()|end.str[:4].ne(scope.day.str[:4])
    scope["known"]=~scope.excluded&scope.stress.notna()&scope.mae.notna()&scope.net.notna()
    scope["unknown"]=~scope.excluded&~scope.known
    scope["clean"]=scope.known&scope.net.ge(3)&scope.mae.gt(-5)
    return scope, dict(composite_safe=int(safe.sum()), common=len(scope),
                       unavailable_native=int((safe&~f.native_ready).sum()),
                       known=int(scope.known.sum()),unknown=int(scope.unknown.sum()),
                       excluded=int(scope.excluded.sum()))

def native_masks(x,market,core,hits,rre):
    keys=list(zip(x.day,x.code))
    out={"historical_core_scope":pd.Series([k in core for k in keys],index=x.index,dtype=bool)}
    for lane in NATIVE[1:-1]:
        out[lane]=pd.Series([lane in hits.get((market,*k),()) for k in keys],index=x.index,dtype=bool)
    out["rre_union"]=pd.Series([(market,*k) in rre for k in keys],index=x.index,dtype=bool)
    return out

def report_rows(x,market,period,regime,core,hits,rre):
    masks={"baseline":pd.Series(True,index=x.index,dtype=bool),**cd.masks(x),**native_masks(x,market,core,hits,rre)}
    require(set(masks)=={"baseline",*NATIVE,*COMPOSITE},"RULES")
    out=[]
    for rule,mask in masks.items():
        q=cd.stats(x,mask)
        require(q["signals"]==q["known"]+q["unknown"]+q["excluded"],"DENOMINATOR")
        known=x[mask&x.known]
        q.update(net_mean=float(known.net.mean()) if len(known) else None,
                 win_pct=float(known.net.gt(0).mean()*100) if len(known) else None,
                 signal_days=int(x.loc[mask,"day"].nunique()))
        out.append(dict(market=market,period=period,regime=regime,rule=rule,**q))
    return out

def evaluate(raw,idx,days,source_sha):
    require(days==sorted(set(days)) and days[-1]==CUTOFF and len(days)>=145,"SOURCE_SCOPE")
    require(not raw.duplicated(["BAS_DD","ISU_CD"]).any(),"DUPLICATE")
    chosen={}
    for m in orig.MARKETS:
        chosen[m]=set(orig.fixed_panel(raw.loc[raw.market.eq(m)&raw.BAS_DD.eq(days[0]),"ISU_CD"]))
        orig.verify_panel(m,chosen[m])
    reg=orig.regimes(idx,days)
    base=selection_rows(raw,idx,days)
    panel=feature_panel(raw,days)
    for d in (days[len(days)//2],days[-1]):compare_prefix(raw,days,panel,d)
    hits,missing=orig.pps_hits(base,panel.set_index(["day","code"]),days)
    rre=orig.rre_hits(raw,idx,days,chosen,reg)
    base_keys=set(zip(base.day,base.code))
    core=set(zip(base.loc[base.core,"day"],base.loc[base.core,"code"]))
    ready=panel[ready_features(panel)]
    ready_keys=set(zip(ready.day,ready.code))
    # Native selection precedes restriction to panel, then common eligibility.
    del base,panel,ready
    results=[];coverage={};scope_losses={}
    for m in orig.MARKETS:
        sub=raw.loc[raw.market.eq(m)&raw.ISU_CD.isin(chosen[m]),cd.COLS].rename(columns=dict(zip(cd.COLS,cd.NAMES)))
        parts=[cd.features(g) for g in cd.segments(sub,days)]
        require(bool(parts),"EMPTY_PANEL")
        f=pd.concat(parts,ignore_index=True)
        peer=f.groupby("day").ret5
        f["strength"]=peer.rank(pct=True).ge(.8)&peer.transform("count").ge(30)
        x,coverage[m]=common_rows(f,base_keys,ready_keys,days,reg[m])
        allowed=set(zip(x.day,x.code))
        scope_losses[m]={lane:sum(1 for (market,day,code),lanes in hits.items()
            if market==m and code in chosen[m] and lane in lanes and (day,code) not in allowed)
            for lane in NATIVE[1:-1]}
        scope_losses[m]["rre_union"]=sum(1 for market,day,code in rre if market==m and (day,code) not in allowed)
        for period in ("ALL",*sorted(set(d[:4] for d in days))):
            for g in ("ALL","A","D","S"):
                a=x if period=="ALL" else x[x.day.str[:4].eq(period)]
                if g!="ALL":a=a[a.regime.eq(g)]
                results.extend(report_rows(a,m,period,g,core,hits,rre))
    return dict(state="NATIVE_SELECTOR_COMMON_SCOPE_RESEARCH_ONLY",source_sha256=source_sha,
        first_day=days[0],last_day=days[-1],sessions=len(days),coverage=coverage,
        native_hits_outside_common_scope=scope_losses,pps_feature_unavailable_by_lane=missing,
        original_pps_selector_invoked=True,core_scope="historical feature_bridge eligible core; not full live 5-Core",
        regime="official archived index lagged",common_panel="original pinned RRE 400 per market",
        composite_peer="within fixed panel",cost_bps_per_side=30,stress_bps_per_side=50,
        hold_sessions=5,overlapping_opportunity_days=True,results=results,
        independent_holdout=False,live_parity=False,portfolio_simulation=False,
        signal_authorized=False,ranking_authorized=False,orders_enabled=False,db_write=False,provider_calls=0)

if __name__=="__main__":
    try:
        raw,idx,days,h=load(os.environ["NOVA_VOLUME_RESEARCH_DSN"],CUTOFF)
        print(json.dumps(evaluate(raw,idx,days,h),allow_nan=False),flush=True)
    except Exception as exc:
        print(json.dumps(dict(state="RESEARCH_BLOCKED",error_type=type(exc).__name__,
            signal_authorized=False,orders_enabled=False)),flush=True)
        raise SystemExit(1) from None
