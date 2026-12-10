"""Compact fail-closed display projection. Reports are research evidence only."""
from math import isfinite
from nova_paper_cloud_ledger import require,integer
from nova_paper_live_exit_store import journal
import nova_paper_risk_variant_research as risk

def scope(q):
    require(isinstance(q,dict) and q.get("virtual_only") is True
        and q.get("provider_calls")==0 and all(q.get(k) is False for k in
        ("orders_enabled","db_write","signal_authorized","production_mutation",
        "independent_performance_verified","actual_fill_verified")),"REPORT_SCOPE")
def num(x):
    return type(x) in (int,float) and isfinite(x) and abs(x)<=1e15
def exit_report(q):
    scope(q)
    require(q.get("continuous_monitoring_verified") is False and q.get("state") in
        ("AUDIT_DISABLED","EXIT_RESEARCH_REPORT_ONLY","NO_ENTRY_RECORDS"),"EXIT_SCOPE")
    out={k:q[k] for k in ("state","virtual_only","orders_enabled","db_write","signal_authorized",
        "production_mutation","independent_performance_verified","actual_fill_verified",
        "continuous_monitoring_verified","provider_calls")}
    if q["state"]=="AUDIT_DISABLED":return out
    n=q["entry_rounds"];events=q["events"];arms=q["arms"]
    require(integer(n,0,60) and integer(events,0,3000) and isinstance(arms,dict)
        and set(arms)==set(journal.f.POLICY["arms"])
        and q["accounting_scope"]=="CLOSED_POSITIONS_ONLY_NOT_PORTFOLIO_RETURN","EXIT_COUNTS")
    compact={}
    for name,x in arms.items():
        require(all(integer(x[k],0,n*5) for k in
            ("positions","closed","partial_or_pending","without_exit_record"))
            and x["closed"]+x["partial_or_pending"]==x["positions"]
            and x["without_exit_record"]<=x["partial_or_pending"]
            and integer(x["events"],0,events) and integer(x["closed_pnl_krw"],-10**15,10**15)
            and (x["closed"]>0 or x["closed_pnl_krw"]==0),"EXIT_ARM")
        compact[name]={k:x[k] for k in ("positions","closed","partial_or_pending","without_exit_record","events","closed_pnl_krw")}
    require(sum(x["events"] for x in compact.values())==events and (q["state"]!="NO_ENTRY_RECORDS" or n==0),"EXIT_TOTAL")
    return dict(out,entry_rounds=n,events=events,arms=compact,accounting_scope=q["accounting_scope"])

def risk_report(q):
    scope(q)
    require(q.get("policy_sha256")==risk.POLICY_SHA and q.get("auto_apply") is False and q.get("adoption")=="HOLD"
        and q.get("state") in ("VARIANT_DISABLED","VARIANT_COLLECTING","VARIANT_DISCOVERY_REVIEW_ONLY",
        "VARIANT_DATA_QUALITY_HOLD","VARIANT_SOURCE_BLOCKED"),"RISK_SCOPE")
    out={k:q[k] for k in ("state","policy_sha256","virtual_only","orders_enabled","db_write","signal_authorized",
        "production_mutation","independent_performance_verified","actual_fill_verified","provider_calls","auto_apply","adoption")}
    n=q.get("settled_rounds",0)
    require(integer(n,0,60),"RISK_COUNT")
    metrics=q.get("metrics",{})
    require(isinstance(metrics,dict) and set(metrics)<=(set(risk.VARIANTS)) and (not n or set(metrics)==set(risk.VARIANTS)),"RISK_METRICS")
    compact={}
    for name,x in metrics.items():
        require(all(integer(x[k],0,n*5) for k in ("fills","baseline_fills","excluded"))
            and integer(x["fees_krw"],0,10**15),"RISK_METRIC_COUNTS")
        keys=("mean_difference_pp","mean_return_pct","worst_daily_mark_mdd_pct","baseline_worst_mdd_pct")
        require(all(num(x[k]) if n else x[k] is None for k in keys),"RISK_METRIC_VALUES")
        if n:require(-100<=x["worst_daily_mark_mdd_pct"]<=0 and -100<=x["baseline_worst_mdd_pct"]<=0,"MDD")
        compact[name]={k:x[k] for k in (*keys,"fills","baseline_fills","excluded","fees_krw")}
    proposals=q.get("proposals",[])
    require(isinstance(proposals,list) and len(proposals)<=4 and (not proposals or q["state"]=="VARIANT_DISCOVERY_REVIEW_ONLY"),"PROPOSALS")
    names=[]
    for p in proposals:
        require(p.get("variant") in risk.VARIANTS and p["variant"] not in names
            and p.get("future_validation_required") is True and p.get("auto_apply") is False
            and p.get("orders_enabled") is False and p.get("adoption")=="HOLD","PROPOSAL")
        names.append(p["variant"])
    return dict(out,settled_rounds=n,metrics=compact,proposal_variants=names)
