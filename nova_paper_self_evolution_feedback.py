"""Deterministic research feedback from verified stored depth audit reports.

No new signal, no auto promotion, no training on validation data, no provider,
order or DB writes. Proposals are bounded fixed hypotheses, not learned models.
Future challenger observation must be separately frozen and persisted.
"""
from datetime import date
from math import isfinite,sqrt
from statistics import mean,stdev
from nova_paper_cloud_ledger import require,integer
from nova_evolution_forward_contract import digest
import nova_paper_depth_outcomes as audit

ARMS=audit.ARMS
BASELINE=ARMS[0]
POLICY=dict(version="PAPER_SELF_EVOLUTION_FEEDBACK_V1",parent_policy_sha256=audit.exit_.POLICY_SHA,
    minimum_discovery_rounds=12,minimum_discovery_fills=30,
    minimum_future_paired_rounds=30,minimum_future_fills=60,
    minimum_advantage_pp=.10,max_worst_round_mdd_deterioration_pp=1.,
    max_proposals=3,validation="NEW_PROSPECTIVE_ROUNDS_AFTER_FREEZE",
    comparison_basis="PAIRED_FIXED_CAPITAL_ROUNDS_NOT_INDEPENDENT_TRADES",
    auto_apply=False,orders_enabled=False)
POLICY_SHA=digest(POLICY)

def base(state):
    return dict(state=state,policy_sha256=POLICY_SHA,virtual_only=True,
        orders_enabled=False,db_write=False,provider_calls=0,signal_authorized=False,
        execution_authorized=False,ranking_authorized=False,auto_apply=False,
        independent_performance_verified=False,production_mutation=False,
        adoption="HOLD",proposals=[],diagnostics={},paired_comparison={})

def validate_arm(x):
    require(isinstance(x,dict),"ARM")
    for k in ("filled","unfilled","wins"):
        require(integer(x[k],0,5),"COUNT")
    require(x["filled"]+x["unfilled"]<=5 and x["wins"]<=x["filled"],"COUNT")
    require(integer(x["pnl_krw"],-audit.CAPITAL,10**12)
            and integer(x["fees_krw"],0,10**12),"MONEY")
    require(isfinite(x["daily_mark_mdd_pct"]) and -100<=x["daily_mark_mdd_pct"]<=0
        and abs(x["round_return_pct"]-100*x["pnl_krw"]/audit.CAPITAL)<1e-9,"RETURN")
    if not x["filled"]:require(x["pnl_krw"]==x["fees_krw"]==x["wins"]==0,"EMPTY_FILL")
    return x

def paired(rounds):
    out={}
    for arm in ARMS[1:]:
        differences=[r["arms"][arm]["round_return_pct"]-r["arms"][BASELINE]["round_return_pct"] for r in rounds]
        n=len(differences)
        # Descriptive normal interval, NOT an independent significance test.
        avg=mean(differences) if n else None
        out[arm]=dict(paired_rounds=n,mean_difference_pp=avg,
            descriptive_lower_pp=avg-1.96*stdev(differences)/sqrt(n) if n>=2 else None,
            positive_difference_rounds=sum(x>0 for x in differences),
            inference_authorized=False)
    return out

def evaluate(report):
    require(isinstance(report,dict),"REPORT")
    require(all(report.get(k) is False for k in ("orders_enabled","db_write","signal_authorized",
        "ranking_authorized","independent_performance_verified","actual_fill_verified"))
        and report.get("virtual_only") is True and report.get("policy_sha256")==audit.exit_.POLICY_SHA
        and report.get("capital_per_arm_round")==audit.CAPITAL
        and report.get("capital_basis")=="RESET_EACH_ROUND_NOT_COMPOUNDED","REPORT_SCOPE")
    z=base("COLLECTING");z["source_report_sha256"]=digest(report)
    if report.get("state") not in ("NO_DEPTH_ENTRIES","DEPTH_OUTCOMES_RESEARCH_ONLY","INCOMPLETE_DEPTH_RESEARCH"):
        z["state"]="SOURCE_BLOCKED";return z
    rounds=report["rounds"];require(isinstance(rounds,list) and len(rounds)<=60,"ROUND_CAP")
    days=[date.fromisoformat(x["entry_day"]) for x in rounds]
    require(days==sorted(set(days)) and len(rounds)==report["parent_batches"],"ROUND_IDENTITY")
    settled=[];pending=missing=blocked=0
    for q in rounds:
        state=q["state"]
        if state=="SETTLED_RESEARCH_ONLY":
            require(set(q["arms"])==set(ARMS),"ARM_SCOPE")
            for x in q["arms"].values():validate_arm(x)
            settled.append(q)
        elif state=="PENDING_MATURITY":pending+=1
        elif state=="MISSING_ENTRY_RECORD":missing+=1
        elif state=="PENDING_ENTRY_WINDOW":pass
        else:blocked+=1
    require((len(settled),pending,missing,blocked)==tuple(report[k] for k in
            ("settled_rounds","pending_rounds","missing_entry_rounds","blocked_rounds")),"ROUND_COUNTS")
    z.update(settled_rounds=len(settled),pending_rounds=pending,missing_rounds=missing,blocked_rounds=blocked)
    z["paired_comparison"]=paired(settled)
    for arm in ARMS:
        rows=[x["arms"][arm] for x in settled]
        fills=sum(x["filled"] for x in rows);unfilled=sum(x["unfilled"] for x in rows)
        pnl=sum(x["pnl_krw"] for x in rows);fees=sum(x["fees_krw"] for x in rows)
        wins=sum(x["wins"] for x in rows);n=len(rows)
        s=report["arms"][arm]
        require((fills,unfilled,pnl,fees,wins,n)==tuple(s[k] for k in
                ("filled","unfilled","pnl_krw","fees_krw","wins","settled_rounds")),"AGGREGATE_MISMATCH")
        dd=min((x["daily_mark_mdd_pct"] for x in rows),default=None)
        require(dd==s["worst_round_daily_mdd_pct"],"DRAWDOWN_MISMATCH")
        z["diagnostics"][arm]=dict(fills=fills,unfilled=unfilled,
            mean_round_return_pct=100*pnl/(n*audit.CAPITAL) if n else None,
            win_pct=100*wins/fills if fills else None,
            unfilled_pct=100*unfilled/(fills+unfilled) if fills+unfilled else None,
            fee_drag_per_round_pct=100*fees/(n*audit.CAPITAL) if n else None,
            worst_round_daily_mdd_pct=dd,negative_rounds=sum(x["pnl_krw"]<0 for x in rows),
            cause_verified=False)
    if missing or blocked:
        z["state"]="DATA_QUALITY_HOLD";return z
    if len(settled)<POLICY["minimum_discovery_rounds"] or z["diagnostics"][BASELINE]["fills"]<POLICY["minimum_discovery_fills"]:
        return z
    z["state"]="DISCOVERY_REVIEW_ONLY"
    b=z["diagnostics"][BASELINE]
    # Only three bounded preregistered proposal types. No optimizing thresholds
    # by searching the same observations or treating a correlation as causation.
    variants=[]
    for arm in ARMS[1:]:
        d=z["diagnostics"][arm];pair=z["paired_comparison"][arm]
        if (d["fills"]>=POLICY["minimum_discovery_fills"]
            and pair["mean_difference_pp"]>=POLICY["minimum_advantage_pp"]
            and d["mean_round_return_pct"]>0
            and d["worst_round_daily_mdd_pct"]>=b["worst_round_daily_mdd_pct"]-POLICY["max_worst_round_mdd_deterioration_pp"]):
            variants.append(dict(kind="COMPARE_EXISTING_CHALLENGER",arm=arm,
                change="FROZEN_EXISTING_RULE",basis="PAIRED_DISCOVERY_DIFFERENCE"))
    if b["worst_round_daily_mdd_pct"] is not None and b["worst_round_daily_mdd_pct"]<=-5:
        variants.append(dict(kind="TEST_RISK_REDUCTION",arm=BASELINE,
            change="EXPLORATORY_FIXED_HALF_SLOT_BUDGET",basis="DRAWDOWN_REVIEW_NOT_CAUSAL"))
    if b["mean_round_return_pct"] is not None and b["mean_round_return_pct"]<=0 and not variants:
        variants.append(dict(kind="REVIEW_REGIME_RULES",arm=BASELINE,
            change="COMPARE_FROZEN_REGIME_CANDIDATES_IN_SEPARATE_REPLAY",basis="NONPOSITIVE_DISCOVERY_RETURN"))
    for v in variants[:POLICY["max_proposals"]]:
        payload=dict(v,policy_sha256=POLICY_SHA,source_report_sha256=z["source_report_sha256"],
            discovery_through=settled[-1]["entry_day"],future_validation_required=True,
            minimum_future_paired_rounds=POLICY["minimum_future_paired_rounds"],
            minimum_future_fills_per_arm=POLICY["minimum_future_fills"],
            signal_authorized=False,orders_enabled=False,adoption="HOLD")
        z["proposals"].append(dict(payload,proposal_sha256=digest(payload)))
    return z

def safe_evaluate(report):
    try:return evaluate(report)
    except (ValueError,TypeError,KeyError,OverflowError,AttributeError):
        return base("FEEDBACK_BLOCKED")

if __name__=="__main__":
    import json,sys
    from pathlib import Path
    try:
        p=Path(sys.argv[1])
        require(p.stat().st_size<=512*1024,"REPORT_CAP")
        z=safe_evaluate(json.loads(p.read_text()))
        print(json.dumps(z,allow_nan=False))
        raise SystemExit(1 if z["state"]=="FEEDBACK_BLOCKED" else 0)
    except (OSError,ValueError,IndexError):
        print(json.dumps(base("FEEDBACK_BLOCKED")))
        raise SystemExit(1) from None
