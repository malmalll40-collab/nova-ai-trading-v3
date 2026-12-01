"""Read-only exploratory comparison of unanchored drafts. Never promotes a strategy."""
import argparse
import json
import math
import os
import random
from research_energy_pro.manual_neon_outcome import run
from research_energy_pro.cloud_runner import EXPECTED

STRATEGIES=("atr","energy","pro","exploratory_pair")
HORIZONS=(5,10,20)
FEES=(60,30)

def metrics(rows):
    known=[r for r in rows if r["state"]=="KNOWN"]
    pending=sum(r["state"]=="PENDING" for r in rows)
    unknown=sum(r["state"]=="UNKNOWN" for r in rows)
    n=len(known)+unknown
    clean=sum(r["clean"] for r in known)
    risk=sum(r["adverse"] for r in known)+unknown
    return dict(selected=len(rows),known=len(known),pending=pending,unknown=unknown,
        mature=n,clean=clean,adverse_conservative=risk,
        precision_pct=100*clean/n if n else None,
        adverse_pct=100*risk/n if n else None,
        unknown_pct=100*unknown/n if n else None,
        known_mean_net_pct=sum(r["net_pct"] for r in known)/len(known) if known else None,
        known_mean_mae_pct=sum(r["mae_pct"] for r in known)/len(known) if known else None,
        worst_known_mae_pct=min((r["mae_pct"] for r in known),default=None),
        stress_mean_unknown_zero_pct=sum(r["net_pct"] for r in known)/n if n else None,
        stress_mean_unknown_minus100_pct=(sum(r["net_pct"] for r in known)-100*unknown)/n if n else None)

def checked_rows(result,strategy,h,fee,mature):
    rows=[r for r in result["strategies"][strategy] if r["horizon"]==h and r["fee_bps_per_side"]==fee]
    if len({r["code"] for r in rows})!=len(rows):
        raise ValueError("duplicate strategy outcome")
    for r in rows:
        s=r["state"]
        if s not in ("KNOWN","PENDING","UNKNOWN") or (s=="PENDING")==mature:
            raise ValueError("outcome maturity mismatch")
        if s=="KNOWN":
            if any(type(r[k]) not in (int,float) or not math.isfinite(r[k]) for k in ("net_pct","mae_pct","mfe_pct")):
                raise ValueError("invalid numeric result")
            if type(r["clean"]) is not bool or type(r["adverse"]) is not bool:
                raise ValueError("invalid outcome flags")
    return rows

def paired_lower(days,block=10,reps=2000):
    """Non-circular moving blocks, resampling paired session counts; exploratory only."""
    n=len(days)
    if n<block or reps<=0:
        return None
    rng=random.Random(20261129)
    gains=[]
    for _ in range(reps):
        sample=[]
        while len(sample)<n:
            i=rng.randrange(n-block+1)
            sample.extend(days[i:i+block])
        a,b,c,d=map(sum,zip(*sample[:n]))
        if b and d:
            gains.append(100*(a/b-c/d))
    if len(gains)<.95*reps:
        return None
    gains.sort()
    return gains[max(0,math.ceil(.05*len(gains))-1)]

def compare(report,calendar,as_of):
    if calendar!=sorted(set(calendar)) or not calendar or calendar[-1]!=as_of:
        raise ValueError("calendar")
    if report.get("status") not in ("NO_DRAFTS","EXPLORATORY_UNANCHORED_ONLY") or report.get("prospective_receipt") is not False or report.get("orders_enabled") is not False:
        raise ValueError("unexpected report")
    results=report.get("results",[])
    if report["draft_count"]!=len(results):
        raise ValueError("draft count")
    by_day={r["day"]:r for r in results}
    if len(by_day)!=len(results) or not set(by_day)<=set(calendar):
        raise ValueError("draft calendar mismatch")
    if any(r.get("prospective_receipt") is not False or r.get("orders_enabled") is not False for r in results):
        raise ValueError("unexpected outcome provenance")
    missing=[d for d in calendar if d not in by_day]
    out=dict(status="NO_DRAFTS" if not results else "EXPLORATORY_UNANCHORED_ONLY",
        as_of=as_of,expected_sessions=len(calendar),recorded_sessions=len(results),
        missing_draft_sessions=missing,calendar_verified=False,inventory_verified=False,
        prospective_receipt=False,orders_enabled=False,strategy_adoption="HOLD",strategies={},paired={})
    for h in HORIZONS:
        mature_days=set(calendar[:-h])
        for fee in FEES:
            key=f"{h}d_{fee}bps"
            all_rows={s:[] for s in STRATEGIES}
            pairs=[]
            pro_days=0
            for d in calendar:
                if d not in by_day:continue
                r=by_day[d]
                rows={s:checked_rows(r,s,h,fee,d in mature_days) for s in STRATEGIES}
                sets={s:{x["code"]:x for x in rows[s]} for s in STRATEGIES}
                for child,parent in (("energy","atr"),("pro","energy"),("exploratory_pair","energy")):
                    if not sets[child].keys()<=sets[parent].keys() or any(x!=sets[parent][code] for code,x in sets[child].items()):
                        raise ValueError("nested strategy mismatch")
                for s in STRATEGIES:all_rows[s].extend(rows[s])
                if d in mature_days:
                    p,e=metrics(rows["pro"]),metrics(rows["energy"])
                    pairs.append((p["clean"],p["mature"],e["clean"],e["mature"]))
                    pro_days+=bool(p["mature"])
            out["strategies"][key]={s:metrics(all_rows[s]) for s in STRATEGIES}
            p,e=out["strategies"][key]["pro"],out["strategies"][key]["energy"]
            gain=None if p["precision_pct"] is None or e["precision_pct"] is None else p["precision_pct"]-e["precision_pct"]
            enough=(not missing and p["mature"]>=30 and pro_days>=20 and e["mature"]>=60
                    and p["unknown_pct"] is not None and p["unknown_pct"]<=5
                    and e["unknown_pct"] is not None and e["unknown_pct"]<=5)
            out["paired"][key]=dict(precision_gain_pp=gain,pro_signal_days=pro_days,
                mature_calendar_sessions=len(mature_days),sample_floor_met=enough,
                exploratory_lower95_gain_pp=paired_lower(pairs) if enough else None)
    out["formal_validation_ready"]=False
    out["reason"]="Unanchored drafts, unverified calendar/inventory; no adoption or formal prospective proof"
    return out

def self_test():
    days=EXPECTED[1:8]
    def row(code,state="KNOWN",clean=True,adverse=False,net=4.):
        d=dict(code=code,horizon=5,fee_bps_per_side=60,state=state)
        if state=="KNOWN":d.update(clean=clean,adverse=adverse,net_pct=net,mae_pct=-1.,mfe_pct=6.)
        return d
    def day(d,rows,pro):
        return dict(day=d,prospective_receipt=False,orders_enabled=False,
            strategies=dict(atr=rows,energy=rows,pro=pro,exploratory_pair=[]))
    def report(rs):return dict(status="EXPLORATORY_UNANCHORED_ONLY",draft_count=len(rs),results=rs,prospective_receipt=False,orders_enabled=False)
    x=row("000001");y=row("000002","UNKNOWN")
    z=compare(report([day(days[0],[x,y],[x]),day(days[1],[],[]),day(days[2],[row("000003","PENDING")],[])]),days,days[-1])
    m=z["strategies"]["5d_60bps"];assert m["energy"]["precision_pct"]==50 and m["energy"]["adverse_pct"]==50
    assert m["energy"]["pending"]==1 and m["energy"]["stress_mean_unknown_minus100_pct"]==-48
    assert z["paired"]["5d_60bps"]["precision_gain_pp"]==50 and not z["paired"]["5d_60bps"]["sample_floor_met"]
    assert z["paired"]["5d_60bps"]["exploratory_lower95_gain_pp"] is None
    assert len(z["missing_draft_sessions"])==4 and z["strategy_adoption"]=="HOLD"
    empty=compare(dict(status="NO_DRAFTS",draft_count=0,prospective_receipt=False,orders_enabled=False),days,days[-1])
    assert empty["strategies"]["5d_60bps"]["pro"]["precision_pct"] is None
    assert empty["recorded_sessions"]==0 and not empty["formal_validation_ready"]
    assert paired_lower([(1,1,1,2)]*30)==50
    try:compare(report([day(days[0],[x],[y])]),days,days[-1])
    except ValueError:pass
    else:raise AssertionError("non-nested accepted")
    try:compare(report([day(days[-1],[x],[x])]),days,days[-1])
    except ValueError:pass
    else:raise AssertionError("premature result accepted")
    print("COMPARISON_SYNTHETIC_OK; no real results or activation")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--as-of")
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:self_test();return
    if a.as_of not in EXPECTED[1:]:p.error("explicit configured session YYYYMMDD")
    try:
        report=run(os.environ["NOVA_VOLUME_RESEARCH_DSN"],a.as_of)
        print(json.dumps(compare(report,EXPECTED[1:EXPECTED.index(a.as_of)+1],a.as_of),allow_nan=False))
    except Exception as e:
        print("COMPARISON_BLOCKED:",type(e).__name__)
        raise SystemExit(1) from None

if __name__=="__main__":main()
