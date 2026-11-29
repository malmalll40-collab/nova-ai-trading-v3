"""Offline fixed-window prospective precision evaluation; no order capability.

Input: externally authenticated official calendar and complete, matured daily
receipts. This module cannot authenticate timestamps, data or calendar itself.
Each day's baseline is a list of {code, gross_pct, mae_pct}; challenger is a
list of codes (subset of baseline). Unknown outcome: both fields None.
"""
import math
import random
from datetime import date

def evaluate(calendar, receipts):
    if len(calendar)!=250 or list(calendar)!=sorted(set(calendar)):
        raise ValueError("expected fixed 250 distinct ordered sessions")
    if any(date.fromisoformat(d).isoformat()!=d for d in calendar):
        raise ValueError("invalid calendar")
    if [r["day"] for r in receipts]!=list(calendar):
        return {"status":"INCONCLUSIVE_MISSING_SESSIONS","orders_enabled":False}
    observations=[]
    for r in receipts:
        if r.get("receipt_verified") is not True or r.get("matured") is not True:
            return {"status":"INCONCLUSIVE_UNVERIFIED_OR_IMMATURE","orders_enabled":False}
        b=r["baseline"]; c=r["challenger"]
        ids=[x["code"] for x in b]
        if len(ids)>2 or len(set(ids))!=len(ids) or len(set(c))!=len(c) or not set(c)<=set(ids):
            raise ValueError("invalid candidate subset")
        day=[]
        for x in b:
            gross,mae=x["gross_pct"],x["mae_pct"]
            if (gross is None)!=(mae is None):
                raise ValueError("partial outcome")
            if gross is not None and (type(gross) not in (int,float) or type(mae) not in (int,float) or not math.isfinite(gross) or not math.isfinite(mae) or gross < -100 or not -100<=mae<=0):
                raise ValueError("invalid outcome")
            day.append((x["code"] in c,gross,mae))
        observations.append(day)
    def daily(fee):
        result=[]
        for day in observations:
            policies=[]
            for sub in (False,True):
                picked=[(g,m) for chosen,g,m in day if not sub or chosen]
                known=[(100*((1+g/100)*(1-fee)/(1+fee)-1),m) for g,m in picked if g is not None]
                n=len(picked); u=n-len(known)
                wins=sum(g>=3 and m>-5 for g,m in known)
                adverse=sum(g<=-5 or m<=-5 for g,m in known)+u
                policies.append((n,wins,adverse,u,sum(g for g,m in known),int(n>0)))
            result.append(policies[0]+policies[1])
        return result
    def summarize(rows):
        s=[sum(x[i] for x in rows) for i in range(12)]
        def policy(i):
            n,w,a,u,net,days=s[i:i+6]
            return dict(signals=n,clean=w,unknown=u,signal_days=days,
                precision=w/n if n else None,risk=a/n if n else None,
                unknown_fraction=u/n if n else None,coverage=days/250,
                mean_net_full_loss=(net-100*u)/n if n else None,
                mean_net_recovery=net/n if n else None)
        b,c=policy(0),policy(6)
        c["clean_retention"]=c["clean"]/b["clean"] if b["clean"] else None
        return {"baseline":b,"challenger":c}
    primary=daily(.006); secondary=daily(.003)
    p=summarize(primary); s=summarize(secondary)
    b,c=p["baseline"],p["challenger"]
    report={"primary_120bps":p,"secondary_60bps":s,"orders_enabled":False,
            "status":"INCONCLUSIVE_SUPPORT","adoption":"HOLD",
            "external_verification_required":True}
    if b["signals"]<60 or c["signals"]<30 or c["signal_days"]<20 or any(x["unknown_fraction"]>.05 for x in (b,c)):
        return report
    def lower(block):
        rng=random.Random(20261129)
        vals=[]
        for _ in range(10000):
            counts=[0,0,0,0]
            remaining=250
            while remaining:
                start=rng.randrange(251-block)
                size=min(block,remaining)
                for x in primary[start:start+size]:
                    counts[0]+=x[0];counts[1]+=x[1]
                    counts[2]+=x[6];counts[3]+=x[7]
                remaining-=size
            if not counts[0] or not counts[2]:
                return None
            vals.append(counts[3]/counts[2]-counts[1]/counts[0])
        return sorted(vals)[499]
    bounds={str(k):lower(k) for k in (5,10,20)}
    report["one_sided_lower_bounds"]=bounds
    if bounds["10"] is None:
        report["status"]="INCONCLUSIVE_BOOTSTRAP"
        return report
    gates={"precision_gain":c["precision"]-b["precision"]>=.10,
        "risk_no_increase":c["risk"]<=b["risk"],
        "secondary_precision_no_decrease":s["challenger"]["precision"]>=s["baseline"]["precision"],
        "positive_net_both_unknown_scenarios":c["mean_net_full_loss"]>0 and c["mean_net_recovery"]>0,
        "primary_lower_bound_positive":bounds["10"]>0}
    report["gates"]=gates
    report["status"]="SIGNAL_GATES_PASS_REVIEW_REQUIRED" if all(gates.values()) else "SIGNAL_GATES_FAIL"
    return report

def self_test():
    from datetime import timedelta
    days=[(date(2027,1,1)+timedelta(days=i)).isoformat() for i in range(250)]
    rows=[dict(day=d,receipt_verified=True,matured=True,baseline=[],challenger=[]) for d in days]
    assert evaluate(days,rows)["status"]=="INCONCLUSIVE_SUPPORT"
    assert evaluate(days,rows[:-1])["status"]=="INCONCLUSIVE_MISSING_SESSIONS"
    rows[0]["receipt_verified"]=False
    assert evaluate(days,rows)["status"]=="INCONCLUSIVE_UNVERIFIED_OR_IMMATURE"
    rows[0]["receipt_verified"]=True
    for r in rows:
        r["baseline"]=[dict(code="A",gross_pct=6,mae_pct=-1),dict(code="B",gross_pct=-7,mae_pct=-8)]
        r["challenger"]=["A"]
    report=evaluate(days,rows)
    assert report["status"]=="SIGNAL_GATES_PASS_REVIEW_REQUIRED"
    assert report["primary_120bps"]["challenger"]["precision"]==1
    assert report["primary_120bps"]["baseline"]["precision"]==.5
    assert report["one_sided_lower_bounds"]["10"]==.5
    assert report["adoption"]=="HOLD" and not report["orders_enabled"]
    rows[0]["challenger"]=["Z"]
    try:
        evaluate(days,rows)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted nonbaseline challenger")
    print("Prospective evaluator synthetic self-test passed.")

if __name__=="__main__":
    self_test()
