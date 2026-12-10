"""Frozen risk variant future-cohort review; no automatic production switch.

This is a pure research contract. A hash does not prove persistence, trusted
timestamps, or source identity. The caller must use the verified archive
restore and independent immutable freeze storage before any prospective use.
"""
from datetime import date,datetime
from math import isfinite,sqrt
from statistics import mean,stdev
from krx_publication import local,latest_published
from nova_paper_cloud_ledger import require,integer
import nova_paper_risk_variant_research as risk
import nova_evolution_forward_contract as f

POLICY=dict(version="PAPER_RISK_VARIANT_FUTURE_V1",parent_sha=risk.POLICY_SHA,
    gate_rounds=30,minimum_fills=60,lower_difference_pp=.10,
    max_mdd_deterioration_pp=1.,monitor_rounds=5,
    loss_difference_pp=-.5,severe_drawdown_pct=-5.,
    frozen_storage_required=True,auto_apply=False,orders_enabled=False)
POLICY_SHA=f.digest(POLICY)

def base(state,**extra):
    return dict(state=state,policy_sha256=POLICY_SHA,virtual_only=True,
        orders_enabled=False,provider_calls=0,db_write=False,signal_authorized=False,
        auto_apply=False,adoption="HOLD",production_mutation=False,
        durable_freeze_verified=False,independent_performance_verified=False,**extra)

def validate(report,now,sessions):
    require(isinstance(report,dict) and report.get("policy_sha256")==risk.POLICY_SHA
        and report.get("virtual_only") is True and all(report.get(k) is False for k in
        ("orders_enabled","db_write","signal_authorized","auto_apply","production_mutation",
         "independent_performance_verified","actual_fill_verified")),"REPORT_SCOPE")
    require(report.get("state") in ("VARIANT_COLLECTING","VARIANT_DISCOVERY_REVIEW_ONLY"),"REPORT_STATE")
    now=local(now);ds=f.days_checked(sessions)
    require(ds[-1]<=now.date(),"CALENDAR_SCOPE")
    pub=latest_published(now,ds);start=ds.index(f.ANCHOR)
    due=[ds[i] for i in range(start,len(ds),f.POLICY["step_sessions"])
        if i+f.H-1<len(ds) and pub is not None and ds[i+f.H-1]<=pub]
    rounds=report["rounds"]
    require(isinstance(rounds,list) and len(rounds)<=60 and
        report["settled_rounds"]==len(rounds),"ROUND_CAP")
    # Missing mature rounds must not silently disappear from a comparison.
    require([date.fromisoformat(q["entry_day"]) for q in rounds]==due,"MATURE_COVERAGE")
    for q in rounds:
        require(set(q["variants"])==set(risk.VARIANTS),"VARIANT_SCOPE")
        for name,v in [("baseline",q["baseline"]),*q["variants"].items()]:
            ret=v["round_return_pct"] if name=="baseline" else v["return_pct"]
            require(integer(v["filled"],0,5) and integer(v["unfilled"],0,5)
                and v["filled"]+v["unfilled"]<=5 and integer(v["pnl_krw"],-risk.audit.CAPITAL,10**12)
                and integer(v["fees_krw"],0,10**12) and type(ret) in (int,float)
                and isfinite(ret) and abs(ret-100*v["pnl_krw"]/risk.audit.CAPITAL)<1e-9
                and type(v["daily_mark_mdd_pct"]) in (int,float)
                and -100<=v["daily_mark_mdd_pct"]<=0,"ROUND_ACCOUNTING")
            if not v["filled"]:require(v["pnl_krw"]==v["fees_krw"]==0,"NO_FILL")
            if name!="baseline":
                require(integer(v["excluded"],0,5) and v["filled"]+v["unfilled"]+v["excluded"]==
                    q["baseline"]["filled"]+q["baseline"]["unfilled"],"CANDIDATE_COVERAGE")
    return rounds

def stats(rounds,name):
    a=[q["baseline"] for q in rounds];b=[q["variants"][name] for q in rounds]
    delta=[y["return_pct"]-x["round_return_pct"] for x,y in zip(a,b)]
    n=len(rounds);av=mean(delta)
    return dict(rounds=n,baseline_fills=sum(x["filled"] for x in a),
        variant_fills=sum(y["filled"] for y in b),mean_difference_pp=av,
        descriptive_lower_pp=av-1.96*stdev(delta)/sqrt(n) if n>=2 else None,
        variant_mean_return_pct=mean(y["return_pct"] for y in b),
        baseline_worst_mdd_pct=min(x["daily_mark_mdd_pct"] for x in a),
        variant_worst_mdd_pct=min(y["daily_mark_mdd_pct"] for y in b),
        inference_authorized=False)

def freeze(discovery,name,now,sessions):
    require(name in risk.VARIANTS,"VARIANT")
    now=local(now);rounds=validate(discovery,now,sessions)
    require(len(rounds)>=12 and discovery["state"]=="VARIANT_DISCOVERY_REVIEW_ONLY","DISCOVERY_SIZE")
    m=stats(rounds,name)
    require(min(m["baseline_fills"],m["variant_fills"])>=30 and
        m["mean_difference_pp"]>=.10 and m["variant_mean_return_pct"]>0 and
        m["variant_worst_mdd_pct"]>=m["baseline_worst_mdd_pct"]-1,"DISCOVERY_GATE")
    payload=dict(policy_sha256=POLICY_SHA,variant=name,frozen_at=now.isoformat(),
        discovery_rounds=len(rounds),discovery_through=rounds[-1]["entry_day"],
        discovery_sha256=f.digest(rounds),orders_enabled=False,auto_apply=False,adoption="HOLD")
    return dict(payload,freeze_sha256=f.digest(payload))

def review(frozen,discovery,latest,sessions,now):
    now=local(now);frozen_at=local(datetime.fromisoformat(frozen["frozen_at"]))
    require(frozen_at<=now,"FREEZE_CLOCK")
    ds=f.days_checked(sessions)
    historical=[d for d in ds if d<=frozen_at.date()]
    require(frozen==freeze(discovery,frozen["variant"],frozen_at,historical),"FREEZE_MISMATCH")
    rounds=validate(latest,now,ds)
    n=frozen["discovery_rounds"]
    require(f.digest(rounds[:n])==frozen["discovery_sha256"],"DISCOVERY_REVISION")
    later=[q for q in rounds[n:] if date.fromisoformat(q["entry_day"])>frozen_at.date()]
    fields=dict(variant=frozen["variant"],freeze_sha256=frozen["freeze_sha256"],
        future_rounds=len(later),fallback_research_arm=risk.BASE)
    if len(later)<POLICY["gate_rounds"]:
        return base("VARIANT_FUTURE_COLLECTING",fallback_required=False,**fields)
    gate=later[:POLICY["gate_rounds"]];m=stats(gate,frozen["variant"])
    fields["gate_metrics"]=m
    if not (min(m["baseline_fills"],m["variant_fills"])>=POLICY["minimum_fills"]
        and m["descriptive_lower_pp"]>=POLICY["lower_difference_pp"]
        and m["variant_mean_return_pct"]>0
        and m["variant_worst_mdd_pct"]>=m["baseline_worst_mdd_pct"]-POLICY["max_mdd_deterioration_pp"]):
        return base("VARIANT_FUTURE_GATE_FAILED",fallback_required=True,**fields)
    post=later[POLICY["gate_rounds"]:];breaches=[];name=frozen["variant"]
    for i,q in enumerate(post):
        if q["variants"][name]["daily_mark_mdd_pct"]<=POLICY["severe_drawdown_pct"]:
            breaches.append(dict(day=q["entry_day"],reason="SEVERE_DRAWDOWN"))
        if i+1>=POLICY["monitor_rounds"]:
            w=post[i+1-POLICY["monitor_rounds"]:i+1]
            if sum(x["variants"][name]["return_pct"]-x["baseline"]["round_return_pct"] for x in w)<=POLICY["loss_difference_pp"]:
                breaches.append(dict(day=q["entry_day"],reason="RELATIVE_LOSS"))
    fields.update(monitoring_rounds=len(post),breaches=breaches)
    if breaches:return base("VARIANT_ROLLBACK_REVIEW",fallback_required=True,**fields)
    return base("VARIANT_FUTURE_REVIEW_READY" if len(post)>=5 else "VARIANT_MONITORING",
        fallback_required=False,**fields)

def safe_review(frozen,discovery,latest,sessions,now):
    try:return review(frozen,discovery,latest,sessions,now)
    except (ValueError,TypeError,KeyError,OverflowError,AttributeError,IndexError):
        return base("VARIANT_FUTURE_BLOCKED",fallback_required=True)
