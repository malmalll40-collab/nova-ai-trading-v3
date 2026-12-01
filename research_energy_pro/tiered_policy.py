"""Post-review hypotheses, strictly research-only; no new independent holdout.

ENERGY is the broad candidate pool; PRO is its nested strict subset.
Compare disjoint cohorts and a fixed 1/0.5 slot weighting, and replay a
conservative ENERGY/PRO policy using mature prior outcomes only.
"""
from research_energy_pro.adaptive import H,FEE,score,regime_key,MIN_GAIN_PP
from research_energy_pro.comparison import checked_rows,metrics

def tiers(daily):
    strict=[];other=[];weighted_known=0.;weighted_unknown=0.;weighted_adverse=0.
    for d,lanes in daily:
        e={x["code"]:x for x in lanes["energy"]}
        p={x["code"]:x for x in lanes["pro"]}
        if len(e)!=len(lanes["energy"]) or len(p)!=len(lanes["pro"]) or len(e)>2 or not p.keys()<=e.keys() or any(x!=e[c] for c,x in p.items()):
            raise ValueError("invalid nested tier")
        strict.extend(p.values())
        other.extend(x for c,x in e.items() if c not in p)
        for c,x in e.items():
            w=1. if c in p else .5
            if x["state"]=="PENDING":raise ValueError("unmatured tier")
            if x["state"]=="UNKNOWN":
                weighted_unknown+=w;weighted_adverse+=w
            elif x["state"]=="KNOWN":
                weighted_known+=w*x["net_pct"]
                weighted_adverse+=w*x["adverse"]
            else:raise ValueError("state")
    slots=2*len(daily)
    return dict(pro=metrics(strict),energy_only=metrics(other),
        tier_weight_rule="PRO 1 slot; ENERGY-only 0.5 slot; unused slots cash; no replacement",
        weighted_slot_mean_unknown_zero_pct=weighted_known/slots if slots else None,
        weighted_slot_mean_unknown_minus100_pct=(weighted_known-100*weighted_unknown)/slots if slots else None,
        weighted_slot_adverse_pct=100*weighted_adverse/slots if slots else None,
        portfolio_return=False)

def choose(history):
    """Use only past fully mature observations; fixed ENERGY versus PRO gate."""
    s={k:score([(d,x[k]) for d,x in history]) for k in ("energy","pro")}
    e,p=s["energy"],s["pro"]
    if not e["sufficient"]:return "cash","ENERGY_SUPPORT_INSUFFICIENT"
    if e["slot_mean_unknown_minus100_pct"]<=0:
        return "cash","ENERGY_STRESS_NOT_POSITIVE"
    if (p["sufficient"] and p["slot_mean_unknown_minus100_pct"]>0
        and p["precision_pct"]-e["precision_pct"]>=10
        and p["slot_mean_unknown_minus100_pct"]-e["slot_mean_unknown_minus100_pct"]>=MIN_GAIN_PP
        and p["adverse_pct"]<=e["adverse_pct"]
        and p["slot_adverse_pct"]<=e["slot_adverse_pct"]):
        return "pro","PRO_PAST_GATE_MET"
    return "energy","ENERGY_PAST_GATE_MET"

def policy(by_lane,calendar,contexts):
    if not calendar or calendar!=sorted(set(calendar)) or set(by_lane)!=set(calendar):
        raise ValueError("complete historical calendar required")
    trace={};reasons={};scope={}
    keys={d:regime_key(contexts.get(d)) for d in calendar}
    for i,d in enumerate(calendar):
        lanes=by_lane[d]
        for k in ("energy","pro"):
            checked_rows({"strategies":lanes},k,H,FEE,i+H<len(calendar))
        # Strict prior fifth-close embargo, no today's outcome in decision.
        prior=calendar[:max(0,i-H)]
        same=[x for x in prior if keys[d] is not None and keys[x]==keys[d]]
        if keys[d] is None:
            lane,reason,used="cash","UNKNOWN_CONTEXT","none"
        else:
            local=[(x,by_lane[x]) for x in same]
            # Pool only when the local ENERGY sample is too small; do not search
            # multiple regimes or override a sufficiently supported negative result.
            if score([(x,r["energy"]) for x,r in local])["sufficient"]:
                hist=local;used="exact"
            else:
                hist=[(x,by_lane[x]) for x in prior];used="pooled"
            lane,reason=choose(hist)
        trace[d]=lane;reasons[reason]=reasons.get(reason,0)+1
        scope[used]=scope.get(used,0)+1
    return trace,reasons,scope

def analyze(by_lane,calendar,contexts):
    trace,reasons,scope=policy(by_lane,calendar,contexts)
    split=int(len(calendar)*.7)
    phases={}
    for name,ds in (("all_mature",calendar[:-H]),("earlier_70pct_purged",calendar[:max(0,split-H)]),("later_30pct_reviewed",calendar[split:-H])):
        phases[name]=dict(tiers=tiers([(d,by_lane[d]) for d in ds]),
            energy_pro_adaptive=score([(d,by_lane[d][trace[d]] if trace[d]!="cash" else []) for d in ds]),
            policy_days={k:sum(trace[d]==k for d in ds) for k in ("cash","energy","pro")})
    return dict(status="POST_REVIEW_HYPOTHESES_ONLY",phases=phases,reasons=reasons,scope=scope,
        retrospective_only=True,independent_holdout=False,prospective_receipt=False,
        strategy_adoption="HOLD",orders_enabled=False,portfolio_return=False)

def self_test():
    from datetime import date,timedelta
    cal=[(date(2026,1,1)+timedelta(days=i)).strftime("%Y%m%d") for i in range(28)]
    ctx={d:dict(KOSPI=("UP","NORMAL"),KOSDAQ=("UP","NORMAL")) for d in cal}
    def row(c,state,net):
        x=dict(code=c,state=state,horizon=H,fee_bps_per_side=FEE)
        if state=="KNOWN":x.update(net_pct=net,mae_pct=-1.,mfe_pct=6.,clean=net>=3,adverse=False)
        return x
    data={}
    for i,d in enumerate(cal):
        state="KNOWN" if i+H<len(cal) else "PENDING"
        p=row("000001",state,4.);e=row("000002",state,1.)
        data[d]=dict(energy=[p,e],pro=[p])
    r=analyze(data,cal,ctx)
    t=r["phases"]["all_mature"]["tiers"]
    assert t["pro"]["mature"]==23 and t["energy_only"]["mature"]==23
    assert t["weighted_slot_mean_unknown_zero_pct"]==2.25
    trace,_,_=policy(data,cal,ctx)
    assert trace[cal[19]]=="cash" and trace[cal[20]]=="energy"
    # Mutating outcomes on the current session or afterward cannot change that choice.
    alt={d:{k:[dict(x,net_pct=-99.,clean=False,adverse=True) if i>=20 and x["state"]=="KNOWN" else x for x in v] for k,v in data[d].items()} for i,d in enumerate(cal)}
    assert policy(alt,cal,ctx)[0][cal[20]]==trace[cal[20]]
    assert policy(data,cal,{})[0][cal[20]]=="cash"
    assert r["strategy_adoption"]=="HOLD" and not r["independent_holdout"]
    try:tiers([(cal[0],dict(energy=[],pro=data[cal[0]]["pro"]))])
    except ValueError:pass
    else:raise AssertionError("non-nested tier accepted")
    print("TIERED_POLICY_SYNTHETIC_OK; post-review hypotheses only")

if __name__=="__main__":self_test()
