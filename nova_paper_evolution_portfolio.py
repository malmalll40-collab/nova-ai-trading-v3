"""Read-only portfolio replay of persisted pre-open evolution observations.

Use original five-session horizon and pre-open entry, not the following-day
manual model. Price paths and archive hashes must be independently verified by
the caller. Reuse the original continuity/prefix check before pricing selected
candidates. Whole KRW prices and shares; no broker fills, actual orders, DB
writes, scheduling, or production signal changes.
"""
from datetime import date
from math import floor,isfinite
import nova_evolution_forward_contract as f
import nova_evolution_forward_outcomes as o
import nova_paper_evolution_bridge as bridge
from krx_publication import local,latest_published
from nova_paper_cloud_ledger import require,integer,fee
from nova_paper_league_rounds import _quantity

POLICY=dict(version="PAPER_EVOLUTION_PORTFOLIO_V1",selection_sha256=bridge.POLICY_SHA,
            cost_bps_per_side=30,hold=5,max_positions=5,
            limit_price="FLOOR_KRW_STRICT_PENETRATION_NOT_EXCHANGE_TICK_PROOF",
            exit="FIXED_FIFTH_SESSION_CLOSE",drawdown="ROUND_END_ONLY",
            allocation="EQUAL_SLOTS_NO_INTRAROUND_REUSE",virtual_only=True,orders_enabled=False)
POLICY_SHA=f.digest(POLICY)

def price(v):
    require(isfinite(float(v)) and float(v).is_integer() and 1<=float(v)<=100000000,"INTEGER_RAW_PRICE")
    return int(v)

def selected_fill(candidate,result,frame,days):
    status=result["status"]
    if status in ("unknown","no_fill"):return dict(status=status)
    require(status=="resolved","OUTCOME")
    g=frame[frame.code.eq(candidate["code"])&frame.day.isin(days)].sort_values("day")
    require(list(g.day)==days,"PRICE_PATH")
    first=g.iloc[0];entry=price(first.open);close=price(g.iloc[-1].close)
    if candidate["arm"]=="breakout_limit_half_atr":
        limit=floor(float(candidate["reference"])-.5*float(candidate["atr"]))
        if limit<=0 or (entry>limit and price(first.low)>=limit):
            return dict(status="no_fill_rounded")
        entry=min(entry,limit)
    return dict(status="filled",entry=entry,exit=close)

def evaluate(rows,frames,sessions,now,source_days,source_times,*,capital=10000000):
    require(integer(capital,100000,10**12),"CAPITAL")
    candidates=bridge.build(rows,sessions,now,source_days,source_times)
    ds=f.days_checked(sessions);now=local(now);pub=latest_published(now,ds)
    arms=f.POLICY["arms"];bps=POLICY["cost_bps_per_side"];slots=POLICY["max_positions"]
    stats={a:dict(cash=capital,peak=capital,round_end_mdd_pct=0.,filled=0,wins=0,fees=0,
                 no_fill=0,no_fill_rounded=0,no_budget=0,trajectory=[],rounds=0) for a in arms}
    diagnostics=[];blocked=False;expected=ds.index(f.ANCHOR)
    hash_keys={x[0] for x in source_days}
    for row,rd in zip(rows,candidates["rounds"]):
        j=ds.index(row[0]);q=o.read_batch(row);stored=local(row[-1])
        info=dict(entry_day=rd["entry_day"],batch_digest=rd["batch_digest"],unavailable=rd["unavailable"],
                  state="PENDING",arms={a:dict(eligible=rd["arms"][a]["eligible"],selected=len(rd["arms"][a]["candidates"])) for a in arms})
        diagnostics.append(info)
        if j!=expected:
            info["state"]="MISSING_OBSERVATION_ROUND";blocked=True
        expected=j+f.POLICY["step_sessions"]
        if blocked:
            if info["state"]=="PENDING":info["state"]="BLOCKED_PRIOR_ROUND"
            continue
        if j+f.H-1>=len(ds) or pub is None or pub<ds[j+f.H-1]:
            blocked=True;continue
        if not rd["cohort_complete"]:
            info["state"]="UNAVAILABLE_PANEL";blocked=True;continue
        days=[d.strftime("%Y%m%d") for d in ds[j:j+f.H]]
        # No outcome from an unpublished or unverified archive day.
        if any(d not in hash_keys or not stored<local(source_times[d])<=now for d in days):
            info["state"]="MISSING_OUTCOME_ARCHIVE";blocked=True;continue
        selected={x['receipt_sha256'] for a in arms for x in rd['arms'][a]['candidates']}
        outcomes=o.replay(q,frames,ds,now,source_days,source_times,stored,selected_receipts=selected)
        by={(x["receipt_sha256"],x["arm"]):x for x in outcomes}
        require(len(by)==len(outcomes),"OUTCOME_IDENTITY")
        fills={}
        for a in arms:
            fills[a]=[]
            for x in rd["arms"][a]["candidates"]:
                key=(x["receipt_sha256"],a)
                require(key in by and by[key]["market"]==x["market"] and by[key]["code"]==x["code"],"OUTCOME_IDENTITY")
                v=selected_fill(x,by[key],frames[x["market"]],days)
                fills[a].append(dict(market=x["market"],code=x["code"],receipt_sha256=x["receipt_sha256"],regime=x["regime"],**v))
            info["arms"][a]["outcomes"]=fills[a]
        if any(v["status"]=="unknown" for vs in fills.values() for v in vs):
            info["state"]="UNKNOWN_SELECTED_PATH";blocked=True;continue
        for a in arms:
            s=stats[a];budget=s["cash"]//slots;delta=0
            for v in fills[a]:
                if v["status"]!="filled":
                    s[v["status"]]+=1;continue
                qty=_quantity(budget,v["entry"],bps)
                if qty==0:s["no_budget"]+=1;v["quantity"]=0;continue
                buy=qty*v["entry"];sell=qty*v["exit"];cost=fee(buy,bps)+fee(sell,bps)
                pnl=sell-buy-cost;delta+=pnl;s["fees"]+=cost;s["wins"]+=pnl>0;s["filled"]+=1
                v.update(quantity=qty,pnl=pnl,fees=cost)
            s["cash"]+=delta;require(integer(s["cash"],0,10**12),"CASH_LIMIT")
            s["peak"]=max(s["peak"],s["cash"]);s["rounds"]+=1
            s["round_end_mdd_pct"]=min(s["round_end_mdd_pct"],100*(s["cash"]/s["peak"]-1))
            s["trajectory"].append(dict(day=ds[j+f.H-1].isoformat(),cash=s["cash"]))
        info["state"]="SETTLED_RESEARCH"
    for s in stats.values():
        # No observed settled rounds means no performance number, not 0% performance.
        s["net_pct"]=100*(s["cash"]/capital-1) if s["rounds"] else None
        s["win_pct"]=100*s["wins"]/s["filled"] if s["filled"] else None
    # A missing mature round after the last observed batch also blocks comparison.
    missing_due=pub is not None and expected+f.H-1<len(ds) and pub>=ds[expected+f.H-1]
    complete=bool(rows) and not blocked and not missing_due and all(s["rounds"]==len(rows) for s in stats.values())
    return dict(state="NO_OBSERVATION_BATCHES" if not rows else "COMPLETE_RESEARCH" if complete else "INCOMPLETE_RESEARCH",
                policy=POLICY.copy(),policy_sha256=POLICY_SHA,initial_capital=capital,
                observed_batches=len(rows),missing_mature_round=bool(missing_due),rounds=diagnostics,arms=stats,
                comparison_order=sorted(arms,key=lambda a:(-stats[a]["cash"],a)) if complete else [],
                ranking_authorized=False,independent_performance_verified=False,signal_authorized=False,
                orders_enabled=False,virtual_only=True,provider_calls=0,db_write=False)
