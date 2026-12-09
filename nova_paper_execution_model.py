"""Conservative fixed next-session OHLC paper experiment, not broker fills.

Caller must supply independently verified completed exchange sessions and exact
same-scope OHLC. No prediction, market requests, orders, or signal promotion.
"""
from datetime import date
from nova_paper_cloud_ledger import require,integer,stamp,fee
from zoneinfo import ZoneInfo

KST=ZoneInfo("Asia/Seoul")

def session(x):
    require(isinstance(x,str),"SESSION")
    try:d=date.fromisoformat(x)
    except ValueError:raise ValueError("SESSION") from None
    require(d.isoformat()==x,"SESSION")
    return d

def freeze(observed_at,signal_day,entry_day,sessions,kind,limit,stop,target,hold,buy_bps,sell_bps):
    observed=stamp(observed_at).astimezone(KST).date()
    require(isinstance(sessions,list) and 2<=len(sessions)<=30,"CALENDAR")
    ds=[session(x) for x in sessions]
    require(ds==sorted(set(ds)) and observed>=session(signal_day),"CALENDAR")
    future=[d for d in ds if d>observed]
    require(future and session(entry_day)==future[0] and session(signal_day) in ds,"ENTRY_DAY")
    require(kind in ("next_open","next_limit"),"KIND")
    require(limit is None if kind=="next_open" else integer(limit,1,100000000),"LIMIT")
    require(integer(stop,1,100000000) and integer(target,stop+1,100000000),"RISK")
    if limit is not None:require(stop<limit<target,"RISK")
    require(integer(hold,1,20) and len(future)>=hold,"HORIZON")
    require(integer(buy_bps,0,100) and integer(sell_bps,0,100),"COST")
    return dict(observed_at=observed_at,signal_day=signal_day,entry_day=entry_day,sessions=sessions.copy(),kind=kind,
                limit=limit,stop=stop,target=target,hold=hold,buy_bps=buy_bps,sell_bps=sell_bps)

def settle(plan,bars,completed_through):
    require(freeze(**plan)==plan,"PLAN")
    cutoff=session(completed_through)
    required=plan["sessions"][plan["sessions"].index(plan["entry_day"]):][:plan["hold"]]
    result=dict(virtual_only=True,orders_enabled=False,signal_authorized=False,entry_day=required[0])
    if cutoff<session(required[-1]):return dict(result,state="PENDING")
    if not isinstance(bars,dict) or any(d not in bars for d in required):return dict(result,state="UNKNOWN")
    for d in required:
        b=bars[d]
        if not isinstance(b,dict) or set(b)!={"open","high","low","close"} or not all(integer(v,1,100000000) for v in b.values()) or not b["low"]<=min(b["open"],b["close"])<=max(b["open"],b["close"])<=b["high"]:
            return dict(result,state="UNKNOWN")
    first=bars[required[0]]
    limit=plan["limit"];stop=plan["stop"];target=plan["target"]
    if plan["kind"]=="next_limit" and first["open"]>limit and first["low"]>=limit:
        return dict(result,state="NO_FILL",net_pct=0.0)
    entry=first["open"] if limit is None else min(first["open"],limit)
    intraday=limit is not None and first["open"]>limit
    # No entry if an opening gap is already outside the frozen risk envelope.
    if not stop<entry<target:return dict(result,state="GAP_CANCELLED",net_pct=0.0)
    exit_px=None;exit_day=None;why=None
    for i,d in enumerate(required):
        b=bars[d]
        # For an intraday limit fill, a low crossing stop is conservatively
        # charged; a same-day high cannot establish a post-fill profit exit.
        if i and b["open"]<=stop:exit_px=b["open"];why="GAP_STOP"
        elif b["low"]<=stop:exit_px=stop;why="STOP"
        elif i and b["open"]>=target:exit_px=target;why="TARGET"
        elif b["high"]>=target and not (i==0 and intraday):exit_px=target;why="TARGET"
        elif i==len(required)-1:exit_px=b["close"];why="HORIZON"
        if exit_px is not None:exit_day=d;break
    cost=entry+fee(entry,plan["buy_bps"]);proceeds=exit_px-fee(exit_px,plan["sell_bps"])
    return dict(result,state="FILLED",entry_price=entry,exit_price=exit_px,exit_day=exit_day,exit_reason=why,
                net_pct=100*(proceeds/cost-1),cost_basis="ONE_SHARE_ROUNDED_COST",liquidity_verified=False)
