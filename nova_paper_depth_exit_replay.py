"""Independent hypothetical exit/mark replay after a verified depth-entry receipt.

Five-session experiment, with 2 ATR stop and 3 ATR target around actual
hypothetical average entry. Entry-session close marks only: OHLC extremes
may predate the depth snapshot. Subsequent sessions use stop-first on both
touches, opening gaps and fixed fifth close. No fill/queue/persistence proof.
No provider, DB write, scheduler, actual order or production signal changes.
"""
from datetime import date, datetime
from fractions import Fraction
from math import isfinite
from nova_paper_cloud_ledger import require, integer, fee, stamp
from nova_paper_evolution_portfolio import price
from krx_publication import local, latest_published
import nova_evolution_forward_contract as f
import nova_evolution_forward_outcomes as outcomes
import nova_paper_depth_receipt as entry
import nova_paper_evolution_bridge as bridge

POLICY = dict(version="PAPER_DEPTH_EXIT_V1",entry_policy_sha256=entry.POLICY_SHA,
              stop_atr=2,target_atr=3,horizon=5,cost_bps_per_side=30,
              first_day="CLOSE_MARK_ONLY_NO_INTRADAY_EXIT",
              both_touched="STOP_FIRST",target_gap="TARGET_CAP",
              exit="FIFTH_SESSION_CLOSE",capital=entry.POLICY["capital"],
              allocation="FIXED_SLOTS",virtual_only=True,orders_enabled=False)
POLICY_SHA=f.digest(POLICY)

def base(state):
    return dict(state=state,policy_sha256=POLICY_SHA,virtual_only=True,
                orders_enabled=False,execution_authorized=False,signal_authorized=False,
                independent_performance_verified=False,actual_fill_verified=False,
                persistence_verified=False,db_write=False,provider_calls=0,
                account_mutation=False,comparison_order=[])

def levels(notional,qty,atr):
    require(integer(notional,1,10**12) and integer(qty,1,1000000),"ENTRY")
    require(type(atr) in (int,float) and isfinite(atr) and atr>0,"ATR")
    avg=Fraction(notional,qty);a=Fraction(str(atr))
    # Whole KRW floors, not exchange tick validation.
    stop=max(1,(avg-2*a).__floor__());target=(avg+3*a).__ceil__()
    require(Fraction(stop)<avg<target<=100000000,"LEVELS")
    return stop,target

def exit_bar(bar,stop,target,final):
    o,h,l,c=[price(bar[k]) for k in ("open","high","low","close")]
    require(l<=min(o,c)<=max(o,c)<=h,"OHLC")
    if o<=stop:return "STOP_GAP",o
    if o>=target:return "TARGET_GAP_CAPPED",target
    if l<=stop:return "STOP",stop
    if h>=target:return "TARGET",target
    if final:return "HORIZON",c
    return None,None

def settle_position(item,candidate,g,days):
    qty=item["filled"];buy=item["notional"];buy_fee=item["fee"]
    require(integer(qty,1,1000000) and integer(buy,1,10**12) and
            buy_fee==fee(buy,POLICY["cost_bps_per_side"]),"ENTRY")
    require(list(g.day)==days and len(days)==POLICY["horizon"],"PATH")
    stop,target=levels(buy,qty,candidate["atr"])
    marks=[];reason=None;sell_px=None;exit_day=None
    for i,(_,bar) in enumerate(g.iterrows()):
        close=price(bar.close)
        if i and reason is None:
            reason,sell_px=exit_bar(bar,stop,target,i==len(days)-1)
            if reason is not None:exit_day=days[i]
        if reason is None:marks.append(dict(day=days[i],value=qty*close,closed=False))
        else:
            proceeds=qty*sell_px;cost=fee(proceeds,POLICY["cost_bps_per_side"])
            marks.append(dict(day=days[i],value=proceeds-cost,closed=True))
    require(reason is not None,"EXIT")
    return dict(symbol=item["symbol"],receipt_sha256=item["receipt_sha256"],
                quantity=qty,entry_notional=buy,entry_fee=buy_fee,
                stop=stop,target=target,exit_day=exit_day,exit_price=sell_px,
                exit_reason=reason,exit_fee=cost,pnl_krw=proceeds-cost-buy-buy_fee,
                marks=marks)

def evaluate(receipt,rows,frames,sessions,now,source_days,source_times,books):
    """Audit a single mature complete cohort; no interim performance claims."""
    try:
        require(isinstance(receipt,dict) and isinstance(now,datetime) and now.utcoffset() is not None,"CLOCK")
        now=local(now);ds=f.days_checked(sessions)
        observed=stamp(receipt["observed_at"])
        require(observed<=now,"CLOCK")
        if entry.verify(receipt,rows,sessions,source_days,source_times,books)["state"]!="RECEIPT_MATCH":
            return base("ENTRY_RECEIPT_BLOCKED")
        day=date.fromisoformat(receipt["entry_day"]);j=ds.index(day)
        end=j+POLICY["horizon"]-1;pub=latest_published(now,ds)
        if end>=len(ds) or pub is None or pub<ds[end]:
            return base("PENDING_MATURITY")
        days=[x.strftime("%Y%m%d") for x in ds[j:end+1]]
        if any(d not in source_times or not observed<local(source_times[d])<=now for d in days):
            return base("OUTCOME_ARCHIVE_BLOCKED")
        rd=bridge.build(rows,sessions,observed,source_days,source_times)["rounds"][-1]
        q=outcomes.read_batch(rows[-1])
        ids={x["receipt_sha256"] for arm in f.POLICY["arms"] for x in rd["arms"][arm]["candidates"]}
        checked=outcomes.replay(q,frames,ds,now,source_days,source_times,rows[-1][-1],selected_receipts=ids)
        by={(v["receipt_sha256"],v["arm"]):v for v in checked}
        require(len(by)==len(checked),"OUTCOME_IDENTITY")
        arms={};cap=POLICY["capital"]
        for arm in f.POLICY["arms"]:
            src=receipt["preview"]["arms"][arm]
            items=src["candidates"];candidates=rd["arms"][arm]["candidates"]
            require(len(items)==len(candidates),"CANDIDATE_SCOPE")
            positions=[];unfilled=0
            for item,c in zip(items,candidates):
                require(item["receipt_sha256"]==c["receipt_sha256"],"CANDIDATE_SCOPE")
                if not item["filled"]:unfilled+=1;continue
                verified=by[(c["receipt_sha256"],arm)]
                if verified["status"] not in ("resolved","no_fill"):
                    return base("OUTCOME_CONTINUITY_BLOCKED")
                require(verified["market"]==c["market"] and verified["code"]==c["code"],"OUTCOME_IDENTITY")
                g=frames[c["market"]]
                g=g[g.code.eq(c["code"])&g.day.isin(days)].sort_values("day")
                positions.append(settle_position(item,c,g,days))
            cash=cap-src["preview_cost"]
            require(cash>=0 and sum(p["entry_notional"]+p["entry_fee"] for p in positions)==src["preview_cost"],"ENTRY_COST")
            curve=[];peak=cap;dd=0.
            for i,d in enumerate(days):
                equity=cash+sum(p["marks"][i]["value"] for p in positions)
                require(integer(equity,0,10**12),"EQUITY")
                peak=max(peak,equity);dd=min(dd,100*(equity/peak-1))
                curve.append(dict(day=d,equity=equity,return_pct=100*(equity/cap-1)))
            pnl=sum(p["pnl_krw"] for p in positions)
            require(curve[-1]["equity"]==cap+pnl,"RECONCILE")
            arms[arm]=dict(positions=positions,filled=len(positions),unfilled=unfilled,
                           pnl_krw=pnl,fees=sum(p["entry_fee"]+p["exit_fee"] for p in positions),
                           win_pct=100*sum(p["pnl_krw"]>0 for p in positions)/len(positions) if positions else None,
                           equity_curve=curve,net_pct=curve[-1]["return_pct"],daily_mark_mdd_pct=dd)
        return dict(base("SETTLED_RESEARCH_ONLY"),entry_receipt_sha256=receipt["receipt_sha256"],
                    source_sha256=f.digest([x for x in source_days if x[0]<=days[-1]]),
                    entry_day=day.isoformat(),arms=arms)
    except (ValueError,TypeError,KeyError,OverflowError,AttributeError):
        return base("REPLAY_BLOCKED")
