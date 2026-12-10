"""Separate fixed risk/regime challenger replay on the immutable depth cohort.

No execution or signal changes. Recompute quantities from original books, never
scale PnL or credit liquidity not displayed. All comparisons are discovery-only.
A future policy freeze, independently observed cohorts and review are required.
"""
from copy import deepcopy
from fractions import Fraction
from math import isfinite
from statistics import mean
from nova_paper_cloud_ledger import require,integer,fee,stamp
from nova_paper_evolution_portfolio import price
from krx_publication import local,latest_published
import nova_evolution_forward_contract as f
import nova_paper_depth_exit_replay as exit_
import nova_paper_depth_store as store
import nova_paper_depth_outcomes as audit
import nova_paper_auto_depth_preview as preview
import nova_paper_evolution_bridge as bridge

BASE=audit.ARMS[0]
VARIANTS={
    "half_slot":dict(half=True,regimes=("A","S","D","V"),adaptive=False),
    "up_side_only":dict(half=False,regimes=("A","S"),adaptive=False),
    "regime_bracket":dict(half=False,regimes=("A","S","D","V"),adaptive=True),
    "half_slot_regime_bracket":dict(half=True,regimes=("A","S","D","V"),adaptive=True),
}
POLICY=dict(version="PAPER_RISK_VARIANTS_V1",parent_sha=exit_.POLICY_SHA,
    variants=VARIANTS,baseline=BASE,capital=audit.CAPITAL,min_discovery_rounds=12,
    min_discovery_fills=30,min_advantage_pp=.10,max_mdd_deterioration_pp=1.,
    future_validation_required=True,auto_apply=False,orders_enabled=False)
POLICY_SHA=f.digest(POLICY)

def base(state,**extra):
    return dict(state=state,policy_sha256=POLICY_SHA,virtual_only=True,orders_enabled=False,
        provider_calls=0,db_write=False,signal_authorized=False,auto_apply=False,
        adoption="HOLD",independent_performance_verified=False,actual_fill_verified=False,
        production_mutation=False,**extra)

def settle(item,c,g,days,adaptive):
    qty=item["filled"];buy=item["notional"];buy_fee=item["fee"];a=c["atr"]
    require(integer(qty,1,1000000) and integer(buy,1,10**12) and
        buy_fee==fee(buy,30) and type(a) in (int,float) and isfinite(a) and a>0,"ENTRY")
    require(list(g.day)==days and len(days)==5,"PATH")
    if not adaptive or c["regime"] not in ("D","V"):
        return exit_.settle_position(item,c,g,days)
    avg=Fraction(buy,qty);atr=Fraction(str(a))
    stop=max(1,(avg-Fraction(3,2)*atr).__floor__())
    target=(avg+Fraction(5,2)*atr).__ceil__()
    require(stop<avg<target<=100000000,"LEVELS")
    marks=[];reason=None;px=None
    for i,(_,bar) in enumerate(g.iterrows()):
        close=price(bar.close)
        if i and reason is None:reason,px=exit_.exit_bar(bar,stop,target,i==4)
        if reason is None:marks.append(qty*close)
        else:marks.append(qty*px-fee(qty*px,30))
    require(reason is not None,"EXIT")
    return dict(marks=[dict(value=v) for v in marks],pnl_krw=marks[-1]-buy-buy_fee,
        entry_fee=buy_fee,exit_fee=fee(qty*px,30),stop=stop,target=target,exit_reason=reason)

def variant(rd,books,observed,frames,days,name):
    rule=VARIANTS[name];rd=deepcopy(rd)
    original=rd["arms"][BASE]["candidates"]
    require(all(c["regime"] in ("A","S","D","V") for c in original),"REGIME")
    candidates=[c for c in original if c["regime"] in rule["regimes"]]
    rd["arms"][BASE]["candidates"]=candidates
    # Preserve five fixed slots, no recycling of unused capital. Half sizing
    # consumes less displayed depth at its own prices, not half the old PnL.
    report=preview.preview_round(rd,observed,books,capital=audit.CAPITAL//2 if rule["half"] else audit.CAPITAL)
    require(report["state"]=="DEPTH_PREVIEW_ONLY","PREVIEW")
    arm=report["arms"][BASE];items=arm["candidates"]
    require(len(items)==len(candidates),"COUNT")
    positions=[];unfilled=0
    for item,c in zip(items,candidates):
        require(item["receipt_sha256"]==c["receipt_sha256"] and item["state"] in
                ("SNAPSHOT_FULL","SNAPSHOT_PARTIAL","SNAPSHOT_NO_FILL","NO_BUDGET"),"BOOK")
        if not item["filled"]:unfilled+=1;continue
        g=frames[c["market"]]
        g=g[g.code.eq(c["code"])&g.day.isin(days)].sort_values("day")
        positions.append(settle(item,c,g,days,rule["adaptive"]))
    cash=audit.CAPITAL-arm["preview_cost"];require(cash>=0,"CASH")
    peak=audit.CAPITAL;dd=0.
    for i in range(5):
        equity=cash+sum(p["marks"][i]["value"] for p in positions)
        peak=max(peak,equity);dd=min(dd,100*(equity/peak-1))
    pnl=sum(p["pnl_krw"] for p in positions)
    require(equity==audit.CAPITAL+pnl,"RECONCILE")
    return dict(filled=len(positions),unfilled=unfilled,excluded=len(original)-len(candidates),
        pnl_krw=pnl,fees_krw=sum(p["entry_fee"]+p["exit_fee"] for p in positions),
        return_pct=100*pnl/audit.CAPITAL,daily_mark_mdd_pct=dd)

def evaluate(entries,parents,frames,sessions,now,hashes,times):
    # Baseline audit validates every immutable entry and source continuity
    # before any counterfactual replay. A failed/missing round blocks discovery.
    baseline=audit.evaluate(entries,parents,frames,sessions,now,hashes,times)
    if baseline["state"] not in ("NO_DEPTH_ENTRIES","DEPTH_OUTCOMES_RESEARCH_ONLY"):
        return base("VARIANT_DATA_QUALITY_HOLD",settled_rounds=0,proposals=[],rounds=[])
    if not entries:return base("VARIANT_COLLECTING",settled_rounds=0,proposals=[],rounds=[])
    ds=f.days_checked(sessions);by={x[0]:x for x in entries};rounds=[]
    for i,info in enumerate(baseline["rounds"]):
        if info["state"]!="SETTLED_RESEARCH_ONLY":continue
        parent=parents[i];day=parent[0];j=ds.index(day)
        days=[x.strftime("%Y%m%d") for x in ds[j:j+5]]
        require(len(days)==5,"MATURITY")
        q=store.read_batch(by[day],parents[:i+1],ds,hashes,times)
        obs=stamp(q["receipt"]["observed_at"])
        rd=bridge.build(parents[:i+1],ds,obs,hashes,times)["rounds"][-1]
        rounds.append(dict(entry_day=day.isoformat(),baseline=info["arms"][BASE],
            variants={name:variant(rd,q["books"],obs,frames,days,name) for name in VARIANTS}))
    n=len(rounds);proposals=[];metrics={}
    for name in VARIANTS:
        x=[r["variants"][name] for r in rounds];b=[r["baseline"] for r in rounds]
        fills=sum(v["filled"] for v in x);base_fills=sum(v["filled"] for v in b)
        delta=mean(v["return_pct"]-a["round_return_pct"] for v,a in zip(x,b)) if n else None
        ret=mean(v["return_pct"] for v in x) if n else None
        dd=min((v["daily_mark_mdd_pct"] for v in x),default=None)
        bdd=min((v["daily_mark_mdd_pct"] for v in b),default=None)
        metrics[name]=dict(fills=fills,baseline_fills=base_fills,mean_difference_pp=delta,
            mean_return_pct=ret,worst_daily_mark_mdd_pct=dd,baseline_worst_mdd_pct=bdd,
            excluded=sum(v["excluded"] for v in x),fees_krw=sum(v["fees_krw"] for v in x))
        if n>=12 and min(fills,base_fills)>=30 and delta>=.10 and ret>0 and dd>=bdd-1:
            v=dict(variant=name,policy_sha256=POLICY_SHA,discovery_through=rounds[-1]["entry_day"],
                discovery_sha256=f.digest(rounds),future_validation_required=True,adoption="HOLD",
                orders_enabled=False,auto_apply=False)
            proposals.append(dict(v,proposal_sha256=f.digest(v)))
    return base("VARIANT_DISCOVERY_REVIEW_ONLY" if n>=12 else "VARIANT_COLLECTING",
        settled_rounds=n,rounds=rounds,metrics=metrics,proposals=proposals)

def run(env=None):
    import os
    env=os.environ if env is None else env
    if env.get("NOVA_PAPER_VARIANT_RESEARCH_ENABLED")!="1":return base("VARIANT_DISABLED")
    source=env.get("NOVA_ATR_SOURCE_READ_DSN","");writer=env.get(audit.preflight.KEY,"")
    require(bool(source and writer),"CONFIGURATION")
    q=audit.run(source,writer,evaluator=evaluate)
    if q.get('policy_sha256')!=POLICY_SHA:
        return base('VARIANT_SOURCE_BLOCKED',proposals=[],rounds=[],settled_rounds=0)
    return q

if __name__=="__main__":
    import json
    try:print(json.dumps(run(),allow_nan=False),flush=True)
    except Exception as e:
        print(json.dumps(base("VARIANT_BLOCKED",error_type=type(e).__name__)),flush=True)
        raise SystemExit(1) from None
