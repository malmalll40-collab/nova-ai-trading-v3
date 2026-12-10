"""RRE V4 frozen exploratory pressure/structure hypotheses.

Same fixed panel, lagged market regime, safe universe, next open and 5-session
outcome, independent per-symbol/rule cooldown as V2/V3. No deployment to
signal logic. Price-signed volume is a proxy, not actual investor order flow.
"""
import json,os,math
from collections import defaultdict,Counter
import numpy as np
import pandas as pd
import nova_regime_reversal_v2 as v2
from nova_signal_evolution_batch import features
from nova_evolution_forward_contract import digest
from nova_paper_cloud_ledger import require
from nova_rre_exit_audit import net as trade_net

RULES=("down_reclaim_control","down_failed_break","down_pressure_reclaim",
       "down_relative_turn","side_release_control","side_retest",
       "side_range_release","side_rising_floor")
TARGETS={r:("D" if r.startswith("down_") else "S") for r in RULES}
CANDIDATES=("down_pressure_reclaim","down_relative_turn","side_range_release","side_rising_floor")
POLICY=dict(v2.POLICY,version="RRE_V4_PRESSURE_STRUCTURE",rules=list(RULES),target_regimes=TARGETS,
    prior_pressure_window=10,minimum_prior_up_days=2,minimum_prior_down_days=2,
    down_up_volume_ratio_max=.8,relative_strength_days=5,
    range_short=5,range_reference=20,range_ratio_max=.8,
    breakout_days=5,volume_ratio_min=1.0,close_location_min=.65,
    floor_short=5,floor_reference=10,stress_cost_bps_per_side=50,
    historical_reuse=True,independent_holdout=False,day_equal_weight_descriptive=True,
    same_day_control_comparison="COMMON_RESOLVED_SIGNAL_DATES_ONLY",
    price_signed_volume_proxy_not_actual_flow=True,ranking_authorized=False)

def masks(g,idx):
    from nova_regime_reversal_v3 import masks as baseline
    old,state,safe=baseline(g,idx)
    _,_,atr,_=features(g,idx)
    c,o,h,l,v=(g[k].astype(float) for k in ("close","open","high","low","vol"))
    prev=c.shift();move=c.diff()
    prior=g.day.map(idx).shift()
    rs5=(c/c.shift(5)-1)-(prior/prior.shift(5)-1)
    rs_prev=rs5.shift()
    vr=v/v.shift().rolling(20).mean().replace(0,np.nan)
    spread=h-l
    location=(c-l)/spread.replace(0,np.nan)
    # Ten preceding sessions only; mean volume on declining versus advancing
    # closes, require at least two sessions in each direction.
    ups=move.gt(0).shift(1,fill_value=False)
    downs=move.lt(0).shift(1,fill_value=False)
    vp=v.shift()
    up_n=ups.rolling(10).sum();down_n=downs.rolling(10).sum()
    up_mean=vp.where(ups,0).rolling(10).sum()/up_n.replace(0,np.nan)
    down_mean=vp.where(downs,0).rolling(10).sum()/down_n.replace(0,np.nan)
    pressure=(up_n>=2)&(down_n>=2)&(up_mean>0)&(down_mean<=.8*up_mean)
    bull=(c>o)&(c>prev)&(location>=.65)&(vr>=1)
    reclaim=(prev<=c.ewm(span=10,adjust=False).mean().shift())&(c>c.ewm(span=10,adjust=False).mean())
    down_pressure=pressure&bull&reclaim&(rs5>0)
    # Stock relative strength turns positive while the lagged index continues
    # to weaken. Require a close above previous 3 highs, not a future retest.
    market_weak=prior<prior.shift(3)
    down_relative=market_weak&(rs_prev<=0)&(rs5>0)&bull&(c>h.shift().rolling(3).max())
    # Disjoint five-day versus preceding twenty-day range averages.
    relative_range=spread/c
    quiet=relative_range.shift().rolling(5).mean()<=.8*relative_range.shift(6).rolling(20).mean()
    side_range=quiet&bull&(c>h.shift().rolling(5).max())&(rs5>0)
    floor=l.shift().rolling(5).min()
    older_floor=l.shift(6).rolling(10).min()
    rising=(floor>older_floor)&(l>=floor-.5*atr)&(l<=floor+.5*atr)
    side_floor=rising&bull&(c>=floor+atr)&(c<h.shift().rolling(15).max())&(rs5>0)
    out=pd.DataFrame(dict(down_reclaim_control=old.down_reclaim_control,
        down_failed_break=old.down_failed_break,down_pressure_reclaim=down_pressure,
        down_relative_turn=down_relative,side_release_control=old.side_release_control,
        side_retest=old.side_retest,side_range_release=side_range,side_rising_floor=side_floor),index=g.index)
    for rule in RULES:out[rule]=out[rule].fillna(False)&safe&state.eq(TARGETS[rule])
    return out[list(RULES)],state,safe

def mean(xs):return float(np.mean(xs)) if len(xs) else None

def describe(rows,control):
    counts=Counter(r[1] for r in rows)
    known=[r for r in rows if r[1]=="resolved"]
    v=[r[2] for r in known];stress=[r[3] for r in known];n=len(v)
    tail=max(1,math.ceil(n*.05)) if n else 0
    daily=defaultdict(list);base=defaultdict(list)
    for day,_,_,s,_ in known:daily[day].append(s)
    for day,status,_,s,_ in control:
        if status=="resolved":base[day].append(s)
    common=sorted(daily.keys()&base.keys())
    differences=[mean(daily[d])-mean(base[d]) for d in common]
    day_means=[mean(vs) for vs in daily.values()]
    unknown=counts["unknown"]
    return dict(entries=len(rows),resolved=n,pending=counts["pending"],unknown=unknown,
        split_boundary=counts["split_boundary"],mean_net_pct=mean(v),median_pct=float(np.median(v)) if n else None,
        stress50_mean_pct=mean(stress),stress50_top5_removed_mean_pct=mean(sorted(stress)[:-tail]) if n>tail else None,
        adverse5_pct=100*sum(r[4]<=-5 for r in known)/n if n else None,
        signal_days=len(daily),equal_day_stress_mean_pct=mean(day_means),
        largest_day_share_pct=100*max(map(len,daily.values()))/n if n else None,
        common_control_days=len(common),same_day_control_delta_pp=mean(differences),
        common_day_positive_delta_pct=100*sum(x>0 for x in differences)/len(differences) if differences else None,
        unknown_minus100_sensitivity_pct=(sum(v)-100*unknown)/(n+unknown) if n+unknown else None,
        sparse_sample=n<30,descriptive_comparison_not_causal=True)

class Audit:
    def __init__(self):self.rows=defaultdict(list)
    def observe(self,market,code,day,rule,status,net,mae,g,i,m):
        stress=None
        require(status in ("resolved","pending","unknown","split_boundary"),"V4_STATUS")
        if status=="resolved":
            e=float(g.open.iloc[i+1]);x=float(g.close.iloc[i+5])
            require(abs(trade_net(e,x,30)-net)<1e-9 and math.isfinite(mae),"V4_BASELINE")
            stress=trade_net(e,x,50)
        for period in (v2.v1.phase(day),day[:4]):
            self.rows[(market,period,rule)].append((day,status,net,stress,mae))
    def report(self,results):
        out=[]
        for r in results:
            k=tuple(r[x] for x in ("market","period","rule"))
            control="down_reclaim_control" if TARGETS[k[2]]=="D" else "side_release_control"
            q=describe(self.rows[k],self.rows[(k[0],k[1],control)])
            require(all(q[s]==r[s] for s in ("entries","resolved","pending","unknown","split_boundary")),"V4_RECONCILE")
            out.append(dict(market=k[0],period=k[1],rule=k[2],**q))
        # Fixed minimum evidence diagnostic, not strategy selection or promotion.
        gates=[]
        for market in v2.v1.MARKETS:
            for rule in CANDIDATES:
                annual=[r for r in out if r["market"]==market and r["rule"]==rule and r["period"] in ("2024","2025","2026")]
                passed=len(annual)==3 and all(r["resolved"]>=30 and r["signal_days"]>=15 and
                    all(r[k] is not None and r[k]>0 for k in ("stress50_mean_pct","stress50_top5_removed_mean_pct","equal_day_stress_mean_pct","median_pct")) for r in annual)
                gates.append(dict(market=market,rule=rule,all_years_descriptive_gate=passed))
        return dict(state="V4_DESCRIPTIVE_ROBUSTNESS",policy_sha256=digest(POLICY),independent_holdout=False,
                    raw_symbol_identifiers_exported=False,signal_authorized=False,orders_enabled=False,
                    results=out,annual_gates=gates)

def evaluate(frames,idx,days,*,chosen=None):
    a=Audit()
    q=v2.compare(frames,idx,days,chosen=chosen,mask_fn=masks,rules=RULES,targets=TARGETS,policy=POLICY,observer=a.observe)
    q["robustness"]=a.report(q["results"])
    return q

if __name__=="__main__":
    try:
        dsn=os.getenv("NOVA_ATR_SOURCE_READ_DSN","")
        require(bool(dsn),"SOURCE_CONFIGURATION")
        print(json.dumps(v2.v1.run(dsn,extra_evaluator=evaluate),allow_nan=False),flush=True)
    except Exception as exc:
        print(json.dumps(dict(state="RESEARCH_BLOCKED",error_type=type(exc).__name__,orders_enabled=False,signal_authorized=False)),flush=True)
        raise SystemExit(1) from None
