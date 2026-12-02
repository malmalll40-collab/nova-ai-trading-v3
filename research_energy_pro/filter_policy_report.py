"""Post-review fixed factorial research; no tuning, replacement, or adoption.
Compare original PRO with first-rank, prior-market UP, and intersection.
Empty slots are zero opportunities, not portfolio returns.
"""
from research_energy_pro.adaptive import score
from research_energy_pro.comparison import paired_lower
from research_energy_pro.manual_outcome import outcome
import math,random

POLICIES=("pro","first_only","up_only","first_and_up")

def slot_lower(deltas,block=10,reps=2000):
    n=len(deltas)
    if n<block:return None
    rng=random.Random(20261202);out=[]
    for _ in range(reps):
        sample=[]
        while len(sample)<n:
            i=rng.randrange(n-block+1)
            sample.extend(deltas[i:i+block])
        out.append(sum(sample[:n])/n)
    return sorted(out)[max(0,math.ceil(.05*reps)-1)]

def report(selected,days,bars,contexts,markets):
    if days!=sorted(set(days)) or not days:raise ValueError("calendar")
    results={}
    for h in (5,10,20):
        for fee in (60,30):
            daily={}
            for d in days[:-h]:
                picks=selected[d]["pro"]
                if len(picks)>2 or len(picks)!=len(set(picks)):raise ValueError("rank")
                rows={p:[] for p in POLICIES}
                for i,c in enumerate(picks):
                    market=markets.get((d,c),"UNKNOWN")
                    trend=contexts.get(d,{}).get(market,("UNKNOWN","UNKNOWN"))[0]
                    if market not in ("KOSPI","KOSDAQ","UNKNOWN") or trend not in ("UP","DOWN","SIDEWAYS","UNKNOWN"):raise ValueError("context")
                    r=outcome(d,c,days,bars,h,fee)
                    rows["pro"].append(r)
                    if i==0:rows["first_only"].append(r)
                    if trend=="UP":
                        rows["up_only"].append(r)
                        if i==0:rows["first_and_up"].append(r)
                daily[d]=rows
            split=int(len(days)*.7)
            phases={}
            for phase,ds in (("all_mature",days[:-h]),("earlier_purged",days[:max(0,split-h)]),("later_reviewed",days[split:-h])):
                m={p:score([(d,daily[d][p]) for d in ds]) for p in POLICIES}
                base=m["pro"];comparisons={}
                for p in POLICIES[1:]:
                    a=m[p]
                    def diff(k):
                        return None if a[k] is None or base[k] is None else a[k]-base[k]
                    pairs=[];deltas=[]
                    for d in ds:
                        x,y=[score([(d,daily[d][k])]) for k in (p,"pro")]
                        pairs.append((x["clean"],x["mature"],y["clean"],y["mature"]))
                        deltas.append(x["slot_mean_unknown_minus100_pct"]-y["slot_mean_unknown_minus100_pct"])
                    enough=all(x["mature"]>=30 and x["signal_days"]>=20 and x["unknown_pct"] is not None and x["unknown_pct"]<=5 for x in (a,base))
                    comparisons[p]=dict(precision_gain_pp=diff("precision_pct"),adverse_delta_pp=diff("adverse_pct"),
                        slot_stress_gain_pp=diff("slot_mean_unknown_minus100_pct"),
                        retained_pct=100*a["mature"]/base["mature"] if base["mature"] else None,
                        sample_floor_met=enough,exploratory_precision_lower95_pp=paired_lower(pairs) if enough else None,
                        exploratory_slot_lower95_pp=slot_lower(deltas) if enough else None)
                phases[phase]=dict(sessions=len(ds),strategies=m,comparisons=comparisons)
            results[f"{h}d_{fee}bps"]=phases
    return dict(status="POST_REVIEW_FIXED_FILTER_FACTORIAL",results=results,retrospective_only=True,
                independent_holdout=False,prospective_receipt=False,strategy_adoption="HOLD",orders_enabled=False,
                note="Hypotheses chosen after seeing rank/regime results. No confirmatory claim; nested correlated samples, multiple comparisons, same two-slot denominator; no replacement when filtered.")

def self_test():
    from datetime import date,timedelta
    ds=[(date(2026,1,1)+timedelta(days=i)).strftime("%Y%m%d") for i in range(30)]
    s={d:dict(pro=["000001","000002"]) for d in ds}
    b={(d,c):dict(open=100,high=110,low=99,close=105,delta=0,shares=1000,volume=100) for d in ds for c in ("000001","000002")}
    ctx={d:{"KOSPI":("SIDEWAYS","NORMAL"),"KOSDAQ":("UP","NORMAL")} for d in ds}
    markets={(d,c):"KOSPI" if c=="000001" else "KOSDAQ" for d in ds for c in ("000001","000002")}
    x=report(s,ds,b,ctx,markets)
    a=x["results"]["5d_60bps"]["all_mature"]
    assert a["strategies"]["pro"]["mature"]==50
    assert a["strategies"]["first_only"]["mature"]==25 and a["strategies"]["up_only"]["mature"]==25
    assert a["strategies"]["first_and_up"]["mature"]==0
    assert a["comparisons"]["first_and_up"]["retained_pct"]==0
    assert a["comparisons"]["first_only"]["exploratory_precision_lower95_pp"] is None
    assert slot_lower([.25]*30)==.25
    assert not x["independent_holdout"] and x["strategy_adoption"]=="HOLD"
    print("FILTER_FACTORIAL_SYNTHETIC_OK")
if __name__=="__main__":self_test()
