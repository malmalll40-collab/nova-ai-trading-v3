"""Exploratory signal overlap and support diagnostics; never a confidence probability.

All lanes share inputs and/or nested rules. A larger membership count is not
independent confirmation. Exact disjoint memberships are measured without
changing selection, reconstructing missing records, or ranking live signals.
"""
from research_energy_pro.comparison import checked_rows, metrics, HORIZONS, FEES

LANES=("five_core_matched","atr","energy","pro","exploratory_pair")
PRIMARY=("five_core_matched","atr","energy","pro")
MIN_MATURE=30
MIN_DAYS=12

def support(rows):
    m=metrics([r for _,r in rows])
    days=len({d for d,r in rows if r["state"]!="PENDING"})
    adequate=m["mature"]>=MIN_MATURE and days>=MIN_DAYS and m["unknown_pct"] is not None and m["unknown_pct"]<=5
    return dict(**m,mature_signal_days=days,support_status="DESCRIPTIVE_ONLY" if adequate else "INSUFFICIENT",
        calibrated_probability=None,live_weight=None)

def overlap(report,days,base):
    if days!=sorted(set(days)) or report.get("prospective_receipt") is not False or report.get("orders_enabled") is not False:
        raise ValueError("invalid research report")
    results=report.get("results",[])
    seen={r["day"] for r in results}
    if len(seen)!=len(results) or not seen<=set(days) or report["draft_count"]!=len(results):
        raise ValueError("draft calendar")
    out=dict(status="EXPLORATORY_ONLY",expected_sessions=len(days),recorded_sessions=len(seen),
        missing_sessions=[d for d in days if d not in seen],strategy_adoption="HOLD",orders_enabled=False,
        independent_confirmation=False,calibrated_probability=None,
        note="Exact membership cohorts are disjoint. ENERGY, PRO and ATR are nested, not independent votes. Missing draft days are not no-signal days.",
        horizons={})
    for h in HORIZONS:
        mature=set(days[:-h])
        for fee in FEES:
            groups={}
            core_groups={k:[] for k in ("core_and_pro","core_without_pro","pro_without_core","neither_core_nor_pro")}
            pair_counts={f"{a}|{b}":dict(intersection=0,union=0) for i,a in enumerate(PRIMARY) for b in PRIMARY[i+1:]}
            no_signal=[]
            total=0
            for r in results:
                d=r["day"]
                members={}
                values={}
                for lane in LANES:
                    q={"strategies":{lane:base[d]}} if lane=="five_core_matched" else r
                    rows=checked_rows(q,lane,h,fee,d in mature)
                    members[lane]={x["code"] for x in rows}
                    for x in rows:
                        code=x["code"]
                        if code in values and values[code]!=x:
                            raise ValueError("same signal outcome differs between lanes")
                        values[code]=x
                if not members["pro"]<=members["energy"]<=members["atr"] or not members["exploratory_pair"]<=members["energy"]:
                    raise ValueError("nested signal membership")
                if not values:no_signal.append(d)
                for i,a in enumerate(PRIMARY):
                    for b in PRIMARY[i+1:]:
                        counts=pair_counts[f"{a}|{b}"]
                        counts["intersection"]+=len(members[a]&members[b])
                        counts["union"]+=len(members[a]|members[b])
                for code,row in values.items():
                    signature="|".join(lane for lane in LANES if code in members[lane])
                    groups.setdefault(signature,[]).append((d,row))
                    in_core=code in members["five_core_matched"]
                    in_pro=code in members["pro"]
                    k="core_and_pro" if in_core and in_pro else "core_without_pro" if in_core else "pro_without_core" if in_pro else "neither_core_nor_pro"
                    core_groups[k].append((d,row))
                    total+=1
            if sum(len(v) for v in groups.values())!=total or sum(len(v) for v in core_groups.values())!=total:
                raise ValueError("cohort partition")
            for counts in pair_counts.values():
                counts["jaccard_pct"]=100*counts["intersection"]/counts["union"] if counts["union"] else None
            out["horizons"][f"{h}d_{fee}bps"]=dict(unique_signal_opportunities=total,
                recorded_no_signal_sessions=sorted(no_signal),exact_memberships={k:support(v) for k,v in sorted(groups.items())},
                core_pro_cohorts={k:support(v) for k,v in core_groups.items()},pair_overlap=pair_counts)
    return out

def self_test():
    days=["20261201","20261202","20261203","20261204","20261207","20261208","20261209"]
    def row(code,state="KNOWN",net=4.):
        r=dict(code=code,state=state,horizon=5,fee_bps_per_side=60)
        if state=="KNOWN":
            r.update(net_pct=net,mae_pct=-1.,mfe_pct=5.,clean=net>=3,adverse=False)
        return r
    x,y,z,w=row("000001"),row("000002","UNKNOWN"),row("000003",net=1.),row("000004")
    def rec(d,atr=(),energy=(),pro=(),pair=()):
        return dict(day=d,strategies=dict(atr=list(atr),energy=list(energy),pro=list(pro),exploratory_pair=list(pair)))
    def report(rs):
        return dict(draft_count=len(rs),results=rs,prospective_receipt=False,orders_enabled=False)
    rs=[rec(days[0],[x,y,z],[x,y],[x],[x]),rec(days[1]),rec(days[2],[row("000005","PENDING")])]
    base={days[0]:[x,w],days[1]:[],days[2]:[]}
    a=overlap(report(rs),days,base)
    b=a["horizons"]["5d_60bps"]
    assert b["unique_signal_opportunities"]==5
    assert b["recorded_no_signal_sessions"]==[days[1]]
    assert b["core_pro_cohorts"]["core_and_pro"]["mature"]==1
    assert b["core_pro_cohorts"]["neither_core_nor_pro"]["unknown"]==1
    assert b["core_pro_cohorts"]["neither_core_nor_pro"]["pending"]==1
    assert b["pair_overlap"]["five_core_matched|pro"]["jaccard_pct"]==50
    assert b["core_pro_cohorts"]["core_and_pro"]["support_status"]=="INSUFFICIENT"
    assert b["core_pro_cohorts"]["core_and_pro"]["calibrated_probability"] is None
    assert len(a["missing_sessions"])==4
    assert not a["independent_confirmation"]
    e=overlap(report([]),days,{})["horizons"]["5d_60bps"]
    assert e["exact_memberships"]=={} and e["pair_overlap"]["atr|pro"]["jaccard_pct"] is None
    try:overlap(report([rec(days[0],[x],[x],[x])]),days,{days[0]:[dict(x,net_pct=7.)]})
    except ValueError:pass
    else:raise AssertionError("conflicting outcome accepted")
    print("OVERLAP_SYNTHETIC_OK; no calibration or adoption")

if __name__=="__main__":self_test()
