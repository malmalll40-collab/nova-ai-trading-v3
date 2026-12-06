"""Research-only evaluation of a pre-entry frozen program-flow cohort.

No API, DB connection, orders or production scoring. The caller supplies the
private plan bytes, a trusted stored receipt and independently reviewed KRX
calendar and price panel. A digest is integrity evidence, not a signature.
"""
import hashlib
import json
from datetime import datetime, date, time
from decimal import Decimal as D
from zoneinfo import ZoneInfo

KST=ZoneInfo("Asia/Seoul")

def stamp(v):
    t=datetime.fromisoformat(v) if isinstance(v,str) else v
    if not isinstance(t,datetime) or t.utcoffset() is None:
        raise ValueError("TIMEZONE")
    return t

def evaluate(plan_bytes, receipt, rows, *, reviewed_sessions, now):
    now=stamp(now)
    if hashlib.sha256(plan_bytes).hexdigest()!=receipt["plan_sha256"]:
        raise ValueError("PLAN_DIGEST")
    p=json.loads(plan_bytes)
    days=p["planned_sessions"]
    universe=p["universe"]
    selected=p["selected"]
    if (len(days)!=5 or days!=sorted(set(days))
        or any(date.fromisoformat(d).weekday()>=5 for d in days)
        or tuple(days)!=tuple(reviewed_sessions)):
        raise ValueError("CALENDAR")
    if (len(universe)!=10 or len(set(universe))!=10 or len(selected)!=7
        or len(set(selected))!=7 or not set(selected)<set(universe)):
        raise ValueError("COHORT")
    if (receipt["report_sha256"]!=p["source_report_sha256"]
        or receipt["universe"]!=universe or receipt["selected"]!=selected
        or receipt["rule"]!=p["rule"]):
        raise ValueError("RECEIPT")
    if not p["research_only"] or p["live_promotion_authorized"] or p["orders_enabled"]:
        raise ValueError("RESEARCH_ONLY")
    entry=datetime.combine(date.fromisoformat(days[0]),time(9),KST)
    cutoff=datetime.combine(date.fromisoformat(days[-1]),time(15,30),KST)
    freeze=stamp(p["frozen_at"])
    if not freeze<=stamp(receipt["recorded_at"])<entry or stamp(receipt["first_entry_at"])!=entry:
        raise ValueError("PRE_ENTRY_RECEIPT")
    if now<cutoff:
        raise ValueError("OUTCOME_NOT_AVAILABLE")
    obs=p["observed"]
    if (len(obs)!=10 or {x["symbol"] for x in obs}!=set(universe)
        or any(stamp(x["observed_at"])>freeze for x in obs)):
        raise ValueError("OBSERVATION")
    cost=D(str(p["round_trip_cost_fraction"]))
    if not cost.is_finite() or not 0<=cost<1 or cost!=D(str(receipt["round_trip_cost"])):
        raise ValueError("COST")
    panel={}
    for row in rows:
        key=(row["symbol"],row["date"])
        if key in panel or key[0] not in universe or key[1] not in days:
            raise ValueError("PANEL_IDENTITY")
        close_time=datetime.combine(date.fromisoformat(key[1]),time(15,30),KST)
        if not close_time<=stamp(row["available_at"])<=now:
            raise ValueError("PANEL_AVAILABILITY")
        op,cl,lo,hi=(D(str(row[k])) for k in ("open","close","low","high"))
        if not all(x.is_finite() and x>0 for x in (op,cl,lo,hi)) or not lo<=min(op,cl)<=max(op,cl)<=hi:
            raise ValueError("OHLC")
        panel[key]=(op,cl,lo,hi)
    if set(panel)!={(s,d) for s in universe for d in days}:
        raise ValueError("INCOMPLETE_PANEL")
    def metrics(symbols):
        first=[]; last=[]; adverse=[]
        for s in symbols:
            op=panel[s,days[0]][0]
            first.append(panel[s,days[0]][1]/op-1-cost)
            last.append(panel[s,days[-1]][1]/op-1-cost)
            adverse.append(min(D(0),min(panel[s,d][2] for d in days)/op-1))
        def mean_pct(xs):return float(100*sum(xs)/len(xs))
        return dict(n=len(symbols),day1_net_mean_pct=mean_pct(first),
                    day5_net_mean_pct=mean_pct(last),
                    day5_positive_fraction=sum(x>0 for x in last)/len(last),
                    mean_adverse_excursion_pct=mean_pct(adverse))
    groups={"selected":metrics(selected),"remainder":metrics([s for s in universe if s not in selected]),"all":metrics(universe)}
    return {"status":"COMPLETE_EXPLORATORY_ONLY","groups":groups,
            "selected_minus_remainder_day5_pp":groups["selected"]["day5_net_mean_pct"]-groups["remainder"]["day5_net_mean_pct"],
            "selected_minus_all_day5_pp":groups["selected"]["day5_net_mean_pct"]-groups["all"]["day5_net_mean_pct"],
            "plan_sha256":receipt["plan_sha256"],"baseline_nova_comparison_available":False,
            "scope_independently_verified":False,"historical_availability_verified":False,
            "research_only":True,"orders_enabled":False,"live_promotion_authorized":False}
