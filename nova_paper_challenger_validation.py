"""Freeze an existing challenger hypothesis and compare only later rounds.
Pure contract, not a durable registry or independent timestamp attestation.
Never authorizes strategy deployment, execution, or actual orders.
"""
from datetime import datetime,date
from math import sqrt
from statistics import mean,stdev
from krx_publication import local
from nova_paper_cloud_ledger import require
from nova_evolution_forward_contract import digest
import nova_paper_self_evolution_feedback as fb

POLICY=dict(version="PAPER_CHALLENGER_VALIDATION_V1",feedback_sha256=fb.POLICY_SHA,
    minimum_rounds=fb.POLICY["minimum_future_paired_rounds"],
    minimum_fills_per_arm=fb.POLICY["minimum_future_fills"],
    minimum_difference_pp=fb.POLICY["minimum_advantage_pp"],
    max_mdd_deterioration_pp=fb.POLICY["max_worst_round_mdd_deterioration_pp"],
    date_boundary="STRICTLY_AFTER_FREEZE_KST_DATE",
    interval="DESCRIPTIVE_NORMAL_NOT_INDEPENDENT_INFERENCE",
    auto_apply=False,orders_enabled=False)
POLICY_SHA=digest(POLICY)

def base(state):
    return dict(state=state,policy_sha256=POLICY_SHA,adoption="HOLD",auto_apply=False,
        signal_authorized=False,orders_enabled=False,db_write=False,provider_calls=0,
        virtual_only=True,execution_authorized=False,independent_performance_verified=False,
        durable_freeze_verified=False,production_mutation=False)

def freeze(discovery,proposal_sha256,now):
    now=local(now)
    f=fb.evaluate(discovery)
    require(f["state"]=="DISCOVERY_REVIEW_ONLY","DISCOVERY_NOT_READY")
    candidates=[p for p in f["proposals"] if p["proposal_sha256"]==proposal_sha256]
    require(len(candidates)==1,"PROPOSAL_IDENTITY")
    p=candidates[0]
    require(p["kind"]=="COMPARE_EXISTING_CHALLENGER" and p["arm"] in fb.ARMS[1:]
            and p["change"]=="FROZEN_EXISTING_RULE","UNIMPLEMENTED_CHALLENGER")
    require(all(date.fromisoformat(x["entry_day"])<=now.date() for x in discovery["rounds"]),"FUTURE_DISCOVERY")
    q=dict(policy_sha256=POLICY_SHA,proposal=p,discovery_sha256=digest(discovery),
           frozen_at=now.isoformat(),first_allowed_date_exclusive=now.date().isoformat(),
           baseline=fb.BASELINE,challenger=p["arm"],orders_enabled=False,auto_apply=False)
    return dict(q,freeze_sha256=digest(q))

def review(frozen,discovery,latest,now):
    now=local(now)
    require(isinstance(frozen,dict),"FREEZE")
    t=datetime.fromisoformat(frozen["frozen_at"])
    require(local(t)<=now,"CLOCK")
    require(freeze(discovery,frozen["proposal"]["proposal_sha256"],t)==frozen,"FREEZE_MISMATCH")
    f=fb.evaluate(latest)
    z=base("COLLECTING_FUTURE_ROUNDS")
    z.update(freeze_sha256=frozen["freeze_sha256"],latest_report_sha256=digest(latest),
             future_rounds=0,metrics=None)
    if f["state"] in ("DATA_QUALITY_HOLD","SOURCE_BLOCKED"):
        z["state"]="DATA_QUALITY_HOLD";return z
    require(all(date.fromisoformat(x["entry_day"])<=now.date() for x in latest["rounds"]),"FUTURE_REPORT")
    by={r["entry_day"]:r for r in latest["rounds"]}
    # Past settled observations must not be revised or removed.
    for q in discovery["rounds"]:
        require(q["entry_day"] in by,"DISCOVERY_MISSING")
        if q["state"]=="SETTLED_RESEARCH_ONLY":
            require(digest(q)==digest(by[q["entry_day"]]),"DISCOVERY_REVISED")
    end=local(t).date()
    eligible=[q for q in latest["rounds"] if date.fromisoformat(q["entry_day"])>end]
    settled=[q for q in eligible if q["state"]=="SETTLED_RESEARCH_ONLY"]
    # Do not skip a pending round and count a later completed round.
    require(eligible[:len(settled)]==settled,"FUTURE_ROUND_ORDER")
    z["future_rounds"]=n=len(settled)
    if not n:return z
    a,b=frozen["baseline"],frozen["challenger"]
    pairs=[(q["arms"][a],q["arms"][b]) for q in settled]
    d=[y["round_return_pct"]-x["round_return_pct"] for x,y in pairs]
    fills_a=sum(x["filled"] for x,y in pairs);fills_b=sum(y["filled"] for x,y in pairs)
    da=min(x["daily_mark_mdd_pct"] for x,y in pairs);db=min(y["daily_mark_mdd_pct"] for x,y in pairs)
    avg=mean(d);lower=avg-1.96*stdev(d)/sqrt(n) if n>=2 else None
    net=mean(y["round_return_pct"] for x,y in pairs)
    z["metrics"]=dict(baseline_fills=fills_a,challenger_fills=fills_b,mean_difference_pp=avg,
        descriptive_lower_pp=lower,challenger_mean_round_return_pct=net,
        baseline_worst_round_mdd_pct=da,challenger_worst_round_mdd_pct=db,
        inference_authorized=False)
    if n<POLICY["minimum_rounds"] or min(fills_a,fills_b)<POLICY["minimum_fills_per_arm"]:return z
    passed=(lower is not None and lower>=POLICY["minimum_difference_pp"] and net>0
            and db>=da-POLICY["max_mdd_deterioration_pp"])
    z["state"]="DESCRIPTIVE_GATE_PASSED_REVIEW_REQUIRED" if passed else "DESCRIPTIVE_GATE_FAILED"
    return z

def safe_review(frozen,discovery,latest,now):
    try:return review(frozen,discovery,latest,now)
    except (ValueError,TypeError,KeyError,OverflowError,AttributeError):
        return base("VALIDATION_BLOCKED")
