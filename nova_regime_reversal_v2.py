"""Separate frozen exploratory RRE V2 hypotheses; no live integration.
Reuse verified V1 inputs and its explicit pending/unknown accounting.
Historical data has been reviewed already: no independent holdout claim.
"""
from collections import defaultdict
import json,os
import numpy as np
import pandas as pd
import nova_regime_gap_recovery_audit as v1
from nova_signal_evolution_batch import features
from nova_evolution_forward_contract import digest
from nova_paper_cloud_ledger import require
from nova_atr_forward_contract import verify_panel
from nova_atr_reversal_research import segments

RULES=("down_reclaim_control","down_failed_break","down_higher_low",
       "side_release_control","side_accumulation_release")
TARGETS={r:("D" if r.startswith("down_") else "S") for r in RULES}
H=5
POLICY=dict(version="RRE_V2_EXHAUSTION_ACCUMULATION",rules=list(RULES),
    target_regimes=TARGETS,horizon=H,cost_bps_per_side=30,
    prior_low_days=10,close_location_min=.7,volume_ratio_min=1.2,
    prior_accumulation_days=10,prior_signed_volume_balance_min=.2,
    formation_end="20251231",recent_start="20261101",minimum_resolved=30,
    panel="FIXED_400_PER_MARKET",signal_authorized=False,orders_enabled=False)
POLICY_SHA=digest(POLICY)

def masks(g,idx):
    old,state,atr,safe=features(g,idx)
    c,o,h,l,v=(g[k].astype(float) for k in ("close","open","high","low","vol"))
    p=c.shift();prior=g.day.map(idx).shift()
    rs5=(c/c.shift(5)-1)-(prior/prior.shift(5)-1)
    vr=v/v.shift().rolling(20).mean()
    floor=l.shift().rolling(10).min()
    location=(c-l)/(h-l).replace(0,np.nan)
    failed=(l<floor)&(c>floor)&(c>o)&(location>=.7)&(vr>=1.2)&(rs5>0)
    higher=(l.shift().rolling(5).min()>l.shift(6).rolling(10).min())
    higher &= (c>h.shift().rolling(3).max())&(c>o)&(vr>=1.2)&(rs5>0)
    width=4*c.rolling(20).std(ddof=0)/c.rolling(20).mean()
    quiet=width.shift()<=width.shift().rolling(40).quantile(.25)
    # This is a price-signed volume proxy, NOT actual aggressor order flow.
    signed=np.sign(c-p)*v
    balance=signed.shift().rolling(10).sum()/v.shift().rolling(10).sum()
    release=quiet&(balance>=.2)&(c>h.shift().rolling(10).max())&(vr>=1.2)&(rs5>0)
    out=pd.DataFrame(dict(down_reclaim_control=old.down_reclaim,
        down_failed_break=failed,down_higher_low=higher,
        side_release_control=old.side_release,side_accumulation_release=release),index=g.index)
    for rule in RULES:out[rule]=out[rule].fillna(False)&safe&state.eq(TARGETS[rule])
    return out,state,safe

def replay(g,idx,market,days,stats,last,*,mask_fn=None,rules=RULES,targets=TARGETS,observer=None):
    if len(g)<66:return
    m,state,safe=(mask_fn or masks)(g,idx)
    dates=g.day.to_numpy();seq=g.seq.to_numpy();code=str(g.code.iloc[0])
    o,c,lo=(g[k].to_numpy(float) for k in ("open","close","low"))
    for i in np.flatnonzero((safe&state.isin(("D","S"))).to_numpy()):
        day=str(dates[i]);s=int(seq[i]);reg=str(state.iloc[i]);ph=v1.phase(day)
        if s+H>=len(days):status="pending"
        elif v1.phase(days[s+H])!=ph:status="split_boundary"
        elif i+H>=len(g):status="unknown"
        else:status="resolved"
        net=mae=None
        if status=="resolved":
            net=100*(c[i+H]*.997/(o[i+1]*1.003)-1)
            mae=100*(lo[i+1:i+H+1].min()/o[i+1]-1)
            require(np.isfinite(net) and np.isfinite(mae),"OUTCOME")
        clean=status=="resolved" and net>=3 and mae>-5
        for rule in rules:
            if targets[rule]!=reg:continue
            hit=bool(m[rule].iloc[i]);key=(market,code,rule)
            admit=hit and s>last.get(key,-1)
            if admit:
                last[key]=s+H
                if observer is not None:observer(market,code,day,rule,status,net,mae,g,i,m)
            for period in (ph,day[:4]):
                q=stats[(market,period,rule)]
                q["eligible"]+=1;q["clean_opportunities"]+=int(clean)
                q["signals"]+=int(hit);q["known_signals"]+=int(hit and status=="resolved")
                q["captured_clean"]+=int(hit and clean)
                if not admit:continue
                q["entries"]+=1;q[status]+=1
                if status=="resolved":
                    q["wins"]+=int(net>0);q["rise3"]+=int(net>=3)
                    q["adverse5"]+=int(mae<=-5);q["net_sum"]+=float(net)

def evaluate(frames,idx,days,*,chosen=None):
    return compare(frames,idx,days,chosen=chosen)

def compare(frames,idx,days,*,chosen=None,mask_fn=None,rules=RULES,targets=TARGETS,policy=POLICY,calendar_cap=900,observer=None):
    require(days==sorted(set(days)) and 66<=len(days)<=calendar_cap,"CALENDAR")
    require(set(frames)==set(idx)==set(v1.MARKETS),"MARKETS")
    if chosen is not None:
        require(set(chosen)==set(v1.MARKETS),"PANEL")
    stats=defaultdict(v1.blank);last={}
    for market in v1.MARKETS:
        require(set(idx[market])==set(days) and all(np.isfinite(x) and x>0 for x in idx[market].values()),"INDEX_SCOPE")
        if chosen is not None:
            verify_panel(market,chosen[market])
            require(frames[market].code.isin(chosen[market]).all(),"STOCK_SCOPE")
        for g in segments(frames[market],days):replay(g,idx[market],market,days,stats,last,mask_fn=mask_fn,rules=rules,targets=targets,observer=observer)
    periods=(*v1.PHASES,*sorted({day[:4] for day in days}))
    rows=[]
    for market in v1.MARKETS:
        for period in periods:
            for rule in rules:
                q=v1.summary(stats[(market,period,rule)])
                control="down_reclaim_control" if targets[rule]=="D" else "side_release_control"
                b=v1.summary(stats[(market,period,control)])
                require(q["eligible"]==b["eligible"] and q["clean_opportunities"]==b["clean_opportunities"],"MATCHED_SCOPE")
                delta=None if q["mean_net_pct"] is None or b["mean_net_pct"] is None else q["mean_net_pct"]-b["mean_net_pct"]
                rows.append(dict(market=market,period=period,rule=rule,regime=targets[rule],
                    relative_to_control_mean_pp=delta,**q))
    return dict(state="EXPLORATORY_RESEARCH_ONLY",policy_sha256=digest(policy),
        policy=policy,first_day=days[0],last_day=days[-1],sessions=len(days),
        historical_reuse=True,independent_holdout=False,ranking_authorized=False,
        signal_authorized=False,orders_enabled=False,db_write=False,provider_calls=0,results=rows)

if __name__=="__main__":
    try:
        dsn=os.getenv("NOVA_ATR_SOURCE_READ_DSN","")
        require(bool(dsn),"SOURCE_CONFIGURATION")
        print(json.dumps(v1.run(dsn,extra_evaluator=evaluate),allow_nan=False),flush=True)
    except Exception as exc:
        print(json.dumps(dict(state="RESEARCH_BLOCKED",error_type=type(exc).__name__,
            signal_authorized=False,orders_enabled=False)),flush=True)
        raise SystemExit(1) from None
