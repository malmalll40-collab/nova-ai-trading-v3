"""Deterministic shadow adoption and rollback review, never a live switch.

Use the fixed first prospective cohort and later nonoverlapping monitoring
rounds. The reviewed KRX calendar must be supplied by the trusted caller.
No provider, database writes, actual orders, or production configuration.
"""
from datetime import date,datetime
from math import sqrt
from statistics import mean,stdev
from krx_publication import local,latest_published
from nova_paper_cloud_ledger import require
from nova_evolution_forward_contract import digest,ANCHOR,H,POLICY as EVOLUTION_POLICY
from nova_paper_challenger_validation import POLICY_SHA as VALIDATION_SHA
import nova_paper_challenger_validation as validation
import nova_paper_self_evolution_feedback as feedback

POLICY=dict(version="PAPER_SHADOW_ADOPTION_GUARD_V1",
    validation_sha256=VALIDATION_SHA,gate_rounds=30,minimum_fills_per_arm=60,
    minimum_lower_difference_pp=.10,max_mdd_deterioration_pp=1.,
    monitoring_rounds=5,monitoring_loss_difference_pp=-.5,
    severe_daily_mark_drawdown_pct=-5.,
    basis="FIXED_GATE_THEN_NONOVERLAPPING_MONITORING",
    auto_apply=False,orders_enabled=False)
POLICY_SHA=digest(POLICY)

def base(state,**extra):
    return dict(state=state,policy_sha256=POLICY_SHA,adoption="HOLD",
        fallback_research_arm=feedback.BASELINE,production_policy_unchanged=True,auto_apply=False,
        signal_authorized=False,orders_enabled=False,virtual_only=True,
        db_write=False,provider_calls=0,production_mutation=False,
        independent_performance_verified=False,shadow_execution_authorized=False,**extra)

def check_cadence(report,sessions,now):
    now=local(now);ds=list(sessions)
    require(ds==sorted(set(ds)) and all(type(d) is date for d in ds)
            and ANCHOR in ds and ds[-1]<=now.date(),"CALENDAR")
    published=latest_published(now,ds)
    first=ds.index(ANCHOR)
    expected=[ds[i] for i in range(first,len(ds),EVOLUTION_POLICY["step_sessions"])]
    due=[ds[i] for i in range(first,len(ds),EVOLUTION_POLICY["step_sessions"])
         if i+H-1<len(ds) and published is not None and ds[i+H-1]<=published]
    actual={date.fromisoformat(x["entry_day"]):x["state"] for x in report["rounds"]}
    require(set(actual)<=set(expected),"OFF_CADENCE")
    require({d for d,state in actual.items() if state=="SETTLED_RESEARCH_ONLY"}<=set(due),"IMMATURE_SETTLEMENT")
    missing=[d.isoformat() for d in due if actual.get(d)!="SETTLED_RESEARCH_ONLY"]
    return missing

def review(frozen,discovery,latest,sessions,now):
    checked=validation.review(frozen,discovery,latest,now)
    if checked["state"]=="DATA_QUALITY_HOLD":
        return base("SHADOW_DATA_QUALITY_HOLD",fallback_required=True)
    missing=check_cadence(latest,sessions,now)
    if missing:
        return base("SHADOW_MATURE_COVERAGE_HOLD",fallback_required=True,missing_mature_rounds=missing)
    cutoff=local(datetime.fromisoformat(frozen["frozen_at"])).date()
    later=[q for q in latest["rounds"] if date.fromisoformat(q["entry_day"])>cutoff
           and q["state"]=="SETTLED_RESEARCH_ONLY"]
    n=POLICY["gate_rounds"];arm=frozen["challenger"];a=frozen["baseline"]
    fields=dict(challenger=arm,freeze_sha256=frozen["freeze_sha256"],
        source_report_sha256=digest(latest),future_settled_rounds=len(later))
    if len(later)<n:
        return base("SHADOW_COLLECTING",fallback_required=False,**fields)
    gate=later[:n]
    pairs=[(q["arms"][a],q["arms"][arm]) for q in gate]
    diff=[y["round_return_pct"]-x["round_return_pct"] for x,y in pairs]
    av=mean(diff);lower=av-1.96*stdev(diff)/sqrt(n)
    af=sum(x["filled"] for x,y in pairs);bf=sum(y["filled"] for x,y in pairs)
    dd_a=min(x["daily_mark_mdd_pct"] for x,y in pairs)
    dd_b=min(y["daily_mark_mdd_pct"] for x,y in pairs)
    gate_metrics=dict(rounds=n,baseline_fills=af,challenger_fills=bf,
        mean_difference_pp=av,descriptive_lower_pp=lower,
        challenger_mean_return_pct=mean(y["round_return_pct"] for x,y in pairs),
        baseline_worst_daily_mark_mdd_pct=dd_a,challenger_worst_daily_mark_mdd_pct=dd_b,
        inference_authorized=False)
    fields.update(gate_metrics=gate_metrics,gate_last_entry_day=gate[-1]["entry_day"])
    passed=(min(af,bf)>=POLICY["minimum_fills_per_arm"]
        and lower>=POLICY["minimum_lower_difference_pp"]
        and gate_metrics["challenger_mean_return_pct"]>0
        and dd_b>=dd_a-POLICY["max_mdd_deterioration_pp"])
    if not passed:
        return base("SHADOW_GATE_FAILED",fallback_required=True,**fields)
    post=later[n:];window=POLICY["monitoring_rounds"]
    # Once a breach occurs, retain it even if later results recover. No
    # repeated automatic re-admission or retrospective parameter change.
    breaches=[]
    for i,q in enumerate(post):
        if q["arms"][arm]["daily_mark_mdd_pct"]<=POLICY["severe_daily_mark_drawdown_pct"]:
            breaches.append(dict(day=q["entry_day"],reason="SEVERE_DRAWDOWN"))
        if i+1>=window:
            w=post[i+1-window:i+1]
            delta=sum(r["arms"][arm]["round_return_pct"]-r["arms"][a]["round_return_pct"] for r in w)
            if delta<=POLICY["monitoring_loss_difference_pp"]:
                breaches.append(dict(day=q["entry_day"],reason="RELATIVE_PERFORMANCE_LOSS"))
    fields.update(monitoring_rounds=len(post),breaches=breaches)
    if breaches:
        return base("SHADOW_ROLLBACK_RECOMMENDED",fallback_required=True,**fields)
    return base("SHADOW_REVIEW_READY" if len(post)>=window else "SHADOW_MONITORING",
        fallback_required=False,**fields)

def safe_review(frozen,discovery,latest,sessions,now):
    try:return review(frozen,discovery,latest,sessions,now)
    except (ValueError,TypeError,KeyError,OverflowError,AttributeError):
        return base("SHADOW_BLOCKED",fallback_required=True)
