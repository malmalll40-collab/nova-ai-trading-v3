"""Offline equal-capital, synchronized round portfolio research.

Each arm receives the same starting cash, cost policy, calendar and universe.
A round freezes selections before its first session; all positions liquidate
within its fixed horizon. No cash reuse inside a round. No inferred fills,
provider calls, live rankings, signal promotion, scheduler or database writes.
Calendar/source verification remains the caller's responsibility.
"""
from math import isfinite
from nova_paper_cloud_ledger import require,integer,fee,SYMBOL,STRATEGY
from nova_paper_execution_model import freeze,settle,session

MAX_ROUNDS=60
MAX_SYMBOLS=100
MAX_ARMS=12

def _quantity(budget,price,bps):
    # Exact whole-share sizing including ceil-rounded KRW costs.
    lo,hi=0,min(1000000,budget//price)
    while lo<hi:
        mid=(lo+hi+1)//2
        if mid*price+fee(mid*price,bps)<=budget:lo=mid
        else:hi=mid-1
    return lo

def evaluate(*,arms,rounds,bars,completed_through,capital=10000000,buy_bps=30,sell_bps=30,hold=5,max_positions=5):
    require(isinstance(arms,list) and 2<=len(arms)<=MAX_ARMS and all(isinstance(a,str) and STRATEGY.fullmatch(a) for a in arms) and len(set(arms))==len(arms),"ARMS")
    require(integer(capital,100000,10**12) and integer(buy_bps,0,100) and integer(sell_bps,0,100),"CAPITAL_COST")
    require(integer(hold,1,20) and integer(max_positions,1,20),"POLICY")
    require(isinstance(rounds,list) and len(rounds)<=MAX_ROUNDS and isinstance(bars,dict),"ROUNDS")
    cutoff=session(completed_through)
    last=None;validated=[]
    for r in rounds:
        require(isinstance(r,dict) and set(r)=={"entry_day","sessions","observed_at","signal_day","symbols","plans"},"ROUND")
        ds=r["sessions"];require(isinstance(ds,list) and 2<=len(ds)<=30,"CALENDAR")
        # Validate the common calendar/horizon even when no arm selects a stock.
        common=dict(observed_at=r["observed_at"],signal_day=r["signal_day"],entry_day=r["entry_day"],sessions=ds,hold=hold,buy_bps=buy_bps,sell_bps=sell_bps)
        freeze(**common,kind="next_open",limit=None,stop=1,target=100000000)
        i=ds.index(r["entry_day"]);end=session(ds[i+hold-1])
        require(last is None or session(r["entry_day"])>last,"OVERLAP")
        last=end
        symbols=r["symbols"]
        require(isinstance(symbols,list) and 1<=len(symbols)<=MAX_SYMBOLS and all(isinstance(s,str) and SYMBOL.fullmatch(s) for s in symbols) and symbols==sorted(set(symbols)),"SYMBOLS")
        require(isinstance(r["plans"],dict) and set(r["plans"])==set(arms),"ARM_COVERAGE")
        for arm in arms:
            choices=r["plans"][arm]
            require(isinstance(choices,dict) and set(choices)==set(symbols),"SLOT_COVERAGE")
            require(sum(isinstance(v,dict) for v in choices.values())<=max_positions,"POSITION_CAP")
            for p in choices.values():
                # None = deliberate no-signal; UNAVAILABLE = missing evidence.
                if p is None or p=="UNAVAILABLE":continue
                require(isinstance(p,dict) and freeze(**p)==p and all(p[k]==v for k,v in common.items()),"PLAN_SCOPE")
        validated.append((r,end))
    stats={a:dict(cash=capital,peak=capital,round_end_mdd_pct=0.0,rounds=0,filled=0,wins=0,no_fill=0,gap_cancelled=0,no_budget=0,no_signal=0,unknown=0,pending=0,fees=0,trajectory=[]) for a in arms}
    all_complete=True
    for r,end in validated:
        if end>cutoff:
            all_complete=False
            for arm in arms:stats[arm]["pending"]+=1
            continue
        outcomes={}
        # A missing observation or price path blocks the entire round's cash
        # update for every arm, preserving apples-to-apples ranking.
        for arm in arms:
            z=[]
            for sym,p in r["plans"][arm].items():
                if p is None:o={"state":"NO_SIGNAL"}
                elif p=="UNAVAILABLE":o={"state":"UNKNOWN"}
                else:o=settle(p,bars.get(sym),completed_through)
                z.append(o)
            outcomes[arm]=z
        unknown={a:sum(o["state"]=="UNKNOWN" for o in outcomes[a]) for a in arms}
        if any(unknown.values()):
            all_complete=False
            for a in arms:stats[a]["unknown"]+=unknown[a]
            # Do not simulate later rounds from an invented balance.
            break
        for arm in arms:
            s=stats[arm];budget=s["cash"]//max_positions;delta=0
            for o in outcomes[arm]:
                k=o["state"]
                if k!="FILLED":
                    names={"NO_SIGNAL":"no_signal","NO_FILL":"no_fill","GAP_CANCELLED":"gap_cancelled"}
                    require(k in names,"OUTCOME_STATE");s[names[k]]+=1;continue
                n=_quantity(budget,o["entry_price"],buy_bps)
                if n==0:s["no_budget"]+=1;continue
                buy=n*o["entry_price"];sell=n*o["exit_price"]
                costs=fee(buy,buy_bps)+fee(sell,sell_bps)
                pnl=sell-buy-costs;delta+=pnl;s["fees"]+=costs;s["filled"]+=1;s["wins"]+=pnl>0
            s["cash"]+=delta;require(integer(s["cash"],0,10**12),"CASH_LIMIT")
            s["peak"]=max(s["peak"],s["cash"]);s["rounds"]+=1
            s["round_end_mdd_pct"]=min(s["round_end_mdd_pct"],100*(s["cash"]/s["peak"]-1))
            s["trajectory"].append(dict(day=end.isoformat(),cash=s["cash"]))
    for s in stats.values():
        s["net_pct"]=100*(s["cash"]/capital-1)
        s["win_pct"]=100*s["wins"]/s["filled"] if s["filled"] else None
    # A complete fixture cohort may be compared descriptively; never present
    # a live leaderboard or superiority claim from pending/missing observations.
    comparable=bool(validated) and all_complete and all(s["rounds"]==len(validated) for s in stats.values())
    comparison=sorted(arms,key=lambda a:(-stats[a]["cash"],a)) if comparable else []
    return dict(state="COMPLETE_RESEARCH" if comparable else "INCOMPLETE_RESEARCH",arms=stats,
                comparison_order=comparison,ranking_authorized=False,independent_performance_verified=False,
                orders_enabled=False,virtual_only=True,provider_calls=0,db_write=False,
                policy=dict(capital=capital,buy_bps=buy_bps,sell_bps=sell_bps,hold=hold,max_positions=max_positions,
                            allocation="EQUAL_FIXED_ROUND_SLOTS_NO_INTRAROUND_REUSE",
                            drawdown="ROUND_END_ONLY_NOT_DAILY_MDD"))
