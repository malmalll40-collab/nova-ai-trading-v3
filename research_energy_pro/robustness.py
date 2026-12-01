"""Fixed post-review sensitivity report, no tuning, no promotion.
Same reviewed archive; compare matched mature sessions at each horizon.
"""
from research_energy_pro.manual_outcome import outcome,HORIZONS,FEES
from research_energy_pro.comparison import metrics,paired_lower
from research_energy_pro.adaptive import score,regime_key,MIN_GAIN_PP,H,FEE
from research_energy_pro.tiered_policy import choose

def delta(a,b,key):
    return None if a[key] is None or b[key] is None else a[key]-b[key]

def gate_diagnostics(by_lane,days,contexts):
    keys={d:regime_key(contexts.get(d)) for d in days}
    counts={};reasons={};scope={}
    for i,d in enumerate(days[:-H]):
        if keys[d] is None:
            reasons["UNKNOWN_CONTEXT"]=reasons.get("UNKNOWN_CONTEXT",0)+1
            continue
        prior=days[:max(0,i-H)]
        local=[(x,by_lane[x]) for x in prior if keys[x]==keys[d]]
        if score([(x,r["energy"]) for x,r in local])["sufficient"]:
            history=local;used="exact"
        else:
            history=[(x,by_lane[x]) for x in prior];used="pooled"
        scope[used]=scope.get(used,0)+1
        lane,reason=choose(history)
        reasons[reason]=reasons.get(reason,0)+1
        e,p=[score([(x,r[k]) for x,r in history]) for k in ("energy","pro")]
        tests={"energy_support":e["sufficient"],"pro_support":p["sufficient"],
               "energy_positive_stress":e["slot_mean_unknown_minus100_pct"] is not None and e["slot_mean_unknown_minus100_pct"]>0,
               "pro_positive_stress":p["slot_mean_unknown_minus100_pct"] is not None and p["slot_mean_unknown_minus100_pct"]>0,
               "precision_gain_10pp":delta(p,e,"precision_pct") is not None and delta(p,e,"precision_pct")>=10,
               "slot_gain_point10pp":delta(p,e,"slot_mean_unknown_minus100_pct") is not None and delta(p,e,"slot_mean_unknown_minus100_pct")>=MIN_GAIN_PP,
               "signal_risk_no_increase":delta(p,e,"adverse_pct") is not None and delta(p,e,"adverse_pct")<=0,
               "slot_risk_no_increase":delta(p,e,"slot_adverse_pct") is not None and delta(p,e,"slot_adverse_pct")<=0}
        if (lane=="pro")!=all(tests.values()):raise ValueError("policy diagnostic mismatch")
        for k,v in tests.items():
            counts.setdefault(k,{"met":0,"not_met_or_unavailable":0})
            counts[k]["met" if v else "not_met_or_unavailable"]+=1
    return dict(gates=counts,reasons=reasons,history_scope=scope,mature_sessions=len(days[:-H]),
                note="Nonexclusive gate failures, strict prior fifth-close outcomes; no threshold changes.")

def report(selected,days,bars,contexts):
    if not days or days!=sorted(set(days)) or not set(days)<=set(selected):raise ValueError("calendar")
    phases={};by_lane={}
    for h in HORIZONS:
        for fee in FEES:
            daily={}
            for d in days:
                s=selected[d]
                e,p=s["energy"],s["pro"]
                if len(e)>2 or len(set(e))!=len(e) or len(set(p))!=len(p) or not set(p)<=set(e):
                    raise ValueError("nested signals")
                er={c:dict(code=c,horizon=h,fee_bps_per_side=fee,**outcome(d,c,days,bars,h,fee)) for c in e}
                daily[d]=dict(energy=list(er.values()),pro=[er[c] for c in p],energy_only=[er[c] for c in e if c not in p])
            if h==H and fee==FEE:by_lane=daily
            split=int(len(days)*.7)
            out={}
            for name,ds in (("all_mature",days[:-h]),("earlier_70pct_purged",days[:max(0,split-h)]),("later_30pct_reviewed",days[split:-h])):
                m={lane:metrics([r for d in ds for r in daily[d][lane]]) for lane in ("energy","pro","energy_only")}
                p,e=m["pro"],m["energy"]
                paired=[]
                for d in ds:
                    x,y=[metrics(daily[d][k]) for k in ("pro","energy")]
                    paired.append((x["clean"],x["mature"],y["clean"],y["mature"]))
                p_days=sum(bool(daily[d]["pro"]) for d in ds)
                qualified=p["mature"]>=30 and e["mature"]>=60 and p_days>=20 and p["unknown_pct"]<=5 and e["unknown_pct"]<=5
                out[name]=dict(sessions=len(ds),strategies=m,pro_signal_days=p_days,
                    pro_minus_energy_precision_pp=delta(p,e,"precision_pct"),
                    pro_minus_energy_adverse_pp=delta(p,e,"adverse_pct"),
                    pro_minus_energy_mean_pct=delta(p,e,"known_mean_net_pct"),
                    pro_minus_energy_only_precision_pp=delta(p,m["energy_only"],"precision_pct"),
                    exploratory_paired_lower95_gain_pp=paired_lower(paired) if qualified else None,
                    sample_floor_met=qualified)
            phases[f"{h}d_{fee}bps"]=out
    return dict(status="POST_REVIEW_FIXED_SENSITIVITY_ONLY",results=phases,pro_gate_diagnostics=gate_diagnostics(by_lane,days,contexts),
                retrospective_only=True,independent_holdout=False,prospective_receipt=False,strategy_adoption="HOLD",orders_enabled=False,
                note="No horizon or fee chosen as best. Reviewed historical data, no formal evidence; overlapping holding periods and multiple comparisons.")

def self_test():
    from datetime import date,timedelta
    days=[(date(2026,1,1)+timedelta(days=i)).strftime("%Y%m%d") for i in range(30)]
    selected={d:dict(energy=["000001","000002"],pro=["000001"]) for d in days}
    ctx={d:dict(KOSPI=("UP","NORMAL"),KOSDAQ=("UP","NORMAL")) for d in days}
    bars={(d,c):dict(open=100,high=110,low=99,close=105,delta=5 if i==0 else 0,shares=1000,volume=100) for i,d in enumerate(days) for c in ("000001","000002")}
    r=report(selected,days,bars,ctx)
    assert len(r["results"])==6 and not r["independent_holdout"] and not r["orders_enabled"]
    for h in HORIZONS:
        for fee in FEES:
            p=r["results"][f"{h}d_{fee}bps"]["all_mature"]
            assert p["sessions"]==30-h and p["strategies"]["energy"]["mature"]==2*(30-h)
            assert p["strategies"]["pro"]["mature"]==30-h and p["strategies"]["energy_only"]["mature"]==30-h
            assert not p["sample_floor_met"] and p["exploratory_paired_lower95_gain_pp"] is None
    assert r["pro_gate_diagnostics"]["mature_sessions"]==25
    assert sum(r["pro_gate_diagnostics"]["reasons"].values())==25
    assert r["results"]["5d_30bps"]["all_mature"]["strategies"]["pro"]["known_mean_net_pct"]>r["results"]["5d_60bps"]["all_mature"]["strategies"]["pro"]["known_mean_net_pct"]
    print("ROBUSTNESS_SYNTHETIC_OK; no archive or future results claimed")

if __name__=="__main__":self_test()
