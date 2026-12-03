"""Past-only reliability diagnostic on frozen ATR candidate universe.
No fitted weights, new provider requests, live rankings, or formal validation.
Nested strategy membership is disjoint to avoid counting a signal repeatedly.
"""
import argparse,json,os
from collections import Counter
from research_energy_pro.historical_replay import load,top_pools,selections,historical_rows,PARITY,CUTOFF
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.adaptive import score
from research_energy_pro.regime_policy_v2 import wilson
from research_energy_pro.signal_explanation import report as explanation_report, self_test as explanation_test

H=5
FEE=60
GROUPS=("atr_only","energy_only","pro")
MIN_SIGNALS=30
MIN_DAYS=20
SHRINK_PRIOR=30

def shrink(group,pooled,n):
    if not 0<=group<=1 or not 0<=pooled<=1 or n<MIN_SIGNALS:raise ValueError('shrink support')
    # Preserve identical estimates exactly and interpolate stably otherwise.
    return group+(pooled-group)*SHRINK_PRIOR/(n+SHRINK_PRIOR)

def evidence(rows):
    n=len(rows)
    unknown=sum(r["state"]=="UNKNOWN" for _,r in rows)
    if any(r["state"] not in ("KNOWN","UNKNOWN") for _,r in rows):raise ValueError("unmatured")
    clean=sum(r["state"]=="KNOWN" and r["clean"] for _,r in rows)
    risk=sum(r["state"]=="UNKNOWN" or r["adverse"] for _,r in rows)
    nd=len({d for d,_ in rows})
    supported=n>=MIN_SIGNALS and nd>=MIN_DAYS and unknown/n<=.05
    return dict(n=n,days=nd,unknown=unknown,supported=supported,
        probability=(clean+1)/(n+2) if supported else None,
        lower=wilson(clean,n) if supported else None,
        risk_upper=wilson(risk,n,True) if supported else None)

def trace(days,rows):
    if days!=sorted(set(days)) or set(days)!=set(rows):raise ValueError("calendar")
    prior={k:[] for k in GROUPS};pooled=[];out={}
    for i,d in enumerate(days):
        # Only exits strictly earlier than d. Same-day close is not used.
        j=i-H-1
        if j>=0:
            old=days[j]
            for group,r in rows[old]:
                prior[group].append((old,r));pooled.append((old,r))
        g={k:evidence(v) for k,v in prior.items()}
        p=evidence(pooled)
        out[d]=[]
        seen=set()
        for k,r in rows[d]:
            if k not in GROUPS or r["code"] in seen or len(seen)>=2:raise ValueError("membership/cap")
            seen.add(r["code"])
            e=g[k]
            grade="UNRATED"
            if e["supported"]:
                grade="HIGH" if e["lower"]>=.30 and e["risk_upper"]<=.50 else "MODERATE" if e["probability"]>=.30 else "LOW"
            out[d].append(dict(code=r["code"],group=k,grade=grade,group_probability=e["probability"],
                pooled_probability=p["probability"],prior_signals=e["n"],prior_days=e["days"]))
    return out

def evaluate(days,rows,tr,period):
    pred=[];daily={k:[] for k in ("atr","pro","high","high_pro","rated","pro_rejected")}
    buckets=Counter(); observed={}
    for d in period:
        by={r["code"]:r for _,r in rows[d]}
        if any(r["state"]=="PENDING" for r in by.values()):raise ValueError("pending")
        picks={k:[] for k in daily}
        for t in tr[d]:
            r=by[t["code"]];k=t["group"];g=t["grade"]
            buckets[g]+=1
            observed.setdefault(g,[]).append((d,r))
            picks["atr"].append(r)
            if k=="pro":
                picks["pro"].append(r)
                if g!="HIGH":picks["pro_rejected"].append(r)
            if g!="UNRATED":picks["rated"].append(r)
            if g=="HIGH":
                picks["high"].append(r)
                if k=="pro":picks["high_pro"].append(r)
            if t["group_probability"] is not None and t["pooled_probability"] is not None:
                y=int(r["state"]=="KNOWN" and r["clean"])
                a,b=t["group_probability"],t["pooled_probability"]
                pred.append((a,b,y,r["state"],shrink(a,b,t["prior_signals"])))
        for k,v in picks.items():daily[k].append((d,v))
    def calibration(ps):
        n=len(ps)
        if not n:return dict(n=0,group_brier=None,pooled_brier=None,observed_clean_pct=None,group_mean_pct=None,shrink_brier=None,shrink_mean_pct=None)
        return dict(n=n,group_brier=sum((a-y)**2 for a,b,y,s,c in ps)/n,
            pooled_brier=sum((b-y)**2 for a,b,y,s,c in ps)/n,
            shrink_brier=sum((c-y)**2 for a,b,y,s,c in ps)/n,
            shrink_mean_pct=100*sum(c for a,b,y,s,c in ps)/n,
            observed_clean_pct=100*sum(y for a,b,y,s,c in ps)/n,group_mean_pct=100*sum(a for a,b,y,s,c in ps)/n)
    m={k:score(v) for k,v in daily.items()}
    p,kept,lost=m["pro"],m["high_pro"],m["pro_rejected"]
    for k in ("selected","clean","adverse_conservative","unknown"):
        if p[k]!=kept[k]+lost[k]:raise ValueError("PRO filter accounting")
    audit=dict(retained=kept["selected"],rejected=lost["selected"],
        clean_lost=lost["clean"],adverse_avoided=lost["adverse_conservative"],
        clean_retained_pct=100*kept["clean"]/p["clean"] if p["clean"] else None,
        opportunity_delta_stress_pct=kept["slot_mean_unknown_minus100_pct"]-p["slot_mean_unknown_minus100_pct"] if period else None)
    return dict(sessions=len(period),grades=dict(buckets),pro_filter_audit=audit,
        matched_conservative_calibration=calibration(pred),
        matched_known_only_calibration=calibration([x for x in pred if x[3]=="KNOWN"]),
        strategies=m,
        grade_diagnostics={g:score([(d,[r for dd,r in rs if dd==d]) for d in period]) for g,rs in observed.items()})

def run(dsn):
    raw,ix,days=load(dsn)
    top,eligible=top_pools(raw,ix,days)
    s=selections(top,days)
    parity=dict(raw_rows=len(raw),sessions=len(days),eligible=eligible,top300=len(top))
    for k in ("atr","energy","pro","exploratory_pair","missing_pro_features"):parity[k]=sum(len(x[k]) for x in s.values())
    if parity!=PARITY:raise ValueError("baseline parity")
    bars=historical_rows(raw,s,days)
    ds=days[144:]
    rows={}
    for d in ds:
        a,e,p=map(lambda k:set(s[d][k]),("atr","energy","pro"))
        if not p<=e<=a or len(a)>2:raise ValueError("nested membership")
        rows[d]=[("pro" if c in p else "energy_only" if c in e else "atr_only",
            dict(code=c,horizon=H,fee_bps_per_side=FEE,**outcome(d,c,days,bars,H,FEE))) for c in s[d]["atr"]]
    tr=trace(ds,rows)
    early=[d for i,d in enumerate(ds[:-H]) if ds[i+H]<"20260101"]
    late=[d for d in ds[:-H] if d>="20260101"]
    return dict(status="SIGNAL_RELIABILITY_RESEARCH_ONLY",cutoff=CUTOFF,parity=parity,
        periods={k:evaluate(ds,rows,tr,v) for k,v in (("all",ds[:-H]),("early_purged",early),("2026_reviewed",late))},
        explanation=explanation_report(ds,top,s,rows),
        thresholds=dict(min_signals=MIN_SIGNALS,min_days=MIN_DAYS,high_lower=.30,high_risk_upper=.50,moderate_mean=.30,shrink_prior=SHRINK_PRIOR),
        horizon=H,fee_bps_per_side=FEE,independent_holdout=False,prospective_receipt=False,orders_enabled=False,live_adoption=False,
        note="Exploratory past-only disjoint-group Laplace estimate of conservative clean event, not a calibrated stock-specific probability. Wilson descriptive; overlapping outcomes not independent. Unknown counted as nonclean and adverse. Brier compared only on common rated observations. Two-slot opportunity average not portfolio return.")

def self_test():
    explanation_test()
    from datetime import date,timedelta
    ds=[(date(2026,1,1)+timedelta(days=i)).strftime("%Y%m%d") for i in range(50)]
    rows={}
    for i,d in enumerate(ds):
        r=dict(code="000001",state="KNOWN",clean=True,adverse=False,net_pct=4.,mae_pct=-1.,mfe_pct=5.) if i+H<len(ds) else dict(code="000001",state="PENDING")
        rows[d]=[("pro",r)]
    t=trace(ds,rows)
    assert t[ds[34]][0]["grade"]=="UNRATED"
    assert t[ds[35]][0]["grade"]=="HIGH" and t[ds[35]][0]["prior_signals"]==30
    changed={d:[(k,dict(r,clean=False,adverse=True,net_pct=-9.)) if i>=35 and r["state"]=="KNOWN" else (k,r) for k,r in rows[d]] for i,d in enumerate(ds)}
    assert trace(ds,changed)[ds[35]]==t[ds[35]]
    r=evaluate(ds,rows,t,ds[:-H])
    assert r["matched_conservative_calibration"]["n"]==10
    assert r["strategies"]["high"]["selected"]==10
    assert r["pro_filter_audit"]["clean_lost"]==35
    assert r["pro_filter_audit"]["adverse_avoided"]==0
    assert abs(shrink(.8,.2,30)-.5)<1e-12
    assert abs(r["matched_conservative_calibration"]["shrink_brier"]-r["matched_conservative_calibration"]["group_brier"])<1e-12
    assert shrink(.97,.97,30)==.97
    assert .2<shrink(.2,.8,90)<.8
    assert evaluate(ds,rows,t,[])["matched_conservative_calibration"]["shrink_brier"] is None
    assert not evidence([(d,dict(state="UNKNOWN")) for d in ds[:30]])["supported"]
    print("RELIABILITY_DISJOINT_EMBARGO_BRIER_SUPPORT_OK")

if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--self-test",action="store_true");v=a.parse_args()
    if v.self_test:self_test()
    else:print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
